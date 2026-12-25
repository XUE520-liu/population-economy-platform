# -*- coding: utf-8 -*-
"""时间工具 — 统一的 UTC 当前时间入口。

Python 3.12 起 ``datetime.utcnow()`` 已弃用（3.14 移除），但项目数据库列
（SQLite ``DateTime``）存的是 **naive UTC**，直接换成带时区的
``datetime.now(timezone.utc)`` 会与既有数据比较时抛 ``TypeError``。

因此这里保留 naive UTC 语义（写入/比较口径与历史数据完全一致），只是
改用未弃用的 API，并在全仓统一走此入口：将来若要迁移到带时区列，
只需修改本函数与列定义。
"""

from datetime import datetime, timezone


def utcnow() -> datetime:
    """返回当前 UTC 时间（naive，``tzinfo=None``）。

    Returns:
        datetime: 不带时区信息的 UTC 当前时间，兼容既有数据库列。
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)
