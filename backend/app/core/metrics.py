"""轻量指标注册表（不引入 prometheus_client 依赖）。

- 计数器：`http_requests_total{method,route,status}`、`app_errors_total`
- 直方图：`http_request_duration_seconds`（sum/count + 分桶）
- 业务 gauge：由 `/metrics` 处理时从数据库实时计算

Prometheus 文本格式，可直接被抓取。
"""

from __future__ import annotations

import threading

_LOCK = threading.Lock()
_COUNTERS: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}
_GAUGES: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}
_HISTOGRAMS: dict[tuple[str, tuple[tuple[str, str], ...]], list[float]] = {}
BUCKETS = (0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)


def _key(name: str, labels: dict[str, str] | None) -> tuple[str, tuple[tuple[str, str], ...]]:
    return name, tuple(sorted((labels or {}).items()))


def inc(name: str, labels: dict[str, str] | None = None, value: float = 1) -> None:
    with _LOCK:
        key = _key(name, labels)
        _COUNTERS[key] = _COUNTERS.get(key, 0) + value


def set_gauge(name: str, value: float, labels: dict[str, str] | None = None) -> None:
    with _LOCK:
        _GAUGES[_key(name, labels)] = value


def observe(name: str, seconds: float, labels: dict[str, str] | None = None) -> None:
    with _LOCK:
        _HISTOGRAMS.setdefault(_key(name, labels), []).append(seconds)


def reset() -> None:
    with _LOCK:
        _COUNTERS.clear()
        _GAUGES.clear()
        _HISTOGRAMS.clear()


def _fmt_labels(labels: tuple[tuple[str, str], ...]) -> str:
    if not labels:
        return ""
    body = ",".join(f'{key}="{value}"' for key, value in labels)
    return "{" + body + "}"


def render() -> str:
    lines: list[str] = []
    with _LOCK:
        counters = dict(_COUNTERS)
        gauges = dict(_GAUGES)
        histograms = {key: list(values) for key, values in _HISTOGRAMS.items()}

    for (name, labels), value in sorted(counters.items()):
        lines.append(f"# TYPE {name} counter")
        lines.append(f"{name}{_fmt_labels(labels)} {value:g}")
    for (name, labels), value in sorted(gauges.items()):
        lines.append(f"# TYPE {name} gauge")
        lines.append(f"{name}{_fmt_labels(labels)} {value:g}")
    for (name, labels), values in sorted(histograms.items()):
        lines.append(f"# TYPE {name} histogram")
        total = sum(values)
        count = len(values)
        for bucket in BUCKETS:
            hits = sum(1 for value in values if value <= bucket)
            lines.append(f'{name}_bucket{_fmt_labels(labels + (("le", str(bucket)),))} {hits}')
        lines.append(f'{name}_bucket{_fmt_labels(labels + (("le", "+Inf"),))} {count}')
        lines.append(f"{name}_sum{_fmt_labels(labels)} {total:g}")
        lines.append(f"{name}_count{_fmt_labels(labels)} {count}")
    return "\n".join(lines) + "\n"
