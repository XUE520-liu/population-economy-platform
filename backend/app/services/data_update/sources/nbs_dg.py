# -*- coding: utf-8 -*-
"""National Bureau of Statistics -- new national-data portal (国家数据·新版).

The legacy ``easyquery.htm`` contract used by :mod:`nbs` has been retired
behind an edge URL ACL (HTTP 403 for every client). Its replacement is the
"publicrelease" gateway under ``/dg/website/``, which serves an ES-backed data
service with uuid-style metadata instead of the old A-codes::

    new/queryIndexTreeAsync       indicator tree (code=6 -> fsnd 分省年度库)
    new/queryIndicatorsByCid      indicators (leaves) of one catalog
    getDaCatalogTreeByIndicatorCid area dimension roots of one catalog
    getDasByDaCatalogId           concrete areas under an area node
    stream/esData (POST)          province x indicator x year matrix

Verified request shape (annual database)::

    POST stream/esData
    {"cid": <catalog uuid>, "indicatorIds": [<indicator uuid>],
     "daCatalogId": "", "das": [{"text": "北京市", "value": "110000000000"}, ...],
     "showType": 2, "dts": ["2023YY"], "rootId": ""}

``showType=2`` returns one block per province; each value carries ``dt``
(e.g. ``2023YY``), ``du_name`` (e.g. ``‰``) and the indicator uuid. In this
orientation only a *single* time code is honoured -- ranges and multi-element
``dts`` lists collapse to their final code -- so a province x year matrix is
assembled with one call per year (``dts=["<year>YY"]``), bounded by the
catalog's latest published period from ``new/queryDtByCid``. All ids live in
config -- never inline in business code.
"""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timezone
from typing import Optional

from .. import config
from ..canonical import parse_year
from ..http_client import SourceBlockedError, content_hash_of_bytes
from ..journal import utc_now_iso
from ..models import DatasetSpec, FetchResult, RawRecord
from .base import DataSource

logger = logging.getLogger(__name__)

# Old dbcode -> new portal tab "tabsCode" used by queryIndexTreeAsync.
_DB_TAB_CODE = {"hgnd": "3", "fsyd": "4", "fsjd": "5", "fsnd": "6"}
# Time-dimension suffix per database.
_DT_SUFFIX = {"hgnd": "YY", "fsnd": "YY", "fsjd": "SS", "fsyd": "MM"}
# Verified virtual-tree root ids per dbcode. A tab can host several trees;
# the root inferred from the first top-level node may belong to another tree
# that advertises future empty periods (e.g. 2026 with no values). The fsnd
# root below is the parent tree of the population catalogs, verified live.
_DB_ROOT_ID = {"fsnd": "c4d82af16c3d4f0cb4f09d4af7d5888e"}
# Portal area codes are the GB/T 2260 code plus six trailing zeros.
_AREA_CODE_SUFFIX = "000000"
# Politeness pause between matrix calls; bursting dozens of rapid calls
# triggers the edge WAF's JavaScript challenge.
_REQUEST_PAUSE_S = 0.5
# The edge alternates short open/closed windows when a client is flagged.
# A challenge response therefore means "rebuild the session and wait".
_CHALLENGE_BACKOFFS = (30, 60, 120)


class NBSNewPortalSource(DataSource):
    name = "nbs_dg"
    label = "国家统计局·新版数据门户"

    def __init__(self, http=None):
        super().__init__(http)
        self._das_cache: dict[str, list[dict]] = {}
        self._root_cache: dict[str, str] = {}
        self._latest_year_cache: dict[str, int] = {}
        self._session_ready = False

    def _ensure_session(self) -> None:
        """Establish the portal JSESSIONID.

        The edge WAF answers JSON API calls with a JavaScript challenge
        unless the caller holds a ``JSESSIONID`` issued by the portal shell
        page; one plain GET of ``page.html`` per HTTP session is enough.
        """
        if self._session_ready:
            return
        for attempt in range(2):
            self.http.session.get(
                config.NBS_DG_PAGE_URL, timeout=config.HTTP_TIMEOUT,
                headers={"Accept": "text/html,application/xhtml+xml"})
            if self.http.session.cookies.get("JSESSIONID"):
                self._session_ready = True
                return
            time.sleep(3)
        raise RuntimeError(
            "portal session bootstrap failed: JSESSIONID not issued "
            "(edge WAF active for this client/IP; retry later)")

    def _reset_session(self) -> None:
        """Drop cookies/pools and bootstrap a brand-new JSESSIONID."""
        try:
            self.http.session.cookies.clear()
            self.http.session.close()
        finally:
            self._session_ready = False
            self._ensure_session()

    def _api_call(self, method: str, url: str, **kwargs) -> dict:
        """HTTP call that returns parsed JSON, riding out WAF windows."""
        total = len(_CHALLENGE_BACKOFFS) + 1
        for attempt in range(total):
            self._ensure_session()
            if method.upper() == "GET":
                resp = self.http.get(url, **kwargs)
            else:
                resp = self.http.request(method, url, **kwargs)
            try:
                return self._decode_json(resp, url)
            except RuntimeError as exc:
                if "WAF JS challenge" not in str(exc) or attempt == total - 1:
                    raise
            wait_s = _CHALLENGE_BACKOFFS[attempt]
            logger.warning(
                "nbs_dg: WAF challenge on %s; rebuilding session, retry in %ds",
                url, wait_s)
            self._reset_session()
            time.sleep(wait_s)
        raise RuntimeError(f"nbs_dg: giving up on {url}")  # unreachable

    # ------------------------------------------------------------------ #
    def list_datasets(self) -> list[DatasetSpec]:
        specs = []
        for d in config.nbs_dg_datasets():
            if not d.get("catalog_id") or not d.get("indicator_id"):
                # Template entry whose portal ids still need verification.
                continue
            specs.append(DatasetSpec(
                source=self.name,
                dataset_key=d["dataset_key"],
                indicator=d["indicator"],
                update_frequency_days=d.get("update_frequency_days", 365),
                priority=d.get("priority", 5),
                params=d,
            ))
        return specs

    # ------------------------------------------------------------------ #
    def tree(self, dbcode: str = "fsnd", node_id: str = "",
             recursive: bool = False, **_kw) -> list[dict]:
        """Browse the indicator tree of the new portal.

        ``node_id`` is a catalog uuid (pid); an empty string (or the legacy
        "zb" sentinel) means the tree root.
        """
        tab_code = _DB_TAB_CODE.get(dbcode)
        if tab_code is None:
            raise ValueError(f"unsupported dbcode for new portal: {dbcode}")
        pid = "" if node_id in ("", "zb", None) else node_id
        nodes = self._get_json(
            "new/queryIndexTreeAsync", params={"pid": pid, "code": tab_code})
        out = nodes.get("data") or []
        if recursive:
            for n in out:
                if not n.get("isLeaf"):
                    n["children"] = self.tree(
                        dbcode=dbcode, node_id=n.get("_id", ""), recursive=True)
        return out

    # ------------------------------------------------------------------ #
    @staticmethod
    def _decode_json(resp, what: str) -> dict:
        """Decode a gateway response; raise a clear error on WAF pages.

        Note the ``WZWS-RAY`` header rides on *every* response -- including
        valid JSON -- so only an HTML body (the JS challenge document) marks
        a blocked request.
        """
        text = resp.content.decode("utf-8", errors="replace")
        if text.lstrip().startswith("<"):
            raise RuntimeError(
                f"{what}: upstream returned a WAF JS challenge page "
                f"(WZWS); retry later or slow the request pace")
        return json.loads(text)

    def _get_json(self, path: str, params: Optional[dict] = None) -> dict:
        url = f"{config.NBS_DG_BASE_URL}/{path.lstrip('/')}"
        return self._api_call(
            "GET", url, params=params or {},
            headers={
                "Referer": config.NBS_DG_PAGE_URL,
                "X-Requested-With": "XMLHttpRequest",
                "Accept": "application/json, text/javascript, */*; q=0.01",
            },
        )

    def _all_areas(self, catalog_id: str) -> list[dict]:
        """Return [{text, value}, ...] for the catalog's "全部地区" node."""
        cached = self._das_cache.get(catalog_id)
        if cached is not None:
            return cached
        tree = self._get_json(
            "getDaCatalogTreeByIndicatorCid",
            params={"indicatorCid": catalog_id}).get("data") or []
        root = next((n for n in tree if n.get("_name") == "全部地区"),
                    tree[0] if tree else None)
        if root is None:
            raise RuntimeError(
                f"no area dimension found for catalog {catalog_id}")
        rows = self._get_json(
            "getDasByDaCatalogId",
            params={"daCid": root["_id"]}).get("data") or []
        # Some show_name values carry a trailing tab upstream (e.g. 黑龙江省).
        das = [{"text": (r.get("show_name") or "").strip(),
                "value": r.get("name_value", "")}
               for r in rows if r.get("name_value")]
        self._das_cache[catalog_id] = das
        return das

    def _db_root_id(self, dbcode: str) -> str:
        """Virtual root id of one database (needed by queryDtByCid)."""
        cached = self._root_cache.get(dbcode) or _DB_ROOT_ID.get(dbcode)
        if cached:
            self._root_cache[dbcode] = cached
            return cached
        tab_code = _DB_TAB_CODE[dbcode]
        nodes = self._get_json(
            "new/queryIndexTreeAsync",
            params={"pid": "", "code": tab_code}).get("data") or []
        root = next((n.get("treeinfo_pid") for n in nodes
                     if n.get("treeinfo_pid")), "")
        if not root:
            raise RuntimeError(f"cannot resolve portal root id for {dbcode}")
        self._root_cache[dbcode] = root
        return root

    def _latest_year(self, catalog_id: str, dbcode: str) -> int:
        """Latest period year advertised for a catalog (e.g. 2025)."""
        key = f"{dbcode}:{catalog_id}"
        cached = self._latest_year_cache.get(key)
        if cached:
            return cached
        payload = self._get_json(
            "new/queryDtByCid",
            params={"cid": catalog_id,
                    "rootId": self._db_root_id(dbcode)}).get("data") or {}
        year = parse_year(payload.get("dt_all"))
        if year is None:
            year = datetime.now().year
        self._latest_year_cache[key] = year
        return year

    @staticmethod
    def _year_codes(params: dict, years: list[int]) -> list[list[str]]:
        """One singleton dts list per year.

        The ES service transposed orientation (showType=2) honours only a
        single time code per call -- ranges/explicit lists collapse to the
        final code -- so a full province x year matrix needs one call/year.
        """
        suffix = _DT_SUFFIX.get(params.get("dbcode", "fsnd"), "YY")
        return [[f"{y}{suffix}"] for y in years]

    # ------------------------------------------------------------------ #
    def fetch(self, spec: DatasetSpec, state: Optional[dict],
              force: bool = False) -> FetchResult:
        p = spec.params
        result = FetchResult(
            source=self.name, dataset_key=spec.dataset_key, ok=False,
            source_url=config.NBS_DG_PAGE_URL,
        )
        try:
            das = self._all_areas(p["catalog_id"])
            dbcode = p.get("dbcode", "fsnd")
            end_year = int(p.get("end_year")
                           or self._latest_year(p["catalog_id"], dbcode))
            years = list(range(int(p.get("start_year", 2000)), end_year + 1))
        except SourceBlockedError as exc:
            result.message = str(exc)
            return result
        except Exception as exc:
            result.message = f"metadata discovery failed: {exc}"
            return result

        headers = {
            "Content-Type": "application/json;charset=UTF-8",
            "Referer": config.NBS_DG_PAGE_URL,
            "X-Requested-With": "XMLHttpRequest",
            "Accept": "application/json, text/javascript, */*; q=0.01",
        }
        all_blocks: list[dict] = []
        t0 = time.perf_counter()
        try:
            for dts in self._year_codes(p, years):
                body = {
                    "cid": p["catalog_id"],
                    "indicatorIds": [p["indicator_id"]],
                    "daCatalogId": "",
                    "das": das,
                    "showType": 2,
                    "dts": dts,
                    "rootId": "",
                }
                # _api_call rides out WAF challenge windows; one extra
                # retry covers transient transport/parse blips.
                try:
                    payload = self._api_call(
                        "POST", f"{config.NBS_DG_BASE_URL}/stream/esData",
                        data=json.dumps(body, ensure_ascii=False),
                        headers=headers)
                except Exception as exc:
                    logger.warning("nbs_dg: %s retry after blip: %s",
                                   dts[0], exc)
                    time.sleep(5)
                    payload = self._api_call(
                        "POST", f"{config.NBS_DG_BASE_URL}/stream/esData",
                        data=json.dumps(body, ensure_ascii=False),
                        headers=headers)
                if payload.get("success") is not True:
                    raise RuntimeError(
                        f"portal error for {dts[0]}: "
                        f"{str(payload.get('message'))[:200]}")
                all_blocks.extend(payload.get("data") or [])
                time.sleep(_REQUEST_PAUSE_S)
        except SourceBlockedError as exc:
            result.message = str(exc)
            return result
        except Exception as exc:
            result.message = f"request failed: {exc}"
            return result

        result.latency_ms = int((time.perf_counter() - t0) * 1000)
        # Stable serialization across runs makes the content gate meaningful.
        content = json.dumps(
            {"years": years, "blocks": all_blocks},
            ensure_ascii=False, sort_keys=True).encode("utf-8")
        result.bytes_received = len(content)
        digest = content_hash_of_bytes(content)
        result.content_hash = digest

        if not force and state and state.get("last_hash") == digest:
            result.ok = True
            result.not_modified = True
            result.message = "content unchanged"
            return result

        raw_dir = os.path.join(config.RAW_DIR, self.name)
        os.makedirs(raw_dir, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
        with open(os.path.join(raw_dir, f"{spec.dataset_key}_{stamp}.json"),
                  "wb") as f:
            f.write(content)

        if not all_blocks:
            result.message = "portal returned no data (check indicator_id/years)"
            return result

        records = self._parse_blocks(spec, all_blocks, digest)
        result.records = records
        result.ok = True
        result.message = f"parsed {len(records)} cells across {len(years)} years"
        return result

    # ------------------------------------------------------------------ #
    def _parse_blocks(self, spec: DatasetSpec, blocks: list[dict],
                      digest: str) -> list[RawRecord]:
        """Parse showType=2 province blocks into long-form RawRecords."""
        p = spec.params
        indicator_id = p["indicator_id"]
        now = utc_now_iso()
        records: list[RawRecord] = []
        for blk in blocks:
            area_code = str(blk.get("code", ""))
            reg_code = area_code[:6] if len(area_code) >= 6 else ""
            province_raw = (blk.get("name") or area_code).strip()
            for cell in blk.get("values", []):
                if cell.get("_id") != indicator_id:
                    continue
                year = parse_year(cell.get("dt"))
                if year is None:
                    continue
                raw_val = cell.get("value")
                if isinstance(raw_val, str):
                    raw_val = raw_val.replace(",", "").strip()
                    if raw_val in ("", "…", "..", "-"):
                        raw_val = None
                records.append(RawRecord(
                    source=self.name,
                    dataset_key=spec.dataset_key,
                    indicator_raw=p.get("caliber", cell.get("_name", "")),
                    province_raw=province_raw,
                    year_raw=year,
                    value_raw=raw_val,
                    unit_raw=cell.get("du_name") or p.get("unit"),
                    caliber=p.get("caliber", ""),
                    source_url=config.NBS_DG_PAGE_URL,
                    fetched_at=now,
                    content_hash=digest,
                    extra={
                        "reg_code": reg_code,
                        "indicator_id": indicator_id,
                        "ek": cell.get("ek", p.get("indicator_ek", "")),
                        "dt": cell.get("dt", ""),
                        "area_code": area_code,
                    },
                ))
        return records
