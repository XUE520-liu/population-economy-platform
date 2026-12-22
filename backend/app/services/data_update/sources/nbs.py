# -*- coding: utf-8 -*-
"""National Bureau of Statistics (国家统计局) data source.

Implements the long-standing public "easyquery" contract of the NBS National
Data portal (regional annual database, dbcode=fsnd):

    getTree    browse the indicator dimension (wdcode=zb)
    QueryData  fetch the data matrix, rows = region, columns = year

The NBS WAF may block cloud/datacenter egress IPs with HTTP 403; that is a
network-location restriction rather than an API change, and the caller is told
to use a residential network or configure DATA_UPDATE_HTTP_PROXY. Indicator
(zb) codes can be rotated by the bureau; they live in config -- never inline
in business code -- and can be browsed with ``tree()`` / the CLI --list-tree.
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from typing import Any, Optional

from .. import config
from ..canonical import PROVINCE_NAME_BY_CODE, normalize_province, parse_year
from ..http_client import SourceBlockedError, content_hash_of_bytes
from ..journal import utc_now_iso
from ..models import DatasetSpec, FetchResult, RawRecord
from .base import DataSource


class NBSSource(DataSource):
    name = "nbs"
    label = "国家统计局·国家数据"

    # ------------------------------------------------------------------ #
    def list_datasets(self) -> list[DatasetSpec]:
        specs = []
        for d in config.nbs_datasets():
            if not d.get("zb_code"):
                # Template entry whose indicator code still needs to be
                # verified against the live tree; skip silently.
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
    def _get(self, params: dict) -> tuple[bytes, int]:
        etag = params.pop("_etag", "")
        params = {"k1": str(int(time.time() * 1000)), **params}
        resp = self.http.get(
            config.NBS_BASE_URL,
            params=params,
            headers={
                "Referer": "https://data.stats.gov.cn/easyquery.htm?cn=E0103",
                "X-Requested-With": "XMLHttpRequest",
                "Accept": "application/json, text/javascript, */*; q=0.01",
            },
            etag=etag,
        )
        return resp.content, getattr(resp, "elapsed_ms", 0)

    def tree(self, dbcode: str = "fsnd", wdcode: str = "zb",
             node_id: str = "zb", recursive: bool = False) -> list[dict]:
        """Browse the indicator (or any) dimension tree."""
        def _one(nid: str) -> list[dict]:
            content, _ = self._get({
                "m": "getTree", "dbcode": dbcode, "wdcode": wdcode,
                "id": nid,
            })
            payload = json.loads(content.decode("utf-8", errors="replace"))
            if payload.get("returncode") != 200:
                raise RuntimeError(f"NBS getTree failed: {payload.get('returndata')}")
            return payload.get("returndata") or []

        nodes = _one(node_id)
        if recursive:
            for n in nodes:
                if n.get("isParent"):
                    n["children"] = self.tree(dbcode, wdcode, n.get("id", node_id),
                                              recursive=True)
        return nodes

    # ------------------------------------------------------------------ #
    def fetch(self, spec: DatasetSpec, state: Optional[dict],
              force: bool = False) -> FetchResult:
        p = spec.params
        result = FetchResult(
            source=self.name, dataset_key=spec.dataset_key, ok=False,
            source_url=config.NBS_BASE_URL,
        )
        zb = p["zb_code"]
        time_window = p.get("time_window", "LAST6")

        dfwds = json.dumps([
            {"wdcode": "zb", "valuecode": zb},
            {"wdcode": "sj", "valuecode": time_window},
        ], ensure_ascii=False, separators=(",", ":"))
        params = {
            "m": "QueryData", "dbcode": p.get("dbcode", "fsnd"),
            "rowcode": "reg", "colcode": "sj",
            "wds": "[]", "dfwds": dfwds,
        }
        if not force:
            params["_etag"] = (state or {}).get("last_etag", "")

        try:
            content, latency = self._get(params)
        except SourceBlockedError as exc:
            result.message = str(exc)
            return result
        except Exception as exc:  # network / timeout / retry exhausted
            result.message = f"request failed: {exc}"
            return result

        result.latency_ms = latency
        result.bytes_received = len(content)
        digest = content_hash_of_bytes(content)
        result.content_hash = digest

        # Payload-level incremental gate: same bytes as last success.
        if not force and state and state.get("last_hash") == digest:
            result.ok = True
            result.not_modified = True
            result.message = "content unchanged"
            return result

        # Audit copy of the original JSON payload.
        raw_dir = os.path.join(config.RAW_DIR, self.name)
        os.makedirs(raw_dir, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
        with open(os.path.join(raw_dir, f"{spec.dataset_key}_{stamp}.json"),
                  "wb") as f:
            f.write(content)

        try:
            payload = json.loads(content.decode("utf-8", errors="replace"))
        except json.JSONDecodeError as exc:
            result.message = f"non-JSON response (likely WAF challenge page): {exc}"
            return result

        if payload.get("returncode") != 200:
            result.message = f"NBS returncode={payload.get('returncode')}: " \
                             f"{str(payload.get('returndata'))[:200]}"
            return result

        data = payload.get("returndata") or {}
        records = self._parse_datamatrix(spec, data, digest)
        result.records = records
        result.ok = True
        result.message = f"parsed {len(records)} cells"
        return result

    # ------------------------------------------------------------------ #
    def _parse_datamatrix(self, spec: DatasetSpec, data: dict,
                          digest: str) -> list[RawRecord]:
        """Parse QueryData returndata into long-form RawRecords."""
        # Dimension lookup tables: code -> display name / unit
        unit_by_zb: dict[str, str] = {}
        name_by_zb: dict[str, str] = {}
        name_by_reg: dict[str, str] = {}
        for dim in data.get("wdnodes", []):
            wd = dim.get("wdcode")
            for node in dim.get("nodes", []):
                code = node.get("code", "")
                cname = node.get("cname") or node.get("name") or ""
                if wd == "zb":
                    unit_by_zb[code] = node.get("unit", "")
                    name_by_zb[code] = cname
                elif wd == "reg":
                    name_by_reg[code] = cname

        records: list[RawRecord] = []
        now = utc_now_iso()
        for dn in data.get("datanodes", []):
            segs = self._split_node_code(dn.get("code", ""))
            if not segs:
                continue
            reg_code = segs.get("reg", "")
            year = parse_year(segs.get("sj"))
            zb_code = segs.get("zb", "")
            if year is None:
                continue

            cell = dn.get("data") or {}
            raw_val = cell.get("strdata")
            if raw_val is None:
                raw_val = cell.get("data")
            # NBS missing placeholders: "", "…", ".."
            if isinstance(raw_val, str) and raw_val.strip() in ("", "…", "..", "-"):
                raw_val = None
            if isinstance(raw_val, str):
                raw_val = raw_val.replace(",", "").strip() or None

            province_raw = name_by_reg.get(reg_code, "")
            records.append(RawRecord(
                source=self.name,
                dataset_key=spec.dataset_key,
                indicator_raw=name_by_zb.get(zb_code, zb_code),
                province_raw=province_raw or reg_code,
                year_raw=year,
                value_raw=raw_val,
                unit_raw=unit_by_zb.get(zb_code, spec.params.get("unit")),
                caliber=spec.params.get("caliber", name_by_zb.get(zb_code, "")),
                source_url=config.NBS_BASE_URL,
                fetched_at=now,
                content_hash=digest,
                extra={"reg_code": reg_code, "zb_code": zb_code},
            ))
        return records

    @staticmethod
    def _split_node_code(code: str) -> dict[str, str]:
        """'zb.A0301_reg.110000_sj.2023' -> {'zb':'A0301','reg':'110000','sj':'2023'}."""
        out: dict[str, str] = {}
        for seg in code.split("_"):
            if "." in seg:
                wd, val = seg.split(".", 1)
                out[wd] = val
        return out
