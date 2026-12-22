"""HTTP transport with retry, conditional GET, content hashing and RTT probe.

Design notes
------------
* Retries use exponential backoff with a session-level browser-like UA; NBS
  blocks obvious programmatic clients with its WAF.
* Conditional GET (ETag / Last-Modified) gives source-side incremental
  updates: a 304 response means "skip parsing entirely".
* The network probe measures reachability + latency for the scheduler so it
  can deprioritise sources that are currently unreachable (e.g. the NBS WAF
  blocking cloud egress IPs with HTTP 403).
"""
from __future__ import annotations

import hashlib
import logging
import time

import requests

from . import config

logger = logging.getLogger(__name__)


class SourceBlockedError(RuntimeError):
    """Raised when an upstream WAF / auth wall blocks the request (HTTP 403)."""


class HttpClient:
    def __init__(self, timeout: int = config.HTTP_TIMEOUT,
                 retries: int = config.HTTP_RETRY,
                 backoff: float = config.HTTP_BACKOFF):
        self.timeout = timeout
        self.retries = retries
        self.backoff = backoff
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": config.USER_AGENT})
        if config.HTTP_PROXY:
            self.session.proxies.update({
                "http": config.HTTP_PROXY, "https": config.HTTP_PROXY,
            })

    # ------------------------------------------------------------------ #
    def request(self, method: str, url: str, *, params: dict | None = None,
                data=None, headers: dict | None = None,
                etag: str = "", last_modified: str = "",
                stream: bool = False) -> requests.Response:
        """Perform an HTTP request with retry/backoff and conditional headers."""
        h = dict(headers or {})
        if etag:
            h["If-None-Match"] = etag
        if last_modified:
            h["If-Modified-Since"] = last_modified

        last_exc: Exception | None = None
        for attempt in range(1, self.retries + 1):
            t0 = time.perf_counter()
            try:
                resp = self.session.request(
                    method, url, params=params, data=data, headers=h,
                    timeout=self.timeout, stream=stream,
                )
                latency = int((time.perf_counter() - t0) * 1000)
                if resp.status_code == 403:
                    # WAF blocks are not cured by retrying the same IP.
                    raise SourceBlockedError(
                        f"{url} returned 403 (WAF/ACL block); use a residential "
                        f"network or set DATA_UPDATE_HTTP_PROXY"
                    )
                if resp.status_code in (429, 500, 502, 503, 504):
                    raise requests.HTTPError(
                        f"transient HTTP {resp.status_code} for {url}")
                resp.elapsed_ms = latency  # type: ignore[attr-defined]
                return resp
            except SourceBlockedError:
                raise
            except requests.RequestException as exc:
                last_exc = exc
                if attempt < self.retries:
                    sleep_s = self.backoff ** attempt
                    logger.warning(
                        "HTTP %s %s failed (attempt %d/%d): %s; retry in %.1fs",
                        method, url, attempt, self.retries, exc, sleep_s)
                    time.sleep(sleep_s)
        raise RuntimeError(f"HTTP {method} {url} failed after {self.retries} attempts: {last_exc}")

    def get(self, url: str, **kwargs) -> requests.Response:
        return self.request("GET", url, **kwargs)

    def download(self, url: str, dest_path: str, *, etag: str = "",
                 last_modified: str = "") -> dict:
        """Stream-download *url* to *dest_path*; returns metadata.

        Metadata keys: ok, not_modified, etag, last_modified, content_hash,
        bytes, latency_ms. Existing file is kept untouched on 304.
        """
        t0 = time.perf_counter()
        with self.request("GET", url, stream=True, etag=etag,
                          last_modified=last_modified) as resp:
            meta = {
                "ok": True, "not_modified": resp.status_code == 304,
                "etag": resp.headers.get("ETag", ""),
                "last_modified": resp.headers.get("Last-Modified", ""),
                "content_hash": "", "bytes": 0,
                "latency_ms": int((time.perf_counter() - t0) * 1000),
            }
            if resp.status_code == 304:
                return meta
            if resp.status_code >= 400:
                raise requests.HTTPError(
                    f"download failed HTTP {resp.status_code}: {url}")
            import os
            tmp_path = dest_path + ".part"
            os.makedirs(os.path.dirname(dest_path) or ".", exist_ok=True)
            digest = hashlib.sha256()
            size = 0
            with open(tmp_path, "wb") as f:
                for chunk in resp.iter_content(chunk_size=1 << 16):
                    if chunk:
                        f.write(chunk)
                        digest.update(chunk)
                        size += len(chunk)
            os.replace(tmp_path, dest_path)
            meta["content_hash"] = digest.hexdigest()
            meta["bytes"] = size
            meta["latency_ms"] = int((time.perf_counter() - t0) * 1000)
            return meta

    # ------------------------------------------------------------------ #
    def probe(self, url: str = config.NETWORK_PROBE_URL) -> dict:
        """Measure reachability and latency; returns scheduler features."""
        t0 = time.perf_counter()
        try:
            resp = self.session.get(url, timeout=10, allow_redirects=True)
            rtt = int((time.perf_counter() - t0) * 1000)
            blocked = resp.status_code == 403
            return {
                "reachable": not blocked,
                "blocked": blocked,
                "status_code": resp.status_code,
                "rtt_ms": rtt,
                "error": 0 if not blocked else 1,
            }
        except requests.RequestException as exc:
            return {
                "reachable": False, "blocked": False, "status_code": 0,
                "rtt_ms": int((time.perf_counter() - t0) * 1000),
                "error": 1, "error_detail": str(exc)[:200],
            }


def content_hash_of_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
