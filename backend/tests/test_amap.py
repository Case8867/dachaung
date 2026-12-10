"""高德适配层：参数、缓存、错误与 POI 未核实标记（不联网）。"""

import pytest

from app.services.amap import AmapError, AmapProvider


class FakeTransport:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    def get(self, path, params):
        self.calls.append((path, dict(params)))
        return self.payload


def test_search_poi_returns_unverified_candidates():
    transport = FakeTransport(
        {
            "status": "1",
            "pois": [
                {
                    "id": "B001",
                    "name": "测试医院",
                    "address": "某路 1 号",
                    "cityname": "北京市",
                    "location": "116.40,39.90",
                }
            ],
        }
    )
    provider = AmapProvider(transport=transport, key="test-key")
    result = provider.search_poi("测试医院", "北京市")
    assert result[0]["verified"] is False
    assert result[0]["source"] == "amap"
    assert result[0]["latitude"] == 39.90
    path, params = transport.calls[0]
    assert path == "/v3/place/text"
    assert params["key"] == "test-key"
    assert params["citylimit"] == "true"


def test_results_are_cached():
    transport = FakeTransport({"status": "1", "pois": []})
    provider = AmapProvider(transport=transport, key="k")
    provider.search_poi("x", "y")
    provider.search_poi("x", "y")
    assert len(transport.calls) == 1
    assert provider.cache_ttl > 0


def test_quota_error_raises():
    transport = FakeTransport({"status": "0", "info": "DAILY_QUERY_OVER_LIMIT", "infocode": "10003"})
    provider = AmapProvider(transport=transport, key="k")
    with pytest.raises(AmapError):
        provider.search_poi("x")


def test_missing_key_raises():
    provider = AmapProvider(transport=FakeTransport({}), key="")
    with pytest.raises(AmapError):
        provider.geocode("某地址")


def test_walking_route_normalizes():
    transport = FakeTransport(
        {
            "status": "1",
            "route": {
                "distance": "1200",
                "paths": [{"duration": "900", "steps": [{"instruction": "向北", "distance": "100"}]}],
            },
        }
    )
    provider = AmapProvider(transport=transport, key="k")
    route = provider.route({"lng": 116.4, "lat": 39.9}, {"lng": 116.41, "lat": 39.91}, "walking")
    assert route["distanceMeters"] == 1200
    assert route["durationSeconds"] == 900
    assert route["steps"][0]["instruction"] == "向北"


def test_unsupported_mode_rejected():
    provider = AmapProvider(transport=FakeTransport({}), key="k")
    with pytest.raises(AmapError):
        provider.route({"lng": 1, "lat": 1}, {"lng": 2, "lat": 2}, "flying")
