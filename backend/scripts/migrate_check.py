# -*- coding: utf-8 -*-
"""迁移演练的结构校验器（配合 deploy/migrate_drill.ps1 使用）。

为什么单独成文件：PowerShell 5 向原生进程传参时会吞掉内联脚本里的引号，
把校验逻辑写成文件可以避免这类转义陷阱，也便于本地手动复跑。

用法::

    python backend/scripts/migrate_check.py <db_path> upgraded   [required_tables]
    python backend/scripts/migrate_check.py <db_path> downgraded

    required_tables: 逗号分隔的关键表名，缺任一项即判定失败

退出码：0 通过；1 不通过（标准输出附带诊断信息）。
"""

from __future__ import annotations

import sqlite3
import sys
from typing import List

MIN_EXPECTED_TABLES = 20


def _business_tables(conn: sqlite3.Connection) -> List[str]:
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return sorted(name for (name,) in rows if not name.startswith("sqlite_"))


def _alembic_version(conn: sqlite3.Connection) -> str:
    try:
        row = conn.execute("SELECT version_num FROM alembic_version").fetchone()
    except sqlite3.DatabaseError:
        return "none"
    return row[0] if row else "none"


def main(argv: List[str]) -> int:
    if len(argv) < 3:
        print("用法: migrate_check.py <db_path> upgraded|downgraded [required_tables]")
        return 1

    db_path, mode = argv[1], argv[2]
    required = [item for item in (argv[3].split(",") if len(argv) > 3 else []) if item]

    conn = sqlite3.connect(db_path)
    try:
        tables = _business_tables(conn)
        version = _alembic_version(conn)
        print(f"TABLES={len(tables)}")
        print(f"VERSION={version}")
        print("NAMES=" + ",".join(tables))

        if mode == "upgraded":
            if version == "none":
                print("[FAIL] 缺少 alembic_version 记录")
                return 1
            missing = [name for name in required if name not in tables]
            if missing:
                print("[FAIL] 缺少关键表: " + ",".join(missing))
                return 1
            if len(tables) < MIN_EXPECTED_TABLES:
                print(f"[FAIL] 表数量异常偏少: {len(tables)} < {MIN_EXPECTED_TABLES}")
                return 1
            print("[OK] 升级后结构完整")
            return 0

        residual = [name for name in tables if name != "alembic_version"]
        if residual:
            print("[FAIL] downgrade 后仍残留业务表: " + ",".join(residual))
            return 1
        print("[OK] 回滚后业务表已清空")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
