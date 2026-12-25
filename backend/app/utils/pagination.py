# -*- coding: utf-8 -*-
"""游标（keyset）分页工具。

offset 分页在深翻页时需要扫描并丢弃前 N 行，且翻页过程中插入新数据会导致
重复或遗漏。游标分页用"上一页最后一条的排序键"定位，翻页成本与页深无关。

游标内容为 ``{"ts": ISO 时间, "id": 主键}`` 的 base64，不含敏感信息。
客户端伪造游标只会偏移排序位置，查询仍带可见性过滤，不存在越权风险。
"""
import base64
import binascii
import json
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import and_, or_


def encode_cursor(created_at: Optional[datetime], pk: int) -> str:
    """把一条记录的排序键编码为游标字符串。

    Args:
        created_at: 记录的创建时间（可为空，为空时该行排在末尾）。
        pk: 主键，用于同一时间戳内的稳定排序。

    Returns:
        URL 安全的 base64 游标（去掉尾部 ``=``）。
    """
    payload = {"ts": created_at.isoformat() if created_at else None, "id": int(pk)}
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_cursor(token: str) -> Optional[dict[str, Any]]:
    """解析游标；格式非法时返回 ``None``（调用方回退到第一页）。

    Args:
        token: 客户端回传的游标字符串。

    Returns:
        ``{"ts": datetime | None, "id": int}`` 或 ``None``。
    """
    if not token:
        return None
    try:
        padded = token + "=" * (-len(token) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
    except (ValueError, binascii.Error, UnicodeDecodeError):
        return None
    if not isinstance(payload, dict):
        return None

    pk = payload.get("id")
    if isinstance(pk, bool) or not isinstance(pk, int):
        return None

    ts: Optional[datetime] = None
    ts_raw = payload.get("ts")
    if ts_raw is not None:
        if not isinstance(ts_raw, str):
            return None
        try:
            ts = datetime.fromisoformat(ts_raw)
        except ValueError:
            return None
    return {"ts": ts, "id": pk}


def keyset_condition(model: Any, cursor: dict[str, Any]) -> Any:
    """构造"排在该游标之后（更旧）"的过滤条件。

    与 ``ORDER BY created_at DESC, id DESC`` 配套使用：
    ``(created_at, id) < (cursor.ts, cursor.id)`` 的行才是下一页。

    Args:
        model: ORM 模型类（需含 ``created_at`` 与 ``id`` 列）。
        cursor: ``decode_cursor`` 的返回值。

    Returns:
        SQLAlchemy 过滤表达式。
    """
    ts_col = model.created_at
    id_col = model.id
    if cursor["ts"] is None:
        # created_at 为空的行在 DESC 排序中位于末尾，退化为按主键继续
        return and_(ts_col.is_(None), id_col < cursor["id"])
    return or_(
        ts_col < cursor["ts"],
        and_(ts_col == cursor["ts"], id_col < cursor["id"]),
    )
