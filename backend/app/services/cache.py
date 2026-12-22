# -*- coding: utf-8 -*-
"""简单的进程内 TTL 缓存。

天气、逆地理编码等外部接口结果都只需要短期缓存，之前每个路由各写一套
字典 + 时间戳逻辑。这里抽成统一实现，避免 TTL 判定/清理逻辑重复。
"""
import time
from typing import Any


class TTLCache:
    """带过期时间的进程内缓存，非线程安全（FastAPI 单事件循环内使用即可）。"""

    def __init__(self, ttl: float):
        self.ttl = ttl
        self._store: dict[str, tuple[Any, float]] = {}

    def get(self, key: str) -> Any | None:
        item = self._store.get(key)
        if item is None:
            return None
        value, ts = item
        if time.time() - ts < self.ttl:
            return value
        self._store.pop(key, None)
        return None

    def set(self, key: str, value: Any) -> None:
        self._store[key] = (value, time.time())

    def clear(self) -> None:
        self._store.clear()
