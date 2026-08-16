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
    updated_at: datetime = Column(DateTime, nullable=False, default=datetime.utcnow)


class SeenIp(AccessBase):
    """Every IP that has ever visited — used for first-seen stranger alerts."""

    __tablename__ = "seen_ip"

    ip: str = Column(String(64), primary_key=True)
    first_seen_at: datetime = Column(DateTime, nullable=False, default=datetime.utcnow)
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
    except Exception:
        return 0


# --------------------------------------------------------------------------- #
# Helpers used by the middleware + router endpoints
# --------------------------------------------------------------------------- #
def _client_ip(request: "Request") -> str:
    """Best effort real client IP, honoring reverse-proxy headers."""
    # Cloudflare / nginx header
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",", 1)[0].strip()
    # Serveo / other forwarders
    xri = request.headers.get("x-real-ip")
    if xri:
        return xri.strip()
    # Fallback to direct transport peer
    host = getattr(request.client, "host", None) or "unknown"
    return host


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
                row.updated_at = datetime.utcnow()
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
        except Exception:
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
                    first_seen_at=datetime.utcnow(),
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
                except Exception:
                    pass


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
                    timestamp=datetime.utcnow(),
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
    except Exception:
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
    except Exception:
        event["is_first_seen"] = False

    # WebSocket broadcast
    try:
        ws_manager.broadcast({"type": "new_access", "data": event})
    except Exception:
        logger.exception("WS broadcast failed")

    return event


# --------------------------------------------------------------------------- #
# Analytics query helpers — exposed via the router.
# --------------------------------------------------------------------------- #
def _to_date_sqlite(field: str) -> str:
    """SQLite date() wrapper for truncating timestamps to day."""
    return f"date({field})"


def get_summary(db: Session) -> Dict[str, Any]:
    """Dashboard aggregates — today & total."""
    now = datetime.utcnow()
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
