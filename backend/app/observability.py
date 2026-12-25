# -*- coding: utf-8 -*-
"""可观测性基础设施：结构化日志、request_id、轻量指标注册表。

设计取舍：
  * 不引入 prometheus_client 等外部依赖，自建 Prometheus 文本格式导出，
    保证离线环境也能直接接入抓取；
  * 指标维度只保留 method / path / status，path 使用路由模板而非真实路径，
    避免高基数（如 uid、国家名）打爆内存；
  * request_id 通过 contextvar 贯穿日志，便于串联一次请求的全部输出。
"""
from __future__ import annotations

import json
import logging
import sys
import threading
import time
from contextvars import ContextVar
from typing import Iterable

# --------------------------------------------------------------------------- #
# request_id 上下文
# --------------------------------------------------------------------------- #
request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

# --------------------------------------------------------------------------- #
# 结构化日志
# --------------------------------------------------------------------------- #
_SENSITIVE_KEYS = ("password", "token", "secret", "authorization", "api_key", "apikey")


class JsonFormatter(logging.Formatter):
    """单行 JSON 日志，字段固定，便于 Loki/ELK 采集与检索。"""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "request_id": request_id_var.get(),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        extra = getattr(record, "extra_fields", None)
        if isinstance(extra, dict):
            for key, value in extra.items():
                if any(s in str(key).lower() for s in _SENSITIVE_KEYS):
                    payload[key] = "***"
                else:
                    payload[key] = value
        return json.dumps(payload, ensure_ascii=False)


class PlainFormatter(logging.Formatter):
    """开发环境可读格式，附带 request_id 前缀。"""

    def format(self, record: logging.LogRecord) -> str:
        rid = request_id_var.get()
        base = super().format(record)
        return f"[{rid}] {base}" if rid and rid != "-" else base


def setup_logging(level: str = "INFO", json_logs: bool = False) -> None:
    """配置 root logger（幂等，可重复调用）。"""
    handler = logging.StreamHandler(sys.stdout)
    if json_logs:
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(PlainFormatter("%(asctime)s %(levelname)s %(name)s | %(message)s"))
    root = logging.getLogger()
    for old in list(root.handlers):
        root.removeHandler(old)
    root.addHandler(handler)
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    # uvicorn 的访问日志改由应用中间件输出，避免重复
    logging.getLogger("uvicorn.access").handlers = []


# --------------------------------------------------------------------------- #
# 轻量指标注册表（Prometheus 文本格式）
# --------------------------------------------------------------------------- #
_DURATION_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)


def _fmt_labels(labels: dict[str, str] | None) -> str:
    if not labels:
        return ""
    inner = ",".join(f'{k}="{str(v).replace(chr(34), "")}"' for k, v in sorted(labels.items()))
    return "{" + inner + "}"


class MetricsRegistry:
    """线程安全的计数器 / 直方图 / 仪表盘集合。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[str, dict[tuple, float]] = {}
        self._histograms: dict[str, dict[tuple, list]] = {}
        self._gauges: dict[str, dict[tuple, float]] = {}
        self._help: dict[str, str] = {}
        self._types: dict[str, str] = {}
        self._declared: dict[str, str] = {}

    def declare(self, name: str, metric_type: str, help_text: str = "") -> None:
        """预声明指标：即使没有样本也导出 HELP/TYPE，便于抓取端建图。"""
        with self._lock:
            self._declared[name] = metric_type
            if help_text:
                self._help[name] = help_text

    # -- 写入 --------------------------------------------------------------
    def inc(self, name: str, labels: dict[str, str] | None = None, value: float = 1.0, help_text: str = "") -> None:
        key = tuple(sorted((labels or {}).items()))
        with self._lock:
            self._counters.setdefault(name, {})
            self._counters[name][key] = self._counters[name].get(key, 0.0) + value
            self._types[name] = "counter"
            if help_text:
                self._help[name] = help_text

    def set_gauge(self, name: str, value: float, labels: dict[str, str] | None = None, help_text: str = "") -> None:
        key = tuple(sorted((labels or {}).items()))
        with self._lock:
            self._gauges.setdefault(name, {})[key] = float(value)
            self._types[name] = "gauge"
            if help_text:
                self._help[name] = help_text

    def observe(self, name: str, value: float, labels: dict[str, str] | None = None, help_text: str = "") -> None:
        key = tuple(sorted((labels or {}).items()))
        with self._lock:
            entry = self._histograms.setdefault(name, {}).setdefault(key, [0.0, 0] + [0] * len(_DURATION_BUCKETS))
            entry[0] += float(value)   # sum
            entry[1] += 1              # count
            for idx, bound in enumerate(_DURATION_BUCKETS):
                if value <= bound:
                    entry[2 + idx] += 1
            self._types[name] = "histogram"
            if help_text:
                self._help[name] = help_text

    # -- 导出 --------------------------------------------------------------
    def render(self) -> str:
        lines: list[str] = []
        with self._lock:
            declared_only = sorted(set(self._declared) - set(self._counters) - set(self._gauges) - set(self._histograms))
            for name in declared_only:
                lines.append(f"# HELP {name} {self._help.get(name, name)}")
                lines.append(f"# TYPE {name} {self._declared[name]}")
            for name, series in sorted(self._counters.items()):
                lines.append(f"# HELP {name} {self._help.get(name, name)}")
                lines.append(f"# TYPE {name} counter")
                for labels, value in sorted(series.items()):
                    lines.append(f"{name}{_fmt_labels(dict(labels))} {value:g}")
            for name, series in sorted(self._gauges.items()):
                lines.append(f"# HELP {name} {self._help.get(name, name)}")
                lines.append(f"# TYPE {name} gauge")
                for labels, value in sorted(series.items()):
                    lines.append(f"{name}{_fmt_labels(dict(labels))} {value:g}")
            for name, series in sorted(self._histograms.items()):
                lines.append(f"# HELP {name} {self._help.get(name, name)}")
                lines.append(f"# TYPE {name} histogram")
                for labels, entry in sorted(series.items()):
                    base = dict(labels)
                    cumulative = 0
                    for idx, bound in enumerate(_DURATION_BUCKETS):
                        cumulative = entry[2 + idx]
                        bucket_labels = dict(base)
                        bucket_labels["le"] = f"{bound:g}"
                        lines.append(f"{name}_bucket{_fmt_labels(bucket_labels)} {cumulative}")
                    inf_labels = dict(base)
                    inf_labels["le"] = "+Inf"
                    lines.append(f"{name}_bucket{_fmt_labels(inf_labels)} {entry[1]}")
                    lines.append(f"{name}_sum{_fmt_labels(base)} {entry[0]:g}")
                    lines.append(f"{name}_count{_fmt_labels(base)} {entry[1]}")
        return "\n".join(lines) + "\n"

    def reset(self) -> None:
        """测试用：清空全部序列。"""
        with self._lock:
            self._counters.clear()
            self._histograms.clear()
            self._gauges.clear()


metrics = MetricsRegistry()
metrics.declare("http_requests_total", "counter", "HTTP 请求总数")
metrics.declare("http_request_duration_seconds", "histogram", "HTTP 请求耗时分布（秒）")
metrics.declare("app_ready", "gauge", "就绪状态（1=就绪）")
metrics.declare("app_build_info", "gauge", "应用版本信息")
metrics.declare("disk_free_bytes", "gauge", "数据盘可用字节数")
metrics.declare("disk_free_ratio", "gauge", "数据盘可用空间占比（0-1）")
metrics.declare("auth_db_bytes", "gauge", "auth.db 文件体积（字节）")
metrics.declare("access_log_db_bytes", "gauge", "access_log.db 文件体积（字节）")


# --------------------------------------------------------------------------- #
# 便捷记录函数
# --------------------------------------------------------------------------- #
def record_request(method: str, path_template: str, status_code: int, duration_s: float) -> None:
    labels = {"method": method, "path": path_template, "status": str(status_code)}
    metrics.inc("http_requests_total", labels, help_text="HTTP 请求总数")
    metrics.observe(
        "http_request_duration_seconds",
        duration_s,
        {"method": method, "path": path_template},
        help_text="HTTP 请求耗时分布（秒）",
    )


def record_startup(version: str) -> None:
    metrics.set_gauge("app_build_info", 1, {"version": version}, help_text="应用版本信息")
