# -*- coding: utf-8 -*-
"""访问日志保留策略回归：归档、分批清理、dry-run、失败保护。

使用独立临时 SQLite，不触碰 data/access_log.db。
"""

import csv
import os
import shutil
import sys
import tempfile
import unittest
from datetime import timedelta

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import access_log
from app.access_log import AccessBase, AccessLog, prune_access_logs, vacuum_access_db
from app.settings import Settings
from app.utils.timeutil import utcnow


class RetentionBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="access_retention_")
        self.db_path = os.path.join(self.tmp, "access_log.db")
        self.engine = create_engine("sqlite:///" + self.db_path.replace("\\", "/"))
        AccessBase.metadata.create_all(bind=self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.now = utcnow()

    def tearDown(self):
        self.engine.dispose()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _insert_rows(self, count, days_ago, prefix="row"):
        with self.Session() as db:
            for i in range(count):
                db.add(
                    AccessLog(
                        timestamp=self.now - timedelta(days=days_ago, seconds=i),
                        ip="10.0.0.%d" % (i % 250),
                        method="GET",
                        path="/api/%s/%d" % (prefix, i),
                        status_code=200,
                        latency_ms=12,
                        user_agent="ua",
                        referer="",
                        uid=None,
                    )
                )
            db.commit()

    def _count(self):
        with self.Session() as db:
            return db.query(AccessLog).count()


class PruneAccessLogsTest(RetentionBase):
    def test_disabled_when_days_not_positive(self):
        self._insert_rows(3, days_ago=100)
        summary = prune_access_logs(0, now=self.now, engine=self.engine)
        self.assertTrue(summary["skipped"])
        self.assertEqual(summary["deleted"], 0)
        self.assertEqual(self._count(), 3)

    def test_dry_run_counts_without_touching_data(self):
        self._insert_rows(4, days_ago=100)
        archive_dir = os.path.join(self.tmp, "archive")
        summary = prune_access_logs(
            30, now=self.now, archive_dir=archive_dir, dry_run=True, engine=self.engine
        )
        self.assertEqual(summary["matched"], 4)
        self.assertEqual(summary["deleted"], 0)
        self.assertEqual(self._count(), 4)
        self.assertFalse(os.path.exists(archive_dir))

    def test_archive_then_prune_in_batches(self):
        self._insert_rows(5, days_ago=40, prefix="old")
        self._insert_rows(3, days_ago=1, prefix="new")
        archive_dir = os.path.join(self.tmp, "archive")

        summary = prune_access_logs(
            30, now=self.now, archive_dir=archive_dir, batch_size=2, engine=self.engine
        )

        self.assertEqual(summary["matched"], 5)
        self.assertEqual(summary["archived"], 5)
        self.assertEqual(summary["deleted"], 5)
        self.assertEqual(summary["batches"], 3)  # 2 + 2 + 1
        self.assertEqual(self._count(), 3)  # 仅保留 1 天内的新日志

        archive_file = summary["archive_file"]
        self.assertTrue(os.path.isfile(archive_file))
        with open(archive_file, encoding="utf-8", newline="") as fh:
            rows = list(csv.reader(fh))
        self.assertEqual(rows[0], list(access_log._ARCHIVE_COLUMNS))
        self.assertEqual(len(rows), 6)  # 表头 + 5 条旧日志
        self.assertTrue(all("/api/old/" in r[4] for r in rows[1:]))

    def test_archive_failure_aborts_delete(self):
        self._insert_rows(4, days_ago=40)
        archive_dir = os.path.join(self.tmp, "archive")
        original = access_log._archive_old_rows

        def _partial(session_factory, cutoff, path):
            return 1  # 模拟归档不完整

        access_log._archive_old_rows = _partial
        try:
            with self.assertRaises(RuntimeError):
                prune_access_logs(30, now=self.now, archive_dir=archive_dir, engine=self.engine)
        finally:
            access_log._archive_old_rows = original
        # 归档失败时一行都不能删
        self.assertEqual(self._count(), 4)

    def test_prune_without_archive(self):
        self._insert_rows(2, days_ago=40)
        summary = prune_access_logs(30, now=self.now, archive_dir=None, engine=self.engine)
        self.assertEqual(summary["deleted"], 2)
        self.assertIsNone(summary["archive_file"])
        self.assertEqual(self._count(), 0)

    def test_vacuum_after_prune(self):
        self._insert_rows(3, days_ago=40)
        prune_access_logs(30, now=self.now, engine=self.engine)
        vacuum_access_db(self.engine)  # 不应抛异常
        self.assertEqual(self._count(), 0)


class RetentionConfigTest(unittest.TestCase):
    def test_default_retention_disabled(self):
        """默认不开启自动清理，避免未经配置就删除历史日志。"""
        default = Settings.model_fields["access_log_retention_days"].default
        self.assertEqual(default, 0)

    def test_trusted_proxies_default_loopback_only(self):
        """默认只信任本机回环代理，避免开箱即信任意转发头。"""
        default = Settings.model_fields["trusted_proxies"].default
        self.assertEqual(default, "127.0.0.1,::1")


if __name__ == "__main__":
    unittest.main(verbosity=2)
