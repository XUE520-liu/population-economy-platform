# -*- coding: utf-8 -*-
"""P0 安全回归：下载接口路径穿越防护。

覆盖两类断言：
  1. `safe_join` 单元行为（拒绝 ..、..\\、绝对路径、越界、目录本身）；
  2. `/download/{filename}` 的 HTTP 行为（穿越全部 404、正常文件仍可下载）；
  3. 安全响应头已下发。

运行方式（在 backend 目录下）::

    python -m unittest tests.test_security_download -v
"""
import os
import sys
import unittest

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from fastapi.testclient import TestClient

from app.config import TEST_RESULTS_DIR
from app.main import app
from app.utils.files import safe_join


class SafeJoinTest(unittest.TestCase):
    """safe_join 必须把所有越界输入判为非法。"""

    def test_rejects_traversal_and_absolute(self):
        bad_inputs = [
            "..%5C..%5C.env",
            "..\\..\\.env",
            "../..",
            "..",
            ".",
            "",
            "a/b",
            "a\\b",
            "C:\\Windows\\win.ini",
            "/etc/passwd",
            "report.png\x00.txt",
            "x" * 200,
        ]
        for name in bad_inputs:
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    safe_join(TEST_RESULTS_DIR, name)

    def test_accepts_plain_filename(self):
        target = safe_join(TEST_RESULTS_DIR, "performance_chart.png")
        self.assertEqual(target.parent.name, os.path.basename(TEST_RESULTS_DIR))
        self.assertEqual(target.name, "performance_chart.png")

    def test_accepts_chinese_filename(self):
        target = safe_join(TEST_RESULTS_DIR, "性能对比图.png")
        self.assertEqual(target.name, "性能对比图.png")


class DownloadEndpointTest(unittest.TestCase):
    """HTTP 层：穿越请求一律 404，正常文件仍 200。"""

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app, raise_server_exceptions=False)
        os.makedirs(TEST_RESULTS_DIR, exist_ok=True)
        cls.probe_name = "_p0_probe_download.txt"
        cls.probe_path = os.path.join(TEST_RESULTS_DIR, cls.probe_name)
        with open(cls.probe_path, "w", encoding="utf-8") as fh:
            fh.write("p0-probe")

    @classmethod
    def tearDownClass(cls):
        if os.path.exists(cls.probe_path):
            os.remove(cls.probe_path)

    def test_traversal_attempts_blocked(self):
        attacks = [
            "/download/..%5C..%5C.env",
            "/download/..%5Cdata%5Cauth.db",
            "/download/..%5Csecrets%5Cqweather_private.pem",
            "/download/..%5C..%5C.env.example",
            "/download/..%2F..%2F.env",
        ]
        for path in attacks:
            with self.subTest(path=path):
                resp = self.client.get(path)
                self.assertEqual(resp.status_code, 404, f"{path} 未被拦截")
                self.assertNotIn("JWT_SECRET_KEY", resp.text)

    def test_normal_artifact_still_downloadable(self):
        resp = self.client.get(f"/download/{self.probe_name}")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.content, b"p0-probe")

    def test_security_headers_present(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(resp.headers.get("X-Frame-Options"), "DENY")
        self.assertIn("Content-Security-Policy", resp.headers)
        self.assertIn("frame-ancestors 'none'", resp.headers["Content-Security-Policy"])
        self.assertTrue(resp.headers.get("Referrer-Policy"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
