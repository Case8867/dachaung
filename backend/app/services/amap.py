"""高德地图统一适配层（M7.2.2 设计 + 可测试骨架）。

- Key 只从后端环境变量读取，绝不下发到小程序；
- 网络调用通过可注入的 transport，测试不访问真实高德；
- 超时、限流、异常统一转换为 `AmapError`；
- POI 结果只是"候选"，带 `verified=False`，不能直接写入正式医院目录；
- 带 TTL 的内存缓存，避免重复计费。

真实接入时把 `HttpTransport` 换成 httpx/requests 实现即可（未在本阶段联网验证）。
"""

from __future__ import annotations

import time
from typing import Protocol

from app.core.config import get_settings


class AmapError(RuntimeError):
    pass


class AmapTransport(Protocol):
    def get(self, path: str, params: dict) -> dict: ...


class HttpTransport:
    """真实 HTTP 实现（本阶段未启用；需要 httpx 依赖与网络）。"""

    def __init__(self, base_url: str = "https://restapi.amap.com") -> None:
        self.base_url = base_url.rstrip("/")

    def get(self, path: str, params: dict) -> dict:  # pragma: no cover - 需要真实网络
        import json
        import urllib.parse
        import urllib.request

        url = f"{self.base_url}{path}?{urllib.parse.urlencode(params)}"
        try:
            with urllib.request.urlopen(url, timeout=params.pop("_timeout", 5)) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            raise AmapError(f"高德请求失败：{exc}") from exc


class AmapProvider:
    def __init__(self, transport: AmapTransport | None = None, key: str | None = None):
        settings = get_settings()
        self.key = key if key is not None else settings.amap_key
        self.transport = transport or HttpTransport()
        self.timeout = settings.amap_timeout_seconds
        self.cache_ttl = settings.amap_cache_ttl_seconds
        self._cache: dict[str, tuple[float, dict]] = {}

    def _call(self, path: str, params: dict) -> dict:
        if not self.key:
            raise AmapError("高德 Key 未配置")
        cache_key = path + "?" + "&".join(f"{k}={v}" for k, v in sorted(params.items()))
        cached = self._cache.get(cache_key)
        if cached and cached[0] > time.time():
            return cached[1]
        payload = dict(params)
        payload["key"] = self.key
        payload["_timeout"] = self.timeout
        try:
            data = self.transport.get(path, payload)
        except AmapError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise AmapError(f"高德调用异常：{exc}") from exc
        if str(data.get("status")) != "1":
            # 10003/10004 等配额与限流错误统一抛出，由调用方降级
            raise AmapError(f"高德返回错误：{data.get('info')}（{data.get('infocode')}）")
        self._cache[cache_key] = (time.time() + self.cache_ttl, data)
        return data

    @staticmethod
    def _location(location: dict) -> str:
        return f"{location['lng']},{location['lat']}"

    def search_poi(self, keyword: str, city: str = "") -> list[dict]:
        data = self._call(
            "/v3/place/text",
            {"keywords": keyword, "city": city, "citylimit": "true", "offset": 20, "page": 1},
        )
        result = []
        for poi in data.get("pois", []):
            lng, lat = (poi.get("location") or ",").split(",")[:2]
            result.append(
                {
                    "poiId": poi.get("id"),
                    "name": poi.get("name"),
                    "address": poi.get("address"),
                    "city": poi.get("cityname"),
                    "latitude": float(lat) if lat else None,
                    "longitude": float(lng) if lng else None,
                    "verified": False,
                    "source": "amap",
                }
            )
        return result

    def geocode(self, address: str, city: str = "") -> dict | None:
        data = self._call("/v3/geocode/geo", {"address": address, "city": city})
        geocodes = data.get("geocodes") or []
        if not geocodes:
            return None
        lng, lat = geocodes[0]["location"].split(",")
        return {
            "address": geocodes[0].get("formatted_address"),
            "latitude": float(lat),
            "longitude": float(lng),
        }

    def nearby(self, latitude: float, longitude: float, radius: int = 3000) -> list[dict]:
        data = self._call(
            "/v3/place/around",
            {
                "location": self._location({"lat": latitude, "lng": longitude}),
                "radius": radius,
                "offset": 20,
                "page": 1,
            },
        )
        return [
            {
                "poiId": poi.get("id"),
                "name": poi.get("name"),
                "address": poi.get("address"),
                "distanceMeters": int(poi.get("distance") or 0),
                "verified": False,
                "source": "amap",
            }
            for poi in data.get("pois", [])
        ]

    def route(self, origin: dict, destination: dict, mode: str = "walking") -> dict:
        if mode not in ("walking", "driving", "transit"):
            raise AmapError("不支持的路线类型")
        paths = {
            "walking": "/v3/direction/walking",
            "driving": "/v3/direction/driving",
            "transit": "/v3/direction/transit/integrated",
        }
        params = {
            "origin": self._location(origin),
            "destination": self._location(destination),
        }
        if mode == "transit":
            params.update({"city": origin.get("city", ""), "cityd": destination.get("city", "")})
        data = self._call(paths[mode], params)
        route = data.get("route") or {}
        path0 = (route.get("paths") or [{}])[0]
        return {
            "mode": mode,
            "distanceMeters": int(route.get("distance") or path0.get("distance") or 0),
            "durationSeconds": int(path0.get("duration") or route.get("duration") or 0),
            "steps": [
                {"instruction": step.get("instruction"), "distance": step.get("distance")}
                for step in path0.get("steps", [])
            ],
        }
