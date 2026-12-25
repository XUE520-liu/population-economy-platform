# -*- coding: utf-8 -*-
"""进程内 TTL 缓存。

用途：天气、逆地理编码、管理看板聚合等"可接受短时陈旧"的只读结果，
避免每次请求都打外部接口或执行高成本聚合查询。

实现要点：
    * **线程安全**：同步路由由 FastAPI 放进线程池执行，必须加锁；
    * **容量上限**：LRU 淘汰，防止 key 含 IP/坐标时内存无界增长；
    * **命中率统计**：``stats()`` 供排查"缓存是否真的生效"；
    * **防击穿**：``get_or_set`` 在持锁期间只执行一次加载函数。

注意：存入的对象视为**只读**，调用方不要原地修改（命中时返回同一引用）。
"""
import threading
import time
from collections import OrderedDict
from typing import Any, Callable


class TTLCache:
    """线程安全、带容量上限的进程内 TTL 缓存。

    Args:
        ttl: 过期时间（秒），从写入时刻开始计算。
        maxsize: 最大条目数，超出按 LRU 淘汰最久未使用的键。
        name: 缓存名称，仅用于统计展示。
    """

    def __init__(self, ttl: float, maxsize: int = 1024, name: str = ""):
        self.ttl = ttl
        self.maxsize = maxsize
        self.name = name
        self._store: "OrderedDict[str, tuple[Any, float]]" = OrderedDict()
        self._lock = threading.RLock()
        self._hits = 0
        self._misses = 0

    def get(self, key: str) -> Any | None:
        """取缓存值；不存在或已过期返回 ``None``。"""
        with self._lock:
            item = self._store.get(key)
            if item is None:
                self._misses += 1
                return None
            value, ts = item
            if time.time() - ts >= self.ttl:
                self._store.pop(key, None)
                self._misses += 1
                return None
            self._store.move_to_end(key)
            self._hits += 1
            return value

    def set(self, key: str, value: Any) -> None:
        """写入缓存，必要时按 LRU 淘汰。"""
        with self._lock:
            self._store[key] = (value, time.time())
            self._store.move_to_end(key)
            while len(self._store) > self.maxsize:
                self._store.popitem(last=False)

    def get_or_set(self, key: str, loader: Callable[[], Any]) -> Any:
        """读不到时调用 ``loader`` 并写入；同一 key 并发时只加载一次。

        Args:
            key: 缓存键。
            loader: 无参加载函数（通常是 DB 聚合查询）。

        Returns:
            缓存值或 ``loader()`` 的结果。``loader`` 返回 ``None`` 表示无数据，
            此时不写入缓存（避免与"未缓存"语义混淆，下次仍会重新加载）。
        """
        cached = self.get(key)
        if cached is not None:
            return cached
        # 持锁二次检查，避免并发穿透把聚合查询放大 N 倍
        with self._lock:
            item = self._store.get(key)
            if item is not None and time.time() - item[1] < self.ttl:
                self._hits += 1
                return item[0]
            value = loader()
            if value is not None:
                self._store[key] = (value, time.time())
                self._store.move_to_end(key)
                while len(self._store) > self.maxsize:
                    self._store.popitem(last=False)
            return value

    def delete(self, key: str) -> bool:
        """删除单个键，返回是否命中。"""
        with self._lock:
            return self._store.pop(key, None) is not None

    def clear(self) -> None:
        """清空缓存（不影响累计命中统计）。"""
        with self._lock:
            self._store.clear()

    def stats(self) -> dict[str, Any]:
        """返回缓存运行状态，便于观察缓存是否生效。"""
        with self._lock:
            total = self._hits + self._misses
            return {
                "name": self.name,
                "ttl": self.ttl,
                "size": len(self._store),
                "maxsize": self.maxsize,
                "hits": self._hits,
                "misses": self._misses,
                "hit_rate": round(self._hits / total, 4) if total else 0.0,
            }
