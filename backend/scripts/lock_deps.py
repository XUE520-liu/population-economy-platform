# -*- coding: utf-8 -*-
"""依赖锁文件生成器（离线可用）。

背景
----
生产部署要求"同一份代码 → 同一套依赖版本"，因此仓库维护：

    requirements.txt      # 意图：直接依赖 + 兼容范围（人工维护）
    requirements.lock     # 解析结果：全部直接/传递依赖的精确版本（自动生成）

本脚本在**无网络**环境下也能工作：它读取当前环境已安装的包元数据
（``importlib.metadata``）解析完整依赖闭包并写出 ``requirements.lock``。
适用前提是"这台机器上跑通过的版本组合"，可作为可复现基线。

有网络时的标准做法（推荐，能拿到最新安全版本）：

    pip install pip-tools
    pip-compile --output-file=requirements.lock requirements.txt

用法
----
    cd backend
    python scripts/lock_deps.py            # 生成 ../requirements.lock
    python scripts/lock_deps.py --check    # 校验锁文件与当前环境一致（CI 可用）

退出码：0 成功；1 依赖缺失或版本漂移；2 参数错误。
"""

from __future__ import annotations

import argparse
import sys
from importlib import metadata
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent
INTENT_FILE = PROJECT_ROOT / "requirements.txt"
LOCK_FILE = PROJECT_ROOT / "requirements.lock"

_HEADER = """\
# ---------------------------------------------------------------------------
# 自动生成，请勿手工编辑。
#   生成：python backend/scripts/lock_deps.py
#   校验：python backend/scripts/lock_deps.py --check
#   来源：requirements.txt（直接依赖）+ 已验证运行环境的元数据快照
# 说明：本文件锁定运行时依赖的完整传递闭包；升级依赖请改 requirements.txt
#       后重新生成，并在 CI 通过后提交。
# ---------------------------------------------------------------------------
"""


def parse_roots(path: Path) -> list[Requirement]:
    """解析意图文件中的直接依赖（忽略注释与空行）。"""
    roots: list[Requirement] = []
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        roots.append(Requirement(line))
    return roots


def _installed_version(name: str) -> str | None:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def resolve_closure(roots: list[Requirement]) -> dict[str, str]:
    """从直接依赖出发，递归解析出 ``{规范化包名: 版本}``。

    环境标记（``sys_platform`` 等）按当前机器求值；``extra`` 标记会按
    该依赖声明的 extras 逐个展开，保证 ``uvicorn[standard]`` 这类
    "可选依赖包" 被正确纳入。
    """
    resolved: dict[str, str] = {}
    queue: list[Requirement] = list(roots)
    missing: list[str] = []

    while queue:
        req = queue.pop()
        key = canonicalize_name(req.name)
        if key in resolved:
            continue
        version = _installed_version(key)
        if version is None:
            missing.append(req.name)
            continue
        resolved[key] = version

        try:
            requires = metadata.requires(key) or []
        except metadata.PackageNotFoundError:
            requires = []

        extras = sorted(req.extras) or [""]
        for extra in extras:
            for spec in requires:
                child = Requirement(spec)
                if child.marker is not None and not child.marker.evaluate({"extra": extra}):
                    continue
                if canonicalize_name(child.name) not in resolved:
                    queue.append(child)

    if missing:
        raise SystemExit(
            "当前环境缺少以下依赖，无法生成完整锁文件：\n  - " + "\n  - ".join(sorted(set(missing)))
        )
    return resolved


def render_lock(resolved: dict[str, str]) -> str:
    body = "\n".join(f"{name}=={version}" for name, version in sorted(resolved.items()))
    return _HEADER + body + "\n"


def write_lock(resolved: dict[str, str]) -> None:
    LOCK_FILE.write_text(render_lock(resolved), encoding="utf-8", newline="\n")
    print(f"已生成 {LOCK_FILE.relative_to(PROJECT_ROOT)}，共 {len(resolved)} 个包。")


def check_lock(resolved: dict[str, str]) -> int:
    """校验锁文件是否存在且与当前环境一致。"""
    if not LOCK_FILE.exists():
        print(f"[FAIL] 缺少 {LOCK_FILE.name}，请先执行 python backend/scripts/lock_deps.py")
        return 1

    locked: dict[str, str] = {}
    for raw in LOCK_FILE.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        name, _, version = line.partition("==")
        locked[canonicalize_name(name)] = version.strip()

    problems: list[str] = []
    for name, version in sorted(resolved.items()):
        if name not in locked:
            problems.append(f"锁文件缺失：{name}=={version}")
        elif locked[name] != version:
            problems.append(f"版本漂移：{name} 锁={locked[name]} 环境={version}")
    for name in sorted(set(locked) - set(resolved)):
        problems.append(f"锁文件多余：{name}=={locked[name]}（当前环境不需要）")

    if problems:
        print("[FAIL] 锁文件与当前环境不一致：")
        for item in problems:
            print("  - " + item)
        print("修复：python backend/scripts/lock_deps.py 后重新提交 requirements.lock")
        return 1

    print(f"[OK] 锁文件与当前环境一致（{len(locked)} 个包）。")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成/校验 requirements.lock")
    parser.add_argument("--check", action="store_true", help="只校验，不写文件")
    args = parser.parse_args(argv)

    if not INTENT_FILE.exists():
        print(f"[FAIL] 未找到 {INTENT_FILE}")
        return 2

    resolved = resolve_closure(parse_roots(INTENT_FILE))
    if args.check:
        return check_lock(resolved)
    write_lock(resolved)
    return 0


if __name__ == "__main__":
    sys.exit(main())
