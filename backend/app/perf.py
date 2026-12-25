# -*- coding: utf-8 -*-
"""SQL 慢查询埋点。

在 SQLAlchemy ``Engine`` 类上挂监听：单条 SQL 超过阈值时记 warning，
便于在没有接入 APM 的前提下定位性能退化。

设计要点：
    * 阈值可用环境变量 ``SLOW_SQL_MS`` 调整，默认 200ms；
    * 同一 SQL 模板只告警一次，避免热路径刷屏撑爆日志；
    * 记录耗时与压缩后的 SQL 摘要，不含参数值（避免泄露用户数据）。
"""

import hashlib
import logging
import os
import time

from sqlalchemy import event
from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)

DEFAULT_SLOW_MS = 200.0
_MAX_DISTINCT_REPORTS = 200


def _compact(statement: str, limit: int = 200) -> str:
    """把多行 SQL 压成单行并截断，便于单行日志展示。"""
    return " ".join(statement.split())[:limit]


def install_slow_query_logging(threshold_ms: float | None = None) -> None:
    """安装慢查询日志监听（幂等，多次调用只生效一次）。

    Args:
        threshold_ms: 慢查询阈值（毫秒）；为空时读 ``SLOW_SQL_MS`` 环境变量，
            再退回 200ms。
    """
    if getattr(install_slow_query_logging, "_installed", False):
        return

    raw = threshold_ms if threshold_ms is not None else os.getenv("SLOW_SQL_MS")
    try:
        threshold = float(raw) if raw is not None else DEFAULT_SLOW_MS
    except (TypeError, ValueError):
        threshold = DEFAULT_SLOW_MS

    reported: set[str] = set()

    @event.listens_for(Engine, "before_cursor_execute")
    def _before(conn, cursor, statement, parameters, context, executemany):  # noqa: ANN001
        context._slow_sql_start = time.perf_counter()

    @event.listens_for(Engine, "after_cursor_execute")
    def _after(conn, cursor, statement, parameters, context, executemany):  # noqa: ANN001
        start = getattr(context, "_slow_sql_start", None)
        if start is None:
            return
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        if elapsed_ms < threshold:
            return
        digest = hashlib.md5(statement.encode("utf-8", "ignore")).hexdigest()
        if digest in reported:
            return
        if len(reported) < _MAX_DISTINCT_REPORTS:
            reported.add(digest)
        logger.warning(
            "慢 SQL %.1fms（阈值 %.0fms）: %s", elapsed_ms, threshold, _compact(statement)
        )

    install_slow_query_logging._installed = True
