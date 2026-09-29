# -*- coding: utf-8 -*-
"""批量生成管理员升级密钥。

用法（在 backend 目录下执行）:
    python scripts/generate_admin_keys.py            # 默认生成 5 个
    python scripts/generate_admin_keys.py 10         # 生成 10 个
    python scripts/generate_admin_keys.py 3 --remark "2026运营批次"

生成的密钥写入 admin_secret_key 表（enable=1，未使用）。
普通用户登录后，可在个人中心输入密钥升级为管理员；每个密钥仅可使用一次。
"""
import argparse
import os
import sys
from datetime import datetime

# 确保可以导入 app 包（脚本位于 backend/scripts/ 下）
BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_ROOT not in sys.path:
    sys.path.insert(0, BACKEND_ROOT)

from app.database import SessionLocal, init_db  # noqa: E402
from app.models.auth import AdminSecretKey  # noqa: E402
from app.utils.security import generate_admin_secret_key  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description="批量生成管理员升级密钥")
    parser.add_argument(
        "count", nargs="?", type=int, default=5,
        help="生成密钥数量（默认 5，范围 1-100）",
    )
    parser.add_argument(
        "--remark", default=None,
        help="为这批密钥添加备注（默认使用生成时间）",
    )
    args = parser.parse_args()

    if args.count < 1 or args.count > 100:
        print("错误：生成数量必须在 1-100 之间")
        sys.exit(1)

    # 确保数据表已建好、迁移已执行（幂等操作）
    init_db()

    remark = args.remark or "批量生成 " + datetime.utcnow().strftime("%Y-%m-%d %H:%M") + " UTC"

    db = SessionLocal()
    created = []
    try:
        for _ in range(args.count):
            # 极小概率碰撞，循环确保唯一
            while True:
                key = generate_admin_secret_key()
                exists = (
                    db.query(AdminSecretKey)
                    .filter(AdminSecretKey.secret_key == key)
                    .first()
                )
                if exists is None:
                    break
            record = AdminSecretKey(
                secret_key=key,
                remark=remark,
                enable=1,
            )
            db.add(record)
            created.append(key)
        db.commit()

        # 统计当前可用（启用且未使用）密钥总数
        available = (
            db.query(AdminSecretKey)
            .filter(AdminSecretKey.enable == 1, AdminSecretKey.used_by.is_(None))
            .count()
        )
    finally:
        db.close()

    # 输出结果（避免使用 emoji，兼容 Windows GBK 控制台）
    line = "=" * 72
    print("")
    print(line)
    print("  管理员升级密钥已生成: %d 个" % len(created))
    print(line)
    for i, key in enumerate(created, 1):
        print("  [%d] %s" % (i, key))
    print(line)
    print("  备注: %s" % remark)
    print("  当前可用密钥总数: %d 个（启用且未使用）" % available)
    print("  使用方式: 普通用户登录 -> 个人中心 -> 输入密钥升级为管理员")
    print("  注意: 每个密钥仅可使用一次，请妥善保管，勿公开泄露")
    print(line)
    print("")


if __name__ == "__main__":
    main()
