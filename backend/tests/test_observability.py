# -*- coding: utf-8 -*-
"""P1 回归：健康探针、指标导出、request_id 与配置校验。

运行方式（在 backend 目录下）::

    python -m unittest tests.test_observability -v
"""
import os
import sys
import unittest

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from fastapi.testclient import TestClient

from app.main import app
from app.settings import Settings, collect_problems


class ProbeEndpointTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app, raise_server_exceptions=False)

    def test_healthz(self):
        resp = self.client.get("/healthz")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "ok")

    def test_readyz_reports_checks(self):
        resp = self.client.get("/readyz")
        self.assertIn(resp.status_code, (200, 503))
        body = resp.json()
        self.assertIn("checks", body)
        self.assertEqual(body["checks"]["db"], "ok")
        self.assertIn("disk", body["checks"])

    def test_readyz_not_in_openapi(self):
        schema = self.client.get("/openapi.json").json()
        self.assertNotIn("/readyz", schema["paths"])
        self.assertNotIn("/metrics", schema["paths"])

    def test_metrics_exposition_format(self):
        self.client.get("/api/economy/countries")   # 产生一条可采集的样本
        resp = self.client.get("/metrics")
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.headers["content-type"].startswith("text/plain"))
        body = resp.text
        self.assertIn("# TYPE http_requests_total counter", body)
        self.assertIn("# TYPE http_request_duration_seconds histogram", body)
        self.assertIn("app_build_info", body)
        self.assertIn('le="+Inf"', body)

    def test_metrics_uses_route_template(self):
        self.client.get("/api/economy/countries")
        body = self.client.get("/metrics").text
        # 路由模板而非真实路径，避免高基数
        self.assertIn('path="/api/economy/countries"', body)
        self.assertNotIn('path="/api/economy/countries?', body)

    def test_request_id_roundtrip(self):
        resp = self.client.get("/healthz", headers={"X-Request-ID": "trace-abc-123"})
        self.assertEqual(resp.headers.get("X-Request-ID"), "trace-abc-123")

    def test_request_id_generated_when_absent(self):
        resp = self.client.get("/healthz")
        rid = resp.headers.get("X-Request-ID")
        self.assertTrue(rid)
        self.assertEqual(len(rid), 12)

    def test_capacity_gauges_exported(self):
        """D2：/metrics 抓取前刷新容量与就绪 gauge，供 ADR-001 触发器告警。"""
        body = self.client.get("/metrics").text
        for name in (
            "app_ready",
            "disk_free_bytes",
            "disk_free_ratio",
            "auth_db_bytes",
            "access_log_db_bytes",
        ):
            self.assertIn("# TYPE %s gauge" % name, body)
        # 已写入样本值（非仅声明）
        self.assertRegex(body, r"(?m)^disk_free_ratio\{?\}? [0-9.]+$")
        self.assertRegex(body, r"(?m)^app_ready\{?\}? [01]$")


class DeployAlertRulesTest(unittest.TestCase):
    """D2 运维配置防漂移：告警规则文件与 compose 挂载必须配套。"""

    def _deploy_dir(self) -> str:
        return os.path.join(os.path.dirname(BACKEND_DIR), "deploy")

    def test_alerts_yml_covers_adr_triggers(self):
        import yaml

        path = os.path.join(self._deploy_dir(), "alerts.yml")
        with open(path, encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
        names = {
            rule["alert"]
            for group in data["groups"]
            for rule in group["rules"]
        }
        for expected in (
            "AppNotReady",
            "HighHttpErrorRate",
            "HighLatencyP99",
            "DiskSpaceLow",
            "AuthDbTooLarge",
        ):
            self.assertIn(expected, names)

    def test_prometheus_and_compose_wire_alerts(self):
        import yaml

        deploy_dir = self._deploy_dir()
        with open(os.path.join(deploy_dir, "prometheus.yml"), encoding="utf-8") as fh:
            prom = yaml.safe_load(fh)
        self.assertIn("/etc/prometheus/alerts.yml", prom["rule_files"])

        with open(os.path.join(deploy_dir, "docker-compose.yml"), encoding="utf-8") as fh:
            compose = yaml.safe_load(fh)
        volumes = compose["services"]["prometheus"]["volumes"]
        self.assertTrue(
            any("alerts.yml:/etc/prometheus/alerts.yml" in v for v in volumes),
            volumes,
        )


class SettingsValidationTest(unittest.TestCase):
    def test_prod_rejects_placeholder_secret(self):
        s = Settings(
            app_env="prod",
            jwt_secret_key="change-me-to-a-long-random-string",
            admin_password="Aa1!kgUZiWxAkUaS",
        )
        fatal, _ = collect_problems(s)
        self.assertTrue(any("JWT_SECRET_KEY" in item for item in fatal))

    def test_prod_accepts_strong_secret(self):
        s = Settings(
            app_env="prod",
            jwt_secret_key="fIn-CzAW7fo1DuKyIpP2270Lz0hNtCe5vtxhLoyiyV5sWOr5dZZAgxxsRZNNt0ow",
            admin_password="Aa1!kgUZiWxAkUaS",
            admin_email="ops@example.org",
        )
        fatal, _ = collect_problems(s)
        self.assertEqual(fatal, [])

    def test_dev_downgrades_to_warning(self):
        s = Settings(app_env="dev", jwt_secret_key="", admin_password="")
        fatal, warn = collect_problems(s)
        self.assertEqual(fatal, [])
        self.assertTrue(any("JWT_SECRET_KEY" in item for item in warn))

    def test_short_secret_rejected_in_prod(self):
        s = Settings(app_env="prod", jwt_secret_key="short", admin_password="Aa1!kgUZiWxAkUaS")
        fatal, _ = collect_problems(s)
        self.assertTrue(fatal)


if __name__ == "__main__":
    unittest.main(verbosity=2)
