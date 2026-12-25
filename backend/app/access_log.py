# -*- coding: utf-8 -*-
"""Access-log database for visitor analytics.

This module uses a separate SQLite database (``data/access_log.db``) from the
auth module, with its own session factory.  It records *every* HTTP request
handled by FastAPI (URL, method, client IP, User-Agent, status code, latency
and optional uid) so the analytics page can query them.

The dedicated database keeps the auth schema clean and prevents session
conflicts inside the shared get_db dependency (which is for auth queries
only).  ``get_access_db`` / ``log_request`` are safe to call from the
middleware on every single request.

Additional features (2026-08):
* **IP geolocation** — ``IpGeoCache`` table caches results from ip-api.com so
  every visitor IP can be shown as ``国家 / 省 / 市 / ISP``.  Private/loopback
  IPs are short-circuited.
* **First-seen stranger alert** — ``SeenIp`` table records every IP that has
  ever visited; the very first hit from a brand-new public IP triggers an
  asynchronous admin email alert (via a background worker thread + queue).
* **WebSocket push** — a process-wide ``ConnectionManager`` broadcasts every
  new log event to all connected admin dashboards in real time, replacing
  the previous 15-second polling model.
"""
from __future__ import annotations

import asyncio
import csv
import ipaddress
import json
import logging
import os
import queue
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

from app.utils.timeutil import utcnow
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

from sqlalchemy import (
    Column, Integer, String, DateTime, Index, create_engine, func, text,
)
from sqlalchemy.orm import declarative_base, sessionmaker, Session

if TYPE_CHECKING:  # pragma: no cover - type alias
    from fastapi import Request

from app.config import DATA_DIR

logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------- #
# Engine / Session factory — one shared engine for the whole process.
# --------------------------------------------------------------------------- #
ACCESS_LOG_DB_PATH = os.path.join(DATA_DIR, "access_log.db")
_ACCESS_LOCK = threading.Lock()

_access_engine = create_engine(
    f"sqlite:///{ACCESS_LOG_DB_PATH}",
    connect_args={"check_same_thread": False, "timeout": 30},
    echo=False,
    future=True,
)
AccessSessionLocal = sessionmaker(
    bind=_access_engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
    future=True,
)
AccessBase = declarative_base()


# --------------------------------------------------------------------------- #
# ORM models
# --------------------------------------------------------------------------- #
class AccessLog(AccessBase):
    """Row = one single HTTP request."""

    __tablename__ = "access_log"

    id: int = Column(Integer, primary_key=True, autoincrement=True)
    timestamp: datetime = Column(DateTime, nullable=False, index=True)
    ip: str = Column(String(64), nullable=False, index=True)
    method: str = Column(String(10), nullable=False)
    path: str = Column(String(512), nullable=False, index=True)
    status_code: int = Column(Integer, nullable=False, index=True)
    latency_ms: int = Column(Integer, nullable=False)
    user_agent: str = Column(String(512), nullable=True)
    referer: str = Column(String(512), nullable=True)
    uid: int = Column(Integer, nullable=True, index=True)

    __table_args__ = (
        Index("ix_access_log_ts_path", "timestamp", "path"),
        Index("ix_access_log_ts_ip", "timestamp", "ip"),
    )


class IpGeoCache(AccessBase):
    """Cache of IP → geographic location (from ip-api.com)."""

    __tablename__ = "ip_geo_cache"

    ip: str = Column(String(64), primary_key=True)
    country: str = Column(String(64), nullable=True)
    region: str = Column(String(64), nullable=True)
    city: str = Column(String(64), nullable=True)
    isp: str = Column(String(128), nullable=True)
    updated_at: datetime = Column(DateTime, nullable=False, default=utcnow)


class SeenIp(AccessBase):
    """Every IP that has ever visited — used for first-seen stranger alerts."""

    __tablename__ = "seen_ip"

    ip: str = Column(String(64), primary_key=True)
    first_seen_at: datetime = Column(DateTime, nullable=False, default=utcnow)
    first_path: str = Column(String(512), nullable=True)
    first_ua: str = Column(String(512), nullable=True)
    alert_sent: int = Column(Integer, nullable=False, default=0)  # 0=no, 1=yes


def init_access_db() -> None:
    """Create all access-log tables on startup (idempotent)."""
    with _ACCESS_LOCK:
        try:
            AccessBase.metadata.create_all(bind=_access_engine)
            logger.info(
                "Access log DB ready (%s records, %s geo, %s seen)",
                _row_count(AccessLog), _row_count(IpGeoCache), _row_count(SeenIp),
            )
        except Exception:
            logger.exception("Failed to initialise access log DB")


def _row_count(model) -> int:
    try:
        with AccessSessionLocal() as s:
            return s.query(func.count(model.ip if model is not AccessLog else model.id)).scalar() or 0
    except Exception as exc:
        # 仅用于启动日志统计，失败时按 0 处理
        logger.debug("access log row count failed for %s: %s", model.__name__, exc)
        return 0


# --------------------------------------------------------------------------- #
# Helpers used by the middleware + router endpoints
# --------------------------------------------------------------------------- #
def _client_ip(request: "Request") -> str:
    """客户端 IP（沿用旧函数名；解析规则统一到 ``app.utils.net``）。

    只采信可信代理（``TRUSTED_PROXIES``）追加的 X-Forwarded-For，防止
    客户端伪造该头污染访问日志统计。
    """
    from app.utils.net import get_client_ip

    return get_client_ip(request)


def _is_private_ip(ip: str) -> bool:
    """True for loopback / private LAN / link-local / multicast / unspecified.

    Intentionally does NOT treat ``is_reserved`` as private, because that
    flag covers TEST-NET documentation ranges (192.0.2.0/24, 198.51.100.0/24,
    203.0.113.0/24, etc.) which are *not* internal LANs and should go through
    the normal ip-api.com lookup path (which will simply return "unknown"
    if the range is unrouted).  Only real LAN / loopback ranges are short-
    circuited here.
    """
    if not ip or ip in ("unknown", "localhost", "::1"):
        return True
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return True
    return (
        addr.is_private or addr.is_loopback or addr.is_link_local
        or addr.is_multicast or addr.is_unspecified
    )


# --------------------------------------------------------------------------- #
# IP geolocation (ip-api.com, free tier — HTTP only, 45 req/min).
# --------------------------------------------------------------------------- #
_IP_API_URL = "http://ip-api.com/json/{ip}?lang=zh-CN&fields=status,country,regionName,city,isp,query"
_IP_API_TIMEOUT = 6
_IP_API_BATCH_SIZE = 100
_IP_API_BATCH_URL = "http://ip-api.com/batch?lang=zh-CN&fields=status,query,country,regionName,city,isp"


def _geo_for_private(ip: str) -> Dict[str, Optional[str]]:
    return {"country": "内网", "region": "内网", "city": ip, "isp": "-"}


def lookup_ip_geo(ip: str) -> Dict[str, Optional[str]]:
    """Lookup one IP's location.  Returns a dict with country/region/city/isp.

    * Private IPs return ``{"country":"内网", ...}`` immediately.
    * Public IPs are looked up in the local cache first; on miss we query
      ip-api.com (synchronous, but this is only ever called from a worker
      thread or with a single IP at request time so blocking is OK).
    * On any error, returns ``{"country":"未知", ...}`` so the UI still works.
    """
    if _is_private_ip(ip):
        return _geo_for_private(ip)

    # Cache lookup
    try:
        with AccessSessionLocal() as db:
            row = db.query(IpGeoCache).filter(IpGeoCache.ip == ip).first()
            if row:
                return {
                    "country": row.country or "-",
                    "region": row.region or "-",
                    "city": row.city or "-",
                    "isp": row.isp or "-",
                }
    except Exception:
        logger.exception("ip_geo cache lookup failed")

    # Cache miss → query ip-api.com
    geo = _query_ip_api_single(ip)
    _save_ip_geo(ip, geo)
    return geo


def _query_ip_api_single(ip: str) -> Dict[str, Optional[str]]:
    """Synchronously query ip-api.com for one IP.  Network-safe."""
    try:
        url = _IP_API_URL.format(ip=urllib.parse.quote(ip))
        req = urllib.request.Request(url, headers={"User-Agent": "pop-econ-platform/1.0"})
        with urllib.request.urlopen(req, timeout=_IP_API_TIMEOUT) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if data.get("status") != "success":
            return {"country": "未知", "region": "-", "city": "-", "isp": "-"}
        return {
            "country": data.get("country") or "-",
            "region": data.get("regionName") or "-",
            "city": data.get("city") or "-",
            "isp": data.get("isp") or "-",
        }
    except Exception as e:
        logger.warning("ip-api.com lookup failed for %s: %s", ip, e)
        return {"country": "未知", "region": "-", "city": "-", "isp": "-"}


def _save_ip_geo(ip: str, geo: Dict[str, Optional[str]]) -> None:
    try:
        with _ACCESS_LOCK:
            with AccessSessionLocal() as db:
                row = db.query(IpGeoCache).filter(IpGeoCache.ip == ip).first()
                if row is None:
                    row = IpGeoCache(ip=ip)
                    db.add(row)
                row.country = geo.get("country")
                row.region = geo.get("region")
                row.city = geo.get("city")
                row.isp = geo.get("isp")
                row.updated_at = utcnow()
                db.commit()
    except Exception:
        logger.exception("ip_geo cache save failed")


def bulk_lookup_ip_geo(ips: List[str]) -> Dict[str, Dict[str, Optional[str]]]:
    """Lookup many IPs at once.  Returns ``{ip: {country,region,city,isp}}``.

    Strategy: one cache lookup for all IPs → split hits/misses → query
    ip-api.com *batch* endpoint (one HTTP call for up to 100 IPs).
    """
    result: Dict[str, Dict[str, Optional[str]]] = {}
    if not ips:
        return result

    unique_ips = list(dict.fromkeys(ips))  # preserve order, dedupe

    # Partition: private / cached / to-query
    to_query: List[str] = []
    for ip in unique_ips:
        if _is_private_ip(ip):
            result[ip] = _geo_for_private(ip)
            continue
        try:
            with AccessSessionLocal() as db:
                row = db.query(IpGeoCache).filter(IpGeoCache.ip == ip).first()
            if row:
                result[ip] = {
                    "country": row.country or "-",
                    "region": row.region or "-",
                    "city": row.city or "-",
                    "isp": row.isp or "-",
                }
            else:
                to_query.append(ip)
        except Exception as exc:
            # 单条缓存查询失败：该 IP 降级为“未知”，继续处理其余 IP
            logger.debug("ip geo cache lookup failed for %s: %s", ip, exc)
            result[ip] = {"country": "未知", "region": "-", "city": "-", "isp": "-"}

    # Batch query ip-api.com (chunks of 100)
    for i in range(0, len(to_query), _IP_API_BATCH_SIZE):
        chunk = to_query[i:i + _IP_API_BATCH_SIZE]
        for ip, geo in _query_ip_api_batch(chunk).items():
            result[ip] = geo
            _save_ip_geo(ip, geo)

    # Anything not yet in result (batch failed entirely) → unknown
    for ip in unique_ips:
        result.setdefault(ip, {"country": "未知", "region": "-", "city": "-", "isp": "-"})
    return result


def _query_ip_api_batch(ips: List[str]) -> Dict[str, Dict[str, Optional[str]]]:
    """Query ip-api.com batch endpoint.  Returns ``{ip: geo}``."""
    if not ips:
        return {}
    try:
        payload = json.dumps(ips).encode("utf-8")
        req = urllib.request.Request(
            _IP_API_BATCH_URL,
            data=payload,
            headers={"User-Agent": "pop-econ-platform/1.0", "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        out: Dict[str, Dict[str, Optional[str]]] = {}
        for item in data:
            q = item.get("query")
            if not q:
                continue
            if item.get("status") != "success":
                out[q] = {"country": "未知", "region": "-", "city": "-", "isp": "-"}
            else:
                out[q] = {
                    "country": item.get("country") or "-",
                    "region": item.get("regionName") or "-",
                    "city": item.get("city") or "-",
                    "isp": item.get("isp") or "-",
                }
        return out
    except Exception as e:
        logger.warning("ip-api.com batch lookup failed (%s IPs): %s", len(ips), e)
        return {}


def attach_geo_to_logs(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Augment each log row (from ``get_recent``) with ``geo`` field."""
    if not rows:
        return rows
    geo_map = bulk_lookup_ip_geo([r["ip"] for r in rows])
    for r in rows:
        r["geo"] = geo_map.get(r["ip"], {"country": "未知", "region": "-", "city": "-", "isp": "-"})
        r["geo_text"] = _format_geo(r["geo"])
    return rows


def attach_geo_to_top_ips(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Augment top-IPs rows with ``geo`` / ``geo_text``."""
    if not rows:
        return rows
    geo_map = bulk_lookup_ip_geo([r["ip"] for r in rows])
    for r in rows:
        r["geo"] = geo_map.get(r["ip"], {"country": "未知", "region": "-", "city": "-", "isp": "-"})
        r["geo_text"] = _format_geo(r["geo"])
    return rows


def _format_geo(geo: Dict[str, Optional[str]]) -> str:
    """Render a geo dict as a compact string e.g. ``中国 / 上海 / 上海 / 电信``."""
    parts = [geo.get("country") or "-", geo.get("region") or "-", geo.get("city") or "-"]
    s = " / ".join(p for p in parts if p and p != "-")
    isp = geo.get("isp")
    if isp and isp != "-":
        s += f" ({isp})"
    return s or "未知"


# --------------------------------------------------------------------------- #
# First-seen stranger detection + email alert queue.
# --------------------------------------------------------------------------- #
_email_queue: "queue.Queue[Optional[Dict[str, Any]]]" = queue.Queue()
_email_worker_started = False
_EMAIL_WORKER_LOCK = threading.Lock()


def _is_global_public_ip(ip: str) -> bool:
    """True only for IPs that are routable on the public internet.

    This uses ``ipaddress.is_global`` which is the strictest Python flag
    for "actually appears on the open internet".  It excludes LAN,
    loopback, link-local, TEST-NET documentation ranges (192.0.2.0/24
    etc.), carrier-grade NAT, multicast, and any other reserved space.
    Only true global unicast addresses are allowed to trigger stranger
    email alerts.
    """
    if not ip or ip in ("unknown", "localhost"):
        return False
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return bool(getattr(addr, "is_global", False))


def is_first_seen_ip(ip: str) -> bool:
    """Return True if this IP has never been recorded before.

    Inserts a new ``SeenIp`` row atomically.  Returns False if it already
    existed.  Only *globally routable* public IPs can produce a "first-seen"
    True result; private LAN / loopback / TEST-NET / documentation ranges
    always return False (no useless alert spam for non-routable addresses).
    """
    if not _is_global_public_ip(ip):
        return False
    try:
        with _ACCESS_LOCK:
            with AccessSessionLocal() as db:
                existing = db.query(SeenIp).filter(SeenIp.ip == ip).first()
                if existing is not None:
                    return False
                db.add(SeenIp(
                    ip=ip,
                    first_seen_at=utcnow(),
                ))
                db.commit()
                return True
    except Exception:
        logger.exception("SeenIp check failed")
        return False


def record_seen_ip_full(ip: str, path: str, ua: str) -> None:
    """Update first_path/first_ua for a freshly-seen IP (best-effort)."""
    try:
        with _ACCESS_LOCK:
            with AccessSessionLocal() as db:
                row = db.query(SeenIp).filter(SeenIp.ip == ip).first()
                if row and not row.first_path:
                    row.first_path = path[:512]
                    row.first_ua = (ua or "")[:512]
                    db.commit()
    except Exception:
        logger.exception("SeenIp update failed")


def mark_alert_sent(ip: str) -> None:
    try:
        with _ACCESS_LOCK:
            with AccessSessionLocal() as db:
                row = db.query(SeenIp).filter(SeenIp.ip == ip).first()
                if row:
                    row.alert_sent = 1
                    db.commit()
    except Exception:
        logger.exception("SeenIp mark_alert_sent failed")


def enqueue_stranger_alert(event: Dict[str, Any]) -> None:
    """Non-blocking: put a stranger-alert event on the email queue.

    The background worker thread picks it up and sends the actual SMTP email.
    """
    global _email_worker_started
    with _EMAIL_WORKER_LOCK:
        if not _email_worker_started:
            _start_email_worker()
            _email_worker_started = True
    _email_queue.put(event)


def _start_email_worker() -> None:
    """Start a daemon thread that drains ``_email_queue`` and sends emails."""
    def _run():
        from app.utils.security import send_stranger_alert_email
        while True:
            event = _email_queue.get()
            if event is None:
                continue
            try:
                send_stranger_alert_email(event)
                mark_alert_sent(event.get("ip", ""))
            except Exception:
                logger.exception("stranger alert email failed for %s", event.get("ip"))
            finally:
                _email_queue.task_done()

    t = threading.Thread(target=_run, name="stranger-alert-worker", daemon=True)
    t.start()
    logger.info("Stranger-alert email worker started.")


# --------------------------------------------------------------------------- #
# WebSocket connection manager — broadcasts new access events to dashboards.
# --------------------------------------------------------------------------- #
class ConnectionManager:
    """Manages active WebSocket connections and broadcasts events.

    The middleware calls :py:meth:`broadcast` (synchronous, thread-safe) for
    every new log row.  Each connection owns a thread-safe ``queue.Queue``;
    the WebSocket handler consumes it via ``asyncio.to_thread(q.get)`` so the
    async event loop is never blocked.
    """

    def __init__(self) -> None:
        self._connections: Dict[int, "queue.Queue"] = {}
        self._next_id = 0
        self._lock = threading.Lock()

    def register(self) -> Tuple[int, "queue.Queue"]:
        q: "queue.Queue" = queue.Queue(maxsize=200)
        with self._lock:
            cid = self._next_id
            self._next_id += 1
            self._connections[cid] = q
        logger.info("WS client registered (cid=%s, total=%s)", cid, len(self._connections))
        return cid, q

    def unregister(self, cid: int) -> None:
        with self._lock:
            self._connections.pop(cid, None)
        logger.info("WS client unregistered (cid=%s, total=%s)", cid, len(self._connections))

    def broadcast(self, event: Dict[str, Any]) -> None:
        """Push an event into every connection's queue.

        Called from the HTTP middleware thread (sync context).  Uses
        ``put_nowait`` and drops the oldest entry if the queue is full.
        """
        with self._lock:
            conns = list(self._connections.values())
        for q in conns:
            try:
                q.put_nowait(event)
            except queue.Full:
                try:
                    q.get_nowait()
                    q.put_nowait(event)
                except Exception as exc:
                    # 队列持续满：丢弃本次广播，不能影响请求处理
                    logger.debug("ws queue full, drop event: %s", exc)


ws_manager = ConnectionManager()


# --------------------------------------------------------------------------- #
# Main entry point used by the middleware.
# --------------------------------------------------------------------------- #
def log_request(
    *,
    ip: str,
    method: str,
    path: str,
    status_code: int,
    latency_ms: int,
    user_agent: Optional[str] = None,
    referer: Optional[str] = None,
    uid: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    """Insert one log row + trigger geo lookup + stranger alert + WS push.

    Returns the inserted row as a dict (with ``geo`` field attached) so the
    middleware can broadcast it via WebSocket.  Errors are swallowed —
    analytics must never break the user request.
    """
    try:
        with _ACCESS_LOCK:
            with AccessSessionLocal() as db:
                row = AccessLog(
                    timestamp=utcnow(),
                    ip=ip,
                    method=method.upper(),
                    path=path,
                    status_code=int(status_code),
                    latency_ms=int(latency_ms),
                    user_agent=user_agent[:512] if user_agent else None,
                    referer=referer[:512] if referer else None,
                    uid=uid,
                )
                db.add(row)
                db.commit()
                db.refresh(row)
                row_id = row.id
                row_ts = row.timestamp
    except Exception:
        logger.exception("access_log insert failed")
        return None

    # Build event payload
    event: Dict[str, Any] = {
        "id": row_id,
        "ts": row_ts.isoformat() + "Z",
        "ip": ip,
        "method": method.upper(),
        "path": path,
        "status": int(status_code),
        "latency_ms": int(latency_ms),
        "ua": user_agent,
        "ref": referer,
        "uid": uid,
    }

    # Geo lookup (cache hit is fast; miss goes to ip-api.com — accept latency)
    try:
        geo = lookup_ip_geo(ip)
        event["geo"] = geo
        event["geo_text"] = _format_geo(geo)
    except Exception as exc:
        # 地理信息仅用于看板展示，失败降级为“未知”
        logger.debug("geo lookup failed for %s: %s", ip, exc)
        event["geo"] = {"country": "未知", "region": "-", "city": "-", "isp": "-"}
        event["geo_text"] = "未知"

    # Stranger alert (first time we see this public IP)
    try:
        if is_first_seen_ip(ip):
            record_seen_ip_full(ip, path, user_agent or "")
            enqueue_stranger_alert({
                "ip": ip,
                "geo": event["geo"],
                "geo_text": event["geo_text"],
                "path": path,
                "ua": user_agent or "",
                "ts": event["ts"],
            })
            event["is_first_seen"] = True
        else:
            event["is_first_seen"] = False
    except Exception as exc:
        # 陌生访客告警失败不影响访问日志本身落库
        logger.debug("stranger alert failed for %s: %s", ip, exc)
        event["is_first_seen"] = False

    # WebSocket broadcast
    try:
        ws_manager.broadcast({"type": "new_access", "data": event})
    except Exception:
        logger.exception("WS broadcast failed")

    return event


# --------------------------------------------------------------------------- #
# Retention policy — archive then prune old access_log rows (ADR-001 后续动作)
# --------------------------------------------------------------------------- #
DEFAULT_PRUNE_BATCH_SIZE = 5000
_ARCHIVE_COLUMNS = (
    "id", "timestamp", "ip", "method", "path", "status_code",
    "latency_ms", "user_agent", "referer", "uid",
)
_RETENTION_WORKER_LOCK = threading.Lock()
_RETENTION_WORKER_STARTED = False


def _archive_path(archive_dir: str, cutoff: datetime) -> str:
    """归档文件名：带上保留截止日与执行时刻，避免重名覆盖。"""
    stamp = utcnow().strftime("%Y%m%d%H%M%S")
    return os.path.join(
        archive_dir, "access_log_before_%s_%s.csv" % (cutoff.strftime("%Y%m%d"), stamp)
    )


def _archive_old_rows(session_factory, cutoff: datetime, path: str) -> int:
    """把 ``timestamp < cutoff`` 的行流式写为 CSV，返回写入行数。"""
    written = 0
    with session_factory() as db, open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(_ARCHIVE_COLUMNS)
        query = (
            db.query(AccessLog)
            .filter(AccessLog.timestamp < cutoff)
            .order_by(AccessLog.id)
            .yield_per(1000)
        )
        for row in query:
            writer.writerow([
                row.id,
                row.timestamp.isoformat() if row.timestamp else "",
                row.ip,
                row.method,
                row.path,
                row.status_code,
                row.latency_ms,
                row.user_agent or "",
                row.referer or "",
                row.uid if row.uid is not None else "",
            ])
            written += 1
    return written


def prune_access_logs(
    retention_days: int,
    *,
    now: Optional[datetime] = None,
    archive_dir: Optional[str] = None,
    batch_size: int = DEFAULT_PRUNE_BATCH_SIZE,
    dry_run: bool = False,
    engine=None,
) -> Dict[str, Any]:
    """清理超过保留期的访问日志；默认「先归档、再分批删除」。

    安全约束：
        * ``retention_days <= 0`` 直接跳过（默认不删除任何数据）；
        * 传入 ``archive_dir`` 时先导出 CSV，**归档行数少于待删行数则中止**，
          宁可保留数据也不丢；
        * 分批删除并在每批提交，避免长事务长期占用 SQLite 写锁。

    Args:
        retention_days: 保留天数；<=0 表示不清理。
        now: 基准时间（测试可注入），默认当前 UTC。
        archive_dir: 归档目录；None 表示不归档（直接删除）。
        batch_size: 每批删除行数。
        dry_run: 仅统计不落盘、不删除。
        engine: 覆盖数据库引擎（测试用），默认模块级 access_log 库。

    Returns:
        执行摘要字典：cutoff / matched / archived / archive_file / deleted /
        batches / skipped / dry_run。
    """
    summary: Dict[str, Any] = {
        "retention_days": int(retention_days),
        "cutoff": None,
        "matched": 0,
        "archived": 0,
        "archive_file": None,
        "deleted": 0,
        "batches": 0,
        "skipped": False,
        "dry_run": bool(dry_run),
    }
    if retention_days <= 0:
        summary["skipped"] = True
        return summary

    cutoff = (now or utcnow()) - timedelta(days=retention_days)
    summary["cutoff"] = cutoff.isoformat() + "Z"

    session_factory = (
        AccessSessionLocal
        if engine is None
        else sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)
    )

    with session_factory() as db:
        matched = (
            db.query(func.count(AccessLog.id))
            .filter(AccessLog.timestamp < cutoff)
            .scalar()
            or 0
        )
    summary["matched"] = int(matched)
    if not matched:
        return summary
    if dry_run:
        if archive_dir:
            summary["archive_file"] = _archive_path(archive_dir, cutoff)
        return summary

    if archive_dir:
        os.makedirs(archive_dir, exist_ok=True)
        path = _archive_path(archive_dir, cutoff)
        archived = _archive_old_rows(session_factory, cutoff, path)
        summary["archive_file"] = path
        summary["archived"] = archived
        if archived < matched:
            raise RuntimeError(
                "归档行数不足（%d/%d），已中止清理" % (archived, matched)
            )

    batch_size = max(1, int(batch_size))
    with _ACCESS_LOCK:
        while True:
            with session_factory() as db:
                ids = [
                    row[0]
                    for row in db.query(AccessLog.id)
                    .filter(AccessLog.timestamp < cutoff)
                    .order_by(AccessLog.id)
                    .limit(batch_size)
                    .all()
                ]
                if not ids:
                    break
                deleted = (
                    db.query(AccessLog)
                    .filter(AccessLog.id.in_(ids))
                    .delete(synchronize_session=False)
                )
                db.commit()
            summary["deleted"] += int(deleted)
            summary["batches"] += 1

    logger.info(
        "access_log 保留策略完成：匹配 %d 行，归档 %d 行，删除 %d 行（%d 批）",
        summary["matched"], summary["archived"], summary["deleted"], summary["batches"],
    )
    return summary


def vacuum_access_db(engine=None) -> None:
    """回收清理后的 SQLite 空洞（VACUUM 不能在事务中执行）。"""
    target = engine or _access_engine
    with target.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text("VACUUM"))


def start_retention_scheduler(interval_hours: float = 24.0) -> bool:
    """按配置启动每日保留策略任务；未配置保留天数时不启动（幂等）。

    Returns:
        是否已启动（配置 ``ACCESS_LOG_RETENTION_DAYS<=0`` 时返回 False）。
    """
    global _RETENTION_WORKER_STARTED
    try:
        from app.settings import get_settings

        retention_days = int(get_settings().access_log_retention_days)
    except Exception as exc:
        # 配置读取失败不应影响服务启动，按“不清理”处理
        logger.debug("读取访问日志保留配置失败: %s", exc)
        return False
    if retention_days <= 0:
        return False

    with _RETENTION_WORKER_LOCK:
        if _RETENTION_WORKER_STARTED:
            return True
        _RETENTION_WORKER_STARTED = True

    archive_dir = os.path.join(DATA_DIR, "access_log_archive")
    interval_seconds = max(1.0, float(interval_hours) * 3600.0)

    def _run() -> None:
        while True:
            try:
                prune_access_logs(retention_days, archive_dir=archive_dir)
            except Exception:
                logger.exception("access_log 保留策略执行失败")
            time.sleep(interval_seconds)

    threading.Thread(target=_run, name="access-log-retention", daemon=True).start()
    logger.info(
        "access_log 保留策略已启动：保留 %s 天，每 %s 小时执行一次，归档目录 %s",
        retention_days, interval_hours, archive_dir,
    )
    return True


# --------------------------------------------------------------------------- #
# Analytics query helpers — exposed via the router.
# --------------------------------------------------------------------------- #
def _to_date_sqlite(field: str) -> str:
    """SQLite date() wrapper for truncating timestamps to day."""
    return f"date({field})"


def get_summary(db: Session) -> Dict[str, Any]:
    """Dashboard aggregates — today & total."""
    now = utcnow()
    today_start = datetime(now.year, now.month, now.day)
    day_7 = today_start - timedelta(days=6)

    total_pv = db.query(func.count(AccessLog.id)).scalar() or 0
    total_uv = (
        db.query(func.count(func.distinct(AccessLog.ip))).scalar() or 0
    )

    today_pv = (
        db.query(func.count(AccessLog.id))
        .filter(AccessLog.timestamp >= today_start)
        .scalar() or 0
    )
    today_uv = (
        db.query(func.count(func.distinct(AccessLog.ip)))
        .filter(AccessLog.timestamp >= today_start)
        .scalar() or 0
    )

    # Online (last 5 min) – unique IPs
    online = (
        db.query(func.count(func.distinct(AccessLog.ip)))
        .filter(AccessLog.timestamp >= (now - timedelta(minutes=5)))
        .scalar() or 0
    )

    # 7-day PV timeline
    stmt = text(
        f"SELECT {_to_date_sqlite('timestamp')} d, COUNT(*) c "
        f"FROM access_log WHERE timestamp >= :ts "
        f"GROUP BY d ORDER BY d"
    )
    rows = db.execute(stmt, {"ts": day_7}).fetchall()
    by_day = {str(r[0]): r[1] for r in rows}
    pv_7d: List[Dict[str, Any]] = []
    for i in range(7):
        d = (day_7 + timedelta(days=i)).strftime("%Y-%m-%d")
        pv_7d.append({"date": d, "pv": by_day.get(d, 0)})

    # 24h PV timeline (today)
    stmt_h = text(
        "SELECT cast(strftime('%H', timestamp) as integer) h, COUNT(*) c "
        "FROM access_log WHERE timestamp >= :ts "
        "GROUP BY h ORDER BY h"
    )
    rows_h = db.execute(stmt_h, {"ts": today_start}).fetchall()
    by_h = {int(r[0]): r[1] for r in rows_h}
    pv_24h: List[Dict[str, Any]] = [
        {"hour": h, "pv": by_h.get(h, 0)} for h in range(24)
    ]

    return {
        "total_pv": int(total_pv),
        "total_uv": int(total_uv),
        "today_pv": int(today_pv),
        "today_uv": int(today_uv),
        "online_now": int(online),
        "pv_last_7d": pv_7d,
        "pv_today_24h": pv_24h,
        "updated_at": now.isoformat() + "Z",
    }


def get_top_pages(db: Session, limit: int = 10) -> List[Dict[str, Any]]:
    """Most visited pages (by PV).  Static file suffixes are grouped."""
    rows = (
        db.query(AccessLog.path, func.count(AccessLog.id).label("c"))
        .group_by(AccessLog.path)
        .order_by(text("c DESC"))
        .limit(limit)
        .all()
    )
    return [{"path": r[0], "pv": int(r[1])} for r in rows]


def get_top_ips(db: Session, limit: int = 10) -> List[Dict[str, Any]]:
    """Top visitor IPs (unique IP hits), with geolocation attached."""
    rows = (
        db.query(AccessLog.ip, func.count(AccessLog.id).label("c"))
        .group_by(AccessLog.ip)
        .order_by(text("c DESC"))
        .limit(limit)
        .all()
    )
    out = [{"ip": r[0], "pv": int(r[1])} for r in rows]
    return attach_geo_to_top_ips(out)


def get_recent(db: Session, limit: int = 100) -> List[Dict[str, Any]]:
    """Recent N log rows, newest first, with geolocation attached."""
    rows = (
        db.query(AccessLog)
        .order_by(AccessLog.timestamp.desc())
        .limit(limit)
        .all()
    )
    out = [
        {
            "id": r.id,
            "ts": r.timestamp.isoformat() + "Z",
            "ip": r.ip,
            "method": r.method,
            "path": r.path,
            "status": r.status_code,
            "latency_ms": r.latency_ms,
            "ua": r.user_agent,
            "ref": r.referer,
            "uid": r.uid,
        }
        for r in rows
    ]
    return attach_geo_to_logs(out)


# --------------------------------------------------------------------------- #
# Dependency wrapper (keeps session leak-safe).
# --------------------------------------------------------------------------- #
def get_access_db():
    db = AccessSessionLocal()
    try:
        yield db
    finally:
        db.close()


# --------------------------------------------------------------------------- #
# 异步写入（P1-13）：请求线程只做入队，落库与 IP 富化交给后台单线程。
# 这样请求延迟不再包含 SQLite 写锁等待与外部 HTTP 调用；
# 队列有界，溢出时丢弃并计数，保证"分析不拖垮业务"。
# --------------------------------------------------------------------------- #
_ASYNC_QUEUE_MAX = 10000
_async_queue: "queue.Queue[Dict[str, Any]]" = queue.Queue(maxsize=_ASYNC_QUEUE_MAX)
_async_lock = threading.Lock()
_async_started = False
_async_dropped = 0


def _writer_loop() -> None:  # pragma: no cover - 后台线程
    while True:
        payload = _async_queue.get()
        if payload is None:
            _async_queue.task_done()
            break
        try:
            log_request(**payload)
        except Exception:
            logger.warning("async access log write failed", exc_info=True)
        finally:
            _async_queue.task_done()


def enqueue_request(**payload: Any) -> None:
    """把一条访问日志投入后台队列（非阻塞）。"""
    global _async_started, _async_dropped
    if not _async_started:
        with _async_lock:
            if not _async_started:
                threading.Thread(
                    target=_writer_loop, name="access-log-writer", daemon=True
                ).start()
                _async_started = True
    try:
        _async_queue.put_nowait(payload)
    except queue.Full:
        _async_dropped += 1
        if _async_dropped % 100 == 1:
            logger.warning("access log queue full, dropped=%d", _async_dropped)


def queue_stats() -> Dict[str, int]:
    """队列水位，供 /metrics 或运维脚本采集。"""
    return {
        "size": _async_queue.qsize(),
        "capacity": _ASYNC_QUEUE_MAX,
        "dropped": _async_dropped,
    }


def flush(timeout: float = 5.0) -> bool:
    """等待队列排空（测试与优雅停机用）。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if _async_queue.empty():
            return True
        time.sleep(0.05)
    return _async_queue.empty()
