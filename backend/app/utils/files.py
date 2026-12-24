# -*- coding: utf-8 -*-
"""文件系统安全工具。

集中处理"不受信任的文件名"到"受控目录内路径"的映射，避免路径穿越
（`../`、`..\\`、绝对路径、UNC、符号链接逃逸）导致任意文件读取。
"""
import re
from pathlib import Path

# 仅允许字母/数字/中文/点/下划线/连字符 —— 显式排除路径分隔符与控制字符
_SAFE_NAME = re.compile(r"^[A-Za-z0-9._\-\u4e00-\u9fa5]{1,128}$")


def safe_join(base_dir: str, filename: str) -> Path:
    """把不受信任的文件名安全地限制在 ``base_dir`` 之内。

    Raises:
        ValueError: 文件名非法、越界或指向目录本身。
    """
    if not filename or not _SAFE_NAME.match(filename) or filename in (".", ".."):
        raise ValueError("非法文件名")

    base = Path(base_dir).resolve()
    target = (base / filename).resolve()

    # 归一化后必须仍位于 base 之下（阻断 ../、..\\、符号链接逃逸）
    if target == base or base not in target.parents:
        raise ValueError("越界访问")
    return target
