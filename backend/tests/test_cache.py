# -*- coding: utf-8 -*-
"""TTL 缓存单元测试：过期、LRU 淘汰、命中率、并发防击穿。"""
import os
import sys
import threading
import time
import unittest

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.services.cache import TTLCache


class TTLCacheBasicTest(unittest.TestCase):
    def test_hit_and_miss(self):
        cache = TTLCache(ttl=10, name="t")
        self.assertIsNone(cache.get("k"))
        cache.set("k", {"v": 1})
        self.assertEqual(cache.get("k"), {"v": 1})

    def test_expiry(self):
        cache = TTLCache(ttl=0.05)
        cache.set("k", "v")
        self.assertEqual(cache.get("k"), "v")
        time.sleep(0.08)
        self.assertIsNone(cache.get("k"))
        self.assertEqual(cache.stats()["size"], 0)

    def test_lru_eviction(self):
        cache = TTLCache(ttl=60, maxsize=2)
        cache.set("a", 1)
        cache.set("b", 2)
        cache.get("a")  # a 变成最近使用
        cache.set("c", 3)  # 淘汰最久未使用的 b
        self.assertIsNone(cache.get("b"))
        self.assertEqual(cache.get("a"), 1)
        self.assertEqual(cache.get("c"), 3)
        self.assertLessEqual(cache.stats()["size"], 2)

    def test_delete_and_clear(self):
        cache = TTLCache(ttl=60)
        cache.set("a", 1)
        self.assertTrue(cache.delete("a"))
        self.assertFalse(cache.delete("a"))
        cache.set("b", 2)
        cache.clear()
        self.assertIsNone(cache.get("b"))

    def test_stats_hit_rate(self):
        cache = TTLCache(ttl=60, name="stats")
        cache.set("k", 1)
        cache.get("k")      # hit
        cache.get("missing")  # miss
        stats = cache.stats()
        self.assertEqual(stats["hits"], 1)
        self.assertEqual(stats["misses"], 1)
        self.assertEqual(stats["hit_rate"], 0.5)
        self.assertEqual(stats["name"], "stats")

    def test_none_value_is_reloaded(self):
        """loader 返回 None 时不缓存（避免把"无数据"当成命中）。"""
        cache = TTLCache(ttl=60)
        calls = []

        def loader():
            calls.append(1)
            return None

        cache.get_or_set("k", loader)
        cache.get_or_set("k", loader)
        self.assertEqual(len(calls), 2)


class TTLCacheConcurrencyTest(unittest.TestCase):
    def test_get_or_set_single_flight(self):
        """并发未命中时 loader 只应执行一次。"""
        cache = TTLCache(ttl=60)
        calls = []

        def loader():
            calls.append(1)
            time.sleep(0.02)
            return "value"

        results = []
        errors = []

        def worker():
            try:
                results.append(cache.get_or_set("k", loader))
            except Exception as exc:  # pragma: no cover - 失败即测试失败
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(errors, [])
        self.assertEqual(len(calls), 1)
        self.assertEqual(results, ["value"] * 20)

    def test_concurrent_set_keeps_maxsize(self):
        cache = TTLCache(ttl=60, maxsize=50)

        def worker(start):
            for i in range(start, start + 200):
                cache.set("k%d" % i, i)
                cache.get("k%d" % i)

        threads = [threading.Thread(target=worker, args=(n * 200,)) for n in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertLessEqual(cache.stats()["size"], 50)


if __name__ == "__main__":
    unittest.main(verbosity=2)
