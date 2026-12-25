# -*- coding: utf-8 -*-
"""D3 回归：可信代理下的客户端 IP 解析与限流隔离。

覆盖：
    * resolve_client_ip 纯函数规则（直连/可信代理/代理链/通配/IPv6）；
    * get_client_ip 读取运行时配置；
    * rate_limit 按解析后的真实客户端 IP 计数，伪造 XFF 不能绕过；
    * 内存限流器的并发安全性。
"""

import os
import sys
import threading
import unittest

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from starlette.requests import Request

from app import dependencies
from app.dependencies import _memory_rate_limit, reset_rate_limit
from app.settings import get_settings
from app.utils.exceptions import AuthException
from app.utils.net import get_client_ip, parse_trusted_proxies, resolve_client_ip

LOOPBACK = "127.0.0.1,::1"


def _make_request(peer: str, xff: str | None = None) -> Request:
    headers = []
    if xff is not None:
        headers.append((b"x-forwarded-for", xff.encode("utf-8")))
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "headers": headers,
        "client": (peer, 12345),
        "server": ("testserver", 80),
    }
    return Request(scope)


class ResolveClientIpTest(unittest.TestCase):
    def test_untrusted_peer_ignores_forwarded_header(self):
        self.assertEqual(resolve_client_ip("8.8.8.8", "1.2.3.4", LOOPBACK), "8.8.8.8")

    def test_empty_trusted_list_always_uses_peer(self):
        self.assertEqual(resolve_client_ip("8.8.8.8", "1.2.3.4", ""), "8.8.8.8")

    def test_trusted_loopback_uses_forwarded_client(self):
        self.assertEqual(resolve_client_ip("127.0.0.1", "1.2.3.4", LOOPBACK), "1.2.3.4")

    def test_proxy_chain_skips_trusted_hops_from_right(self):
        # 链条：真实客户端 8.8.8.8 → 内网代理 10.0.0.2 → 本机代理 127.0.0.1
        self.assertEqual(
            resolve_client_ip("127.0.0.1", "8.8.8.8, 10.0.0.2", "127.0.0.1,10.0.0.0/8"),
            "8.8.8.8",
        )

    def test_all_hops_trusted_falls_back_to_leftmost(self):
        self.assertEqual(
            resolve_client_ip("10.0.0.1", "10.0.0.2, 10.0.0.3", "10.0.0.0/8"),
            "10.0.0.2",
        )

    def test_wildcard_trusts_leftmost(self):
        self.assertEqual(resolve_client_ip("192.168.1.5", "1.2.3.4, 5.6.7.8", "*"), "1.2.3.4")

    def test_ipv4_mapped_ipv6_peer(self):
        self.assertEqual(resolve_client_ip("::ffff:127.0.0.1", "1.2.3.4", LOOPBACK), "1.2.3.4")

    def test_invalid_hop_skipped(self):
        self.assertEqual(
            resolve_client_ip("127.0.0.1", "garbage, 1.2.3.4", LOOPBACK),
            "1.2.3.4",
        )

    def test_invalid_trusted_entries_ignored(self):
        networks = parse_trusted_proxies("not-an-ip, 127.0.0.1")
        self.assertEqual(len(networks), 1)
        self.assertEqual(str(networks[0]), "127.0.0.1/32")


class GetClientIpTest(unittest.TestCase):
    def setUp(self):
        self.settings = get_settings()
        self._saved = self.settings.trusted_proxies

    def tearDown(self):
        self.settings.trusted_proxies = self._saved

    def test_reads_runtime_setting(self):
        self.settings.trusted_proxies = LOOPBACK
        self.assertEqual(get_client_ip(_make_request("127.0.0.1", "1.2.3.4")), "1.2.3.4")

        self.settings.trusted_proxies = ""
        self.assertEqual(get_client_ip(_make_request("127.0.0.1", "1.2.3.4")), "127.0.0.1")


class RateLimitIpTest(unittest.TestCase):
    def setUp(self):
        self.settings = get_settings()
        self._saved = self.settings.trusted_proxies
        self.settings.trusted_proxies = LOOPBACK
        reset_rate_limit()

    def tearDown(self):
        self.settings.trusted_proxies = self._saved
        reset_rate_limit()

    def test_forwarded_client_gets_own_bucket(self):
        dependencies.rate_limit(_make_request("127.0.0.1", "1.1.1.1"))
        dependencies.rate_limit(_make_request("127.0.0.1", "2.2.2.2"))
        self.assertIn("1.1.1.1", dependencies._rate_limit_store)
        self.assertIn("2.2.2.2", dependencies._rate_limit_store)

    def test_spoofed_header_from_untrusted_peer_shares_bucket(self):
        # 直连对端不是可信代理：忽略 XFF，同一真实来源共用一个桶
        dependencies.rate_limit(_make_request("9.9.9.9", "1.1.1.1"))
        dependencies.rate_limit(_make_request("9.9.9.9", "2.2.2.2"))
        self.assertEqual(list(dependencies._rate_limit_store), ["9.9.9.9"])
        self.assertEqual(len(dependencies._rate_limit_store["9.9.9.9"]), 2)

    def test_memory_limiter_rejects_over_limit(self):
        max_requests = dependencies.RATE_LIMIT_MAX
        for _ in range(max_requests):
            _memory_rate_limit("5.5.5.5")
        with self.assertRaises(AuthException):
            _memory_rate_limit("5.5.5.5")


class MemoryLimiterConcurrencyTest(unittest.TestCase):
    def setUp(self):
        reset_rate_limit()

    def tearDown(self):
        reset_rate_limit()

    def test_concurrent_requests_do_not_exceed_limit(self):
        """并发打同一 IP：通过数必须恰好等于阈值（旧实现无锁会超发）。"""
        limit = dependencies.RATE_LIMIT_MAX
        passed = []
        lock = threading.Lock()

        def worker():
            try:
                _memory_rate_limit("7.7.7.7")
                with lock:
                    passed.append(1)
            except AuthException:
                pass

        threads = [threading.Thread(target=worker) for _ in range(limit * 4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(len(passed), limit)


if __name__ == "__main__":
    unittest.main(verbosity=2)
