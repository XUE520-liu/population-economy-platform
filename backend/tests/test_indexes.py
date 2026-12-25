# -*- coding: utf-8 -*-
"""索引审查回归测试（C 档）。

三件事：
    1. 热点查询的 EXPLAIN QUERY PLAN 不得出现全表扫描与临时排序；
    2. 关键复合索引必须存在且列顺序正确（防止被误删或改序）；
    3. Alembic 迁移建出的索引集合必须与模型完全一致（防止模型与迁移脱节）。

注意：SQLite 在无统计信息时也按索引可用性给出计划，因此空库即可验证。
"""

import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from sqlalchemy import create_engine, text

from app.database import Base
import app.models.auth  # noqa: F401
import app.models.community  # noqa: F401
import app.models.download  # noqa: F401
import app.models.user_content  # noqa: F401

# 模型层承诺的复合索引：(索引名, 表名, 列顺序)
EXPECTED_INDEXES = [
    ("ix_posts_feed", "posts", ["status", "visibility", "created_at", "id"]),
    ("ix_posts_author_created", "posts", ["author_uid", "created_at", "id"]),
    ("ix_posts_hot", "posts", ["like_count", "comment_count", "id"]),
    ("ix_comments_post_depth_created", "comments", ["post_id", "depth", "created_at"]),
    ("ix_post_images_post_sort", "post_images", ["post_id", "sort_order"]),
    ("ix_notifications_user_read_created", "notifications", ["user_uid", "is_read", "created_at"]),
    ("ix_bookmarks_user_created", "bookmarks", ["user_uid", "created_at"]),
    ("ix_reports_status_created", "reports", ["status", "created_at"]),
    ("ix_reports_severity_status", "reports", ["severity", "status"]),
    ("ix_reports_target", "reports", ["target_type", "target_id"]),
    ("ix_reports_reporter_target", "reports", ["reporter_uid", "target_type", "target_id"]),
    ("ix_audit_logs_operator_created", "audit_logs", ["operator_uid", "created_at"]),
    ("ix_audit_logs_action_created", "audit_logs", ["action", "created_at"]),
    ("ix_audit_logs_target", "audit_logs", ["target_type", "target_id"]),
    ("ix_audit_logs_created", "audit_logs", ["created_at"]),
    ("ix_reputation_logs_user_created", "reputation_logs", ["user_uid", "created_at"]),
    ("ix_jury_applications_status_created", "jury_applications", ["status", "created_at"]),
    ("ix_user_favorites_user_type_created", "user_favorites", ["user_uid", "item_type", "created_at"]),
]

# 必须命中的热点查询（与 app 代码里的过滤/排序保持一致）
HOT_QUERIES = [
    (
        "posts 公共列表",
        "SELECT * FROM posts WHERE status = 1 AND visibility = 1 "
        "ORDER BY created_at DESC, id DESC LIMIT 20",
    ),
    (
        "posts 游标续页",
        "SELECT * FROM posts WHERE status = 1 AND visibility = 1 "
        "AND (created_at < '2026-01-01' OR (created_at = '2026-01-01' AND id < 50)) "
        "ORDER BY created_at DESC, id DESC LIMIT 21",
    ),
    (
        "posts 我的帖子",
        "SELECT * FROM posts WHERE status != 0 AND author_uid = 5 "
        "ORDER BY created_at DESC, id DESC LIMIT 20",
    ),
    (
        "posts 热门排序",
        "SELECT * FROM posts WHERE status != 0 "
        "ORDER BY like_count DESC, comment_count DESC, id DESC LIMIT 20",
    ),
    (
        "comments 评论树",
        "SELECT * FROM comments WHERE post_id = 3 AND status != 0 " "ORDER BY depth ASC, created_at ASC",
    ),
    (
        "notifications 未读列表",
        "SELECT * FROM notifications WHERE user_uid = 1 AND is_read = 0 " "ORDER BY created_at DESC LIMIT 20",
    ),
    ("bookmarks 我的收藏", "SELECT * FROM bookmarks WHERE user_uid = 1 " "ORDER BY created_at DESC LIMIT 20"),
    ("reports 管理列表", "SELECT * FROM reports WHERE status = 1 ORDER BY created_at DESC LIMIT 20"),
    ("reports 同目标计数", "SELECT count(*) FROM reports WHERE target_type = 'post' AND target_id = 3"),
    (
        "reports 重复举报检查",
        "SELECT * FROM reports WHERE reporter_uid = 1 AND target_type = 'post' "
        "AND target_id = 3 AND status IN (0, 1, 2) LIMIT 1",
    ),
    (
        "audit_logs 按操作人",
        "SELECT * FROM audit_logs WHERE operator_uid = 1 "
        "AND created_at >= '2026-01-01' ORDER BY created_at DESC LIMIT 20",
    ),
    (
        "audit_logs 按动作",
        "SELECT * FROM audit_logs WHERE action = 'create_post' "
        "AND created_at >= '2026-01-01' ORDER BY created_at DESC LIMIT 20",
    ),
    (
        "reputation_logs 用户流水",
        "SELECT * FROM reputation_logs WHERE user_uid = 1 " "ORDER BY created_at DESC LIMIT 20",
    ),
    (
        "jury_applications 按状态",
        "SELECT * FROM jury_applications WHERE status = 0 " "ORDER BY created_at DESC LIMIT 20",
    ),
    (
        "user_favorites 用户收藏",
        "SELECT * FROM user_favorites WHERE user_uid = 1 AND item_type = 'news' " "ORDER BY created_at DESC",
    ),
    ("post_images 取图", "SELECT * FROM post_images WHERE post_id = 3 ORDER BY sort_order ASC"),
]


def _explain(conn, sql: str) -> list:
    rows = conn.execute(text("EXPLAIN QUERY PLAN " + sql)).fetchall()
    return [str(row[-1]) for row in rows]


class QueryPlanTest(unittest.TestCase):
    """热点查询不得全表扫描，也不得临时排序。"""

    @classmethod
    def setUpClass(cls):
        cls.engine = create_engine("sqlite://")
        Base.metadata.create_all(bind=cls.engine)

    @classmethod
    def tearDownClass(cls):
        cls.engine.dispose()

    def test_hot_queries_use_index_without_temp_sort(self):
        with self.engine.connect() as conn:
            for label, sql in HOT_QUERIES:
                with self.subTest(query=label):
                    plan = "\n".join(_explain(conn, sql))
                    self.assertNotIn("USE TEMP B-TREE", plan, "%s 仍有临时排序:\n%s" % (label, plan))
                    self.assertIn("USING", plan, "%s 未走索引:\n%s" % (label, plan))
                    for line in plan.splitlines():
                        # 仅允许 "SCAN x USING INDEX ..."（按索引顺序扫描），
                        # 不允许全表扫描 "SCAN x"
                        if line.startswith("SCAN ") and "USING" not in line:
                            self.fail("%s 出现全表扫描: %s" % (label, line))


class IndexInventoryTest(unittest.TestCase):
    """索引清单必须与模型声明一致（防误删、防改列顺序）。"""

    def test_expected_indexes_exist_with_columns(self):
        for name, table_name, columns in EXPECTED_INDEXES:
            with self.subTest(index=name):
                table = Base.metadata.tables[table_name]
                index = next((i for i in table.indexes if i.name == name), None)
                self.assertIsNotNone(index, "缺少索引 %s" % name)
                self.assertEqual([c.name for c in index.columns], columns)

    def test_redundant_single_column_indexes_removed(self):
        """被唯一约束 / 复合索引前缀覆盖的单列索引应已移除。"""
        removed = {
            "ix_posts_author_uid",
            "ix_comments_post_id",
            "ix_post_images_post_id",
            "ix_notifications_user_uid",
            "ix_bookmarks_user_uid",
            "ix_reports_reporter_uid",
            "ix_reports_target_id",
            "ix_audit_logs_operator_uid",
            "ix_reputation_logs_user_uid",
            "ix_jury_votes_report_id",
            "ix_likes_user_uid",
            "ix_user_favorites_user_uid",
        }
        declared = {index.name for table in Base.metadata.tables.values() for index in table.indexes}
        self.assertEqual(declared & removed, set())


class MigrationSyncTest(unittest.TestCase):
    """Alembic 升级后的索引集合必须与 create_all 完全一致。"""

    def test_migration_creates_same_indexes_as_models(self):
        tmp = tempfile.mkdtemp(prefix="idx_sync_")
        meta_db = os.path.join(tmp, "meta.db")
        mig_db = os.path.join(tmp, "mig.db")
        try:
            engine = create_engine("sqlite:///" + meta_db.replace("\\", "/"))
            Base.metadata.create_all(bind=engine)
            engine.dispose()

            env = dict(os.environ)
            env["ALEMBIC_DB_URL"] = "sqlite:///" + mig_db.replace("\\", "/")
            result = subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", "head"],
                cwd=BACKEND_DIR,
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(
                result.returncode,
                0,
                "alembic upgrade 失败:\n%s\n%s" % (result.stdout[-2000:], result.stderr[-2000:]),
            )

            self.assertEqual(_index_names(mig_db), _index_names(meta_db))
        finally:
            for path in (meta_db, mig_db):
                if os.path.exists(path):
                    os.remove(path)
            if os.path.isdir(tmp):
                os.rmdir(tmp)


def _index_names(db_path: str) -> list:
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'index' "
            "AND name NOT LIKE 'sqlite_%' AND sql IS NOT NULL"
        ).fetchall()
        return sorted(r[0] for r in rows)
    finally:
        conn.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
