# -*- coding: utf-8 -*-
"""手动执行访问日志保留策略：先归档 CSV，再分批清理超期数据。

用法（在 backend 目录下执行）::

    python scripts/prune_access_logs.py --days 30
    python scripts/prune_access_logs.py --days 30 --dry-run
    python scripts/prune_access_logs.py --days 30 --vacuum

说明：
    * 不传 ``--days`` 时读取 ``ACCESS_LOG_RETENTION_DAYS``（0 表示未启用）。
    * 归档目录默认 ``backend/data/access_log_archive``，归档完成才删除；
      归档行数不足会中止并报错，不会丢数据。
    * ``--vacuum`` 在清理后回收 SQLite 空洞（大库耗时较长，低峰期执行）。

退出码：0 成功；1 参数或执行失败。
"""

from __future__ import annotations

import argparse
import json
import os
import sys

BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_ROOT not in sys.path:
    sys.path.insert(0, BACKEND_ROOT)

from app.access_log import (  # noqa: E402
    DEFAULT_PRUNE_BATCH_SIZE,
    init_access_db,
    prune_access_logs,
    vacuum_access_db,
)
from app.config import DATA_DIR  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="访问日志保留策略（归档 + 清理）")
    parser.add_argument(
        "--days",
        type=int,
        default=None,
        help="保留天数；不传则读取环境变量 ACCESS_LOG_RETENTION_DAYS",
    )
    parser.add_argument(
        "--archive-dir",
        default=os.path.join(DATA_DIR, "access_log_archive"),
        help="归档目录（默认 backend/data/access_log_archive）；传空字符串则跳过归档",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=DEFAULT_PRUNE_BATCH_SIZE,
        help="每批删除行数（默认 %d）" % DEFAULT_PRUNE_BATCH_SIZE,
    )
    parser.add_argument("--vacuum", action="store_true", help="清理后执行 VACUUM")
    parser.add_argument("--dry-run", action="store_true", help="只统计，不归档也不删除")
    args = parser.parse_args()

    days = args.days
    if days is None:
        from app.settings import get_settings

        days = get_settings().access_log_retention_days
    if days is None or days <= 0:
        print("未配置保留天数（--days 或 ACCESS_LOG_RETENTION_DAYS），本次不执行清理。")
        return 0

    init_access_db()
    archive_dir = args.archive_dir or None
    summary = prune_access_logs(
        days,
        archive_dir=archive_dir,
        batch_size=max(1, args.batch_size),
        dry_run=args.dry_run,
    )
    if args.vacuum and not args.dry_run:
        vacuum_access_db()
        summary["vacuumed"] = True
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # 运维脚本：把失败原因直接打出来
        print("执行失败: %s" % exc, file=sys.stderr)
        sys.exit(1)
