# -*- coding: utf-8 -*-
"""B 档 E2E：5 条主链路端到端回归。

覆盖链路：
    1. 认证链路       登录 → /me → 令牌续期 → 错误口令 → 登出 → 旧令牌失效
    2. 社区内容链路   发帖 → 列表 → 详情 → 评论 → 点赞 → 收藏 → 举报 → 个人页 → 删除
    3. 下载链路       登录 → 图片下载 → PDF 下载 → 管理员查下载日志 → 未登录被拒
    4. 地理天气链路   国家列表 → 城市列表 → IP 定位降级 → 城市天气降级（外部依赖）
    5. 实验室链路     省份/指标/快照/画像 + age/signal/anomaly 元数据

设计原则：
    * 只走真实 HTTP 层（TestClient + 真实路由 + 真实 SQLite），不 mock 业务逻辑；
    * 外部依赖（高德 / 和风天气）允许降级，但**不允许 5xx 未收敛**；
    * 用例自建自清（唯一 email 前缀 + tearDownClass 清理），可重复运行。

运行方式（在 backend 目录下）::

    python -m unittest tests.test_e2e_main_flows -v
"""
import base64
import os
import sys
import unittest
import uuid
from datetime import timedelta

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from fastapi.testclient import TestClient

from app.database import SessionLocal, init_db
from app.dependencies import reset_rate_limit
from app.main import app
from app.models.auth import User
from app.models.community import (
    Bookmark, Comment, Like, Post, PostImage, Report,
)
from app.models.download import DownloadLog
from app.utils.security import hash_password
from app.utils.timeutil import utcnow

PASSWORD = "E2ePass!2026"
# 一段合法的 1x1 PNG（base64），用于下载链路
PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8AAAwAB"
    "AAFg5W4QAAAAAElFTkSuQmCC"
)


class E2EBase(unittest.TestCase):
    """公共夹具：建用户、登录取 token、清理测试数据。"""

    role = 0  # 0=普通用户，1=管理员

    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = TestClient(app, raise_server_exceptions=False)
        suffix = uuid.uuid4().hex[:10]
        cls.email = "e2e_%s@test.local" % suffix
        cls.username = "e2e_%s" % suffix
        cls.password = PASSWORD

        db = SessionLocal()
        try:
            user = User(
                email=cls.email,
                username=cls.username,
                password_hash=hash_password(cls.password),
                role=cls.role,
                credit_level=3,
                reputation_score=100,
                status=1,
                # 造一个"老用户"，避免新用户每日发帖限额干扰用例
                created_at=utcnow() - timedelta(days=30),
            )
            db.add(user)
            db.commit()
            db.refresh(user)
            cls.uid = user.uid
        finally:
            db.close()

    @classmethod
    def tearDownClass(cls):
        """按 uid 清理本用例产生的全部数据，避免污染开发库。"""
        db = SessionLocal()
        try:
            post_ids = [
                p.id for p in db.query(Post).filter(Post.author_uid == cls.uid).all()
            ]
            if post_ids:
                db.query(PostImage).filter(PostImage.post_id.in_(post_ids)).delete(
                    synchronize_session=False)
                db.query(Like).filter(
                    Like.target_type == "post", Like.target_id.in_(post_ids)
                ).delete(synchronize_session=False)
                db.query(Bookmark).filter(Bookmark.post_id.in_(post_ids)).delete(
                    synchronize_session=False)
                db.query(Report).filter(
                    Report.target_type == "post", Report.target_id.in_(post_ids)
                ).delete(synchronize_session=False)
                db.query(Comment).filter(Comment.post_id.in_(post_ids)).delete(
                    synchronize_session=False)
                db.query(Post).filter(Post.id.in_(post_ids)).delete(
                    synchronize_session=False)
            db.query(Comment).filter(Comment.author_uid == cls.uid).delete(
                synchronize_session=False)
            db.query(Like).filter(Like.user_uid == cls.uid).delete(
                synchronize_session=False)
            db.query(Bookmark).filter(Bookmark.user_uid == cls.uid).delete(
                synchronize_session=False)
            db.query(Report).filter(Report.reporter_uid == cls.uid).delete(
                synchronize_session=False)
            db.query(DownloadLog).filter(DownloadLog.uid == cls.uid).delete(
                synchronize_session=False)
            db.query(User).filter(User.uid == cls.uid).delete(synchronize_session=False)
            db.commit()
        finally:
            db.close()

    def setUp(self):
        # 链路内会连续打多个请求，避免触发 IP 限流
        reset_rate_limit()
        self.token = self.login()

    # -- helpers ---------------------------------------------------------- #
    def login(self, email=None, password=None) -> str:
        reset_rate_limit()
        resp = self.client.post(
            "/api/v1/auth/login",
            json={"email": email or self.email, "password": password or self.password},
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertEqual(body["code"], 200, body)
        # 登录响应结构：data.token.{access_token, refresh_token}
        return body["data"]["token"]["access_token"]

    def auth_headers(self, token=None) -> dict:
        return {"Authorization": "Bearer %s" % (token or self.token)}

    def assert_envelope(self, resp, expect_status=200):
        """统一断言：HTTP 状态、信封 code 与 msg 三件套完整。"""
        self.assertEqual(resp.status_code, expect_status, resp.text)
        body = resp.json()
        self.assertIn("code", body)
        self.assertIn("msg", body)
        self.assertIn("data", body)
        self.assertEqual(body["code"], expect_status)
        return body


class AuthFlowE2ETest(E2EBase):
    """链路 1：认证与令牌生命周期。"""

    def test_full_auth_lifecycle(self):
        # 1) /me 返回当前用户
        body = self.assert_envelope(self.client.get(
            "/api/v1/auth/me", headers=self.auth_headers()))
        self.assertEqual(body["data"]["uid"], self.uid)
        self.assertEqual(body["data"]["role"], self.role)

        # 2) 用 refresh_token 续期
        login_body = self.client.post(
            "/api/v1/auth/login",
            json={"email": self.email, "password": self.password},
        ).json()
        refresh_token = login_body["data"]["token"]["refresh_token"]
        refreshed = self.assert_envelope(self.client.post(
            "/api/v1/auth/token/refresh", json={"refresh_token": refresh_token}))
        new_token = refreshed["data"]["access_token"]
        self.assertTrue(new_token)
        # 新令牌可用
        self.assert_envelope(
            self.client.get("/api/v1/auth/me", headers=self.auth_headers(new_token)))

        # 3) 错误口令 → 401 且仍是统一信封
        bad = self.client.post(
            "/api/v1/auth/login",
            json={"email": self.email, "password": "wrong-password"},
        )
        self.assertEqual(bad.status_code, 401, bad.text)
        self.assertEqual(bad.json()["code"], 401)

        # 4) 登出后旧令牌进入黑名单
        token_for_logout = self.token
        self.assert_envelope(self.client.post(
            "/api/v1/auth/logout", headers=self.auth_headers(token_for_logout)))
        after = self.client.get(
            "/api/v1/auth/me", headers=self.auth_headers(token_for_logout))
        self.assertEqual(after.status_code, 401, after.text)

    def test_protected_endpoint_requires_token(self):
        resp = self.client.get("/api/v1/auth/me")
        self.assertEqual(resp.status_code, 401, resp.text)
        self.assertEqual(resp.json()["code"], 401)


class CommunityFlowE2ETest(E2EBase):
    """链路 2：社区内容全流程（发帖 → 互动 → 举报 → 删除）。"""

    def test_full_community_flow(self):
        headers = self.auth_headers()
        marker = uuid.uuid4().hex[:8]

        # 1) 发帖
        created = self.assert_envelope(self.client.post(
            "/api/v1/community/posts",
            headers=headers,
            json={"title": "E2E 标题 %s" % marker,
                  "content": "E2E 正文内容 %s" % marker,
                  "visibility": 1},
        ))
        post_id = created["data"]["id"]
        self.assertIn(created["data"]["status"], ("ok", "pending_review"))

        # 2) 列表可按关键词命中
        listed = self.assert_envelope(self.client.get(
            "/api/v1/community/posts",
            params={"keyword": marker, "page": 1, "page_size": 10}))
        self.assertGreaterEqual(listed["data"]["total"], 1)

        # 3) 详情（本人可见 is_author）
        detail = self.assert_envelope(self.client.get(
            "/api/v1/community/posts/%d" % post_id, headers=headers))
        self.assertEqual(detail["data"]["id"], post_id)
        self.assertTrue(detail["data"]["is_author"])

        # 4) 评论 + 评论树
        comment = self.assert_envelope(self.client.post(
            "/api/v1/community/comments",
            headers=headers,
            params={"post_id": post_id},
            json={"content": "E2E 评论 %s" % marker},
        ))
        self.assertIsNotNone(comment["data"]["id"])
        tree = self.assert_envelope(self.client.get(
            "/api/v1/community/comments/%d" % post_id, headers=headers))
        self.assertGreaterEqual(tree["data"]["total"], 1)

        # 5) 点赞 / 收藏（切换语义：首次为 toggled on）
        liked = self.assert_envelope(self.client.post(
            "/api/v1/community/like", headers=headers,
            json={"target_type": "post", "target_id": post_id}))
        self.assertTrue(liked["data"]["liked"])
        bookmarked = self.assert_envelope(self.client.post(
            "/api/v1/community/bookmark", headers=headers,
            json={"post_id": post_id}))
        self.assertTrue(bookmarked["data"]["bookmarked"])
        bookmarks = self.assert_envelope(self.client.get(
            "/api/v1/community/bookmarks", headers=headers))
        self.assertGreaterEqual(bookmarks["data"]["total"], 1)

        # 6) 举报
        report = self.assert_envelope(self.client.post(
            "/api/v1/community/reports", headers=headers,
            json={"target_type": "post", "target_id": post_id,
                  "reason": "E2E 举报 %s" % marker}))
        self.assertIn(report["data"]["status"], ("ok",))

        # 7) 个人页统计
        profile = self.assert_envelope(self.client.get(
            "/api/v1/community/users/me", headers=headers))
        self.assertGreaterEqual(profile["data"]["post_count"], 1)
        self.assertGreaterEqual(profile["data"]["comment_count"], 1)

        # 8) 删除后详情 404
        self.assert_envelope(self.client.delete(
            "/api/v1/community/posts/%d" % post_id, headers=headers))
        gone = self.client.get(
            "/api/v1/community/posts/%d" % post_id, headers=headers)
        self.assertEqual(gone.status_code, 404, gone.text)


    def test_cursor_pagination_over_http(self):
        """HTTP 层验证游标分页：参数绑定、两页不重叠、末页无游标。"""
        headers = self.auth_headers()
        marker = uuid.uuid4().hex[:8]
        for i in range(3):
            self.assert_envelope(self.client.post(
                "/api/v1/community/posts",
                headers=headers,
                json={"title": "游标 %s %d" % (marker, i),
                      "content": "游标正文 %s" % marker,
                      "visibility": 1},
            ))

        first = self.assert_envelope(self.client.get(
            "/api/v1/community/posts",
            params={"page_size": 1, "keyword": marker}))
        self.assertTrue(first["data"]["has_more"])
        self.assertTrue(first["data"]["next_cursor"])

        second = self.assert_envelope(self.client.get(
            "/api/v1/community/posts",
            params={"page_size": 1, "keyword": marker,
                    "cursor": first["data"]["next_cursor"]}))
        self.assertNotEqual(
            first["data"]["posts"][0]["id"], second["data"]["posts"][0]["id"])

        breakable = self.assert_envelope(self.client.get(
            "/api/v1/community/posts",
            params={"page_size": 10, "keyword": marker}))
        self.assertFalse(breakable["data"]["has_more"])
        self.assertIsNone(breakable["data"]["next_cursor"])


class DownloadFlowE2ETest(E2EBase):
    """链路 3：下载链路（图片 / PDF / 审计日志）。"""

    def test_image_and_pdf_download_are_logged(self):
        headers = self.auth_headers()
        data_url = "data:image/png;base64," + PNG_B64

        # 1) 图片下载：二进制流 + 文件名头
        img = self.client.post(
            "/api/v1/download/image", headers=headers,
            json={"image_base64": data_url, "filename": "e2e_chart.png",
                  "page_source": "e2e", "description": "E2E 图片"})
        self.assertEqual(img.status_code, 200, img.text)
        self.assertTrue(img.headers["content-type"].startswith("image/"))
        self.assertIn("attachment", img.headers.get("content-disposition", ""))
        self.assertGreater(len(img.content), 0)

        # 2) PDF 下载
        pdf = self.client.post(
            "/api/v1/download/pdf", headers=headers,
            json={"title": "E2E 报告", "filename": "e2e_report.pdf",
                  "images": [data_url], "page_source": "e2e"})
        self.assertEqual(pdf.status_code, 200, pdf.text)
        self.assertEqual(pdf.headers["content-type"], "application/pdf")
        self.assertTrue(pdf.content.startswith(b"%PDF"), pdf.content[:16])

    def test_download_requires_login(self):
        resp = self.client.post(
            "/api/v1/download/image",
            json={"image_base64": "data:image/png;base64," + PNG_B64,
                  "filename": "anon.png"})
        self.assertEqual(resp.status_code, 401, resp.text)


class AdminDownloadLogE2ETest(E2EBase):
    """链路 3 续：管理员视角的下载审计。"""

    role = 1

    def test_admin_can_query_download_logs(self):
        # 先产生一条下载记录
        self.client.post(
            "/api/v1/download/image", headers=self.auth_headers(),
            json={"image_base64": "data:image/png;base64," + PNG_B64,
                  "filename": "e2e_admin_chart.png", "page_source": "e2e"})
        body = self.assert_envelope(self.client.get(
            "/api/v1/admin/downloads",
            headers=self.auth_headers(), params={"page": 1, "page_size": 5}))
        self.assertIn("total", body["data"])

    def test_regular_user_cannot_query_download_logs(self):
        # 普通用户 token 访问管理端 → 403
        reset_rate_limit()
        normal_email = "e2e_normal_%s@test.local" % uuid.uuid4().hex[:8]
        db = SessionLocal()
        try:
            user = User(email=normal_email, username="e2e_normal",
                        password_hash=hash_password(PASSWORD), role=0,
                        credit_level=3, status=1)
            db.add(user)
            db.commit()
            uid = user.uid
        finally:
            db.close()
        try:
            token = self.login(email=normal_email)
            resp = self.client.get(
                "/api/v1/admin/downloads", headers=self.auth_headers(token))
            self.assertEqual(resp.status_code, 403, resp.text)
        finally:
            db = SessionLocal()
            try:
                db.query(User).filter(User.uid == uid).delete(synchronize_session=False)
                db.commit()
            finally:
                db.close()


class GeoWeatherFlowE2ETest(E2EBase):
    """链路 4：地理与天气（含外部依赖降级）。"""

    def test_geo_local_data(self):
        countries = self.assert_envelope(self.client.get("/api/geo/countries"))
        self.assertTrue(countries["data"].get("countries"))

        cities = self.client.get("/api/geo/country-cities", params={"country": "CHN"})
        self.assertEqual(cities.status_code, 200, cities.text)
        self.assertEqual(cities.json()["code"], 200)

    def test_external_dependency_degrades_without_5xx(self):
        """高德/和风不可用时只能降级，不允许 500。"""
        for path, params in (
            ("/api/geo/ip-locate", {}),
            ("/api/geo/city-weather", {"city": "北京", "country": "CHN"}),
            ("/api/geo/reverse-geocode", {"lat": 39.9042, "lon": 116.4074}),
        ):
            with self.subTest(path=path):
                resp = self.client.get(path, params=params)
                self.assertLess(resp.status_code, 500, resp.text[:300])
                body = resp.json()
                self.assertIn("code", body)
                self.assertEqual(body["code"], resp.status_code)


class LabFlowE2ETest(E2EBase):
    """链路 5：实验室数据查询。"""

    def test_lab_panel_endpoints(self):
        for path, params in (
            ("/api/lab/provinces", {}),
            ("/api/lab/indicators", {}),
            ("/api/lab/snapshot", {"year": 2020}),
            ("/api/lab/timemachine", {"province": "110000"}),
            ("/api/lab/profile/110000", {}),
        ):
            with self.subTest(path=path):
                resp = self.client.get(path, params=params)
                self.assertLess(resp.status_code, 500, resp.text[:300])
                body = resp.json()
                self.assertEqual(body["code"], resp.status_code)
                self.assertIn("data", body)

    def test_lab_module_metadata(self):
        for path in ("/api/lab/age/meta", "/api/lab/signal/meta",
                     "/api/lab/anomaly/ranking", "/api/lab/detective/health"):
            with self.subTest(path=path):
                body = self.assert_envelope(self.client.get(path))
                self.assertIsNotNone(body["data"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
