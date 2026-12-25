# -*- coding: utf-8 -*-
"""Excel-inbox data source.

Used for the 经管之家「中国省级综合数据库 6.0」 workbook (distributed as an
attachment behind a login wall -- there is no open HTTP API, so the file is
dropped into ``data/data_update/inbox/``) and for any manually released
province Excel. The parser is intentionally structure-agnostic:

* province rows x year columns, or year rows x province columns (auto-detected)
* indicator recognised from a sidecar ``<file>.meta.json`` or file-name hints
* unit picked up from a "单位：xxx" cell when present, else canonical default
* files already processed with an unchanged hash are skipped (incremental)

Sidecar schema (optional)::

    {
      "caliber": "年末常住人口",
      "sheets": [{"sheet": "人口", "indicator": "pop_total", "unit": "万人"}]
    }
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from typing import Optional

import pandas as pd

from .. import config
from ..canonical import (
    INDICATORS,
    normalize_indicator,
    normalize_province,
    parse_year,
)
from ..journal import utc_now_iso
from ..models import DatasetSpec, FetchResult, RawRecord
from .. import storage
from .base import DataSource

_EXCEL_EXTS = (".xlsx", ".xls", ".xlsm")
_UNIT_RE = re.compile(r"单\s*位\s*[:：]\s*([^\s,，()（）]+)")


class ExcelInboxSource(DataSource):
    name = "pinggu"
    label = "经管之家·中国省级综合数据库 / 手工导入"

    def __init__(self, http=None):
        super().__init__(http)
        self._scan: dict[str, list[dict]] | None = None

    # ------------------------------------------------------------------ #
    def _discover(self) -> dict[str, list[dict]]:
        """Scan inbox; return indicator -> [{path, hash, meta}]."""
        if self._scan is not None:
            return self._scan
        grouped: dict[str, list[dict]] = {}
        if not os.path.isdir(config.INBOX_DIR):
            self._scan = grouped
            return grouped
        for name in sorted(os.listdir(config.INBOX_DIR)):
            path = os.path.join(config.INBOX_DIR, name)
            if not os.path.isfile(path) or not name.lower().endswith(_EXCEL_EXTS):
                continue
            try:
                with open(path, "rb") as f:
                    digest = hashlib.sha256(f.read()).hexdigest()
            except OSError:
                # 文件被占用/无读权限：跳过本次扫描，下轮再试
                continue
            meta = self._load_sidecar(path)
            targets = self._targets_from_meta(meta)
            if not targets:
                hint = self._indicator_from_filename(name)
                if hint:
                    targets = [(hint, None, meta.get("caliber", ""))]
            for indicator, sheet, caliber in targets:
                grouped.setdefault(indicator, []).append({
                    "path": path, "name": name, "hash": digest,
                    "sheet": sheet, "caliber": caliber,
                    "default_unit": INDICATORS.get(indicator, {}).get(
                        "canonical_unit", ""),
                })
        self._scan = grouped
        return grouped

    @staticmethod
    def _load_sidecar(path: str) -> dict:
        for candidate in (path + ".meta.json",
                          os.path.splitext(path)[0] + ".meta.json"):
            if os.path.exists(candidate):
                try:
                    with open(candidate, "r", encoding="utf-8") as f:
                        return json.load(f)
                except (OSError, json.JSONDecodeError):
                    return {}
        return {}

    @staticmethod
    def _targets_from_meta(meta: dict) -> list[tuple[str, Optional[str], str]]:
        out: list[tuple[str, Optional[str], str]] = []
        sheets = meta.get("sheets")
        if isinstance(sheets, list):
            for s in sheets:
                ind = normalize_indicator(str(s.get("indicator", "")))
                if ind:
                    out.append((ind, s.get("sheet"), s.get("caliber",
                                                           meta.get("caliber", ""))))
        else:
            ind = normalize_indicator(str(meta.get("indicator", "")))
            if ind:
                out.append((ind, meta.get("sheet"), meta.get("caliber", "")))
        return out

    @staticmethod
    def _indicator_from_filename(name: str) -> Optional[str]:
        low = name.lower()
        for indicator, hints in config.PINGGU_FILE_HINTS.items():
            if any(h.lower() in low for h in hints):
                return indicator
        return None

    # ------------------------------------------------------------------ #
    def list_datasets(self) -> list[DatasetSpec]:
        return [
            DatasetSpec(
                source=self.name,
                dataset_key=f"{self.name}_{indicator}",
                indicator=indicator,
                update_frequency_days=365,
                priority=7 if indicator in ("gdp", "pop_total") else 5,
                params={"files": files},
            )
            for indicator, files in self._discover().items()
        ]

    # ------------------------------------------------------------------ #
    def fetch(self, spec: DatasetSpec, state: Optional[dict],
              force: bool = False) -> FetchResult:
        result = FetchResult(source=self.name, dataset_key=spec.dataset_key,
                             ok=True, source_url="local-inbox")
        files = spec.params.get("files", [])
        total_bytes = 0
        for item in files:
            name, path, digest = item["name"], item["path"], item["hash"]
            try:
                size = os.path.getsize(path)
            except OSError:
                # 文件被占用/无读权限：跳过本次扫描，下轮再试
                continue
            total_bytes += size
            inbox_state = storage.get_inbox_state(name)
            if not force and inbox_state and inbox_state["content_hash"] == digest:
                result.not_modified = True
                continue
            try:
                rows = self._parse_file(item, spec.indicator)
            except Exception as exc:
                result.ok = False
                result.message = f"{name}: {exc}"
                return result
            result.records.extend(rows)
            result.processed_files.append(name)
            storage.mark_inbox(
                batch_id="", file_name=name, content_hash=digest,
                indicator=spec.indicator, rows=len(rows),
                processed_at=utc_now_iso(),
            )
        result.bytes_received = total_bytes
        result.content_hash = hashlib.sha256(
            "|".join(i["hash"] for i in files).encode("utf-8")
        ).hexdigest()
        if not result.records and result.not_modified:
            result.message = "all inbox files unchanged"
        else:
            result.message = f"parsed {len(result.records)} cells from inbox"
        return result

    # ------------------------------------------------------------------ #
    def _parse_file(self, item: dict, indicator: str) -> list[RawRecord]:
        path = item["path"]
        engine = "openpyxl" if path.lower().endswith((".xlsx", ".xlsm")) else "xlrd"
        sheet_name = item.get("sheet")
        sheets = [sheet_name] if sheet_name else pd.ExcelFile(path, engine=engine).sheet_names

        records: list[RawRecord] = []
        now = utc_now_iso()
        for sh in sheets:
            raw = pd.read_excel(path, sheet_name=sh, header=None, engine=engine,
                                dtype=object)
            if raw.empty:
                continue
            unit = self._find_unit(raw) or item.get("default_unit") or ""
            caliber = item.get("caliber") or ""
            records.extend(self._parse_sheet(raw, item, indicator, unit,
                                             caliber, now))
        return records

    @staticmethod
    def _find_unit(raw: pd.DataFrame) -> Optional[str]:
        head = raw.head(15).astype(str)
        for val in head.values.flatten():
            m = _UNIT_RE.search(str(val))
            if m:
                return m.group(1).strip()
        return None

    def _parse_sheet(self, raw: pd.DataFrame, item: dict, indicator: str,
                     unit: str, caliber: str, now: str) -> list[RawRecord]:
        nrows, ncols = raw.shape
        # Score each row as a potential header row (province + year cells).
        best = self._locate_orientation(raw)
        if best is None:
            return []
        header_r, prov_c, orientation = best
        header = raw.iloc[header_r]

        if orientation == "province_rows":
            year_cols = {c: parse_year(header[c])
                         for c in range(ncols)
                         if c != prov_c and parse_year(header[c]) is not None}
            records = []
            for r in range(header_r + 1, nrows):
                code, pname = normalize_province(raw.iat[r, prov_c])
                if code is None:
                    continue
                for c, year in year_cols.items():
                    records.append(self._mk_record(item, indicator, pname,
                                                   year, raw.iat[r, c],
                                                   unit, caliber, now))
            return records
        else:  # year rows x province columns
            prov_cols = {}
            for c in range(ncols):
                if c == prov_c:
                    continue
                code, pname = normalize_province(header[c])
                if code is not None:
                    prov_cols[c] = pname
            records = []
            for r in range(header_r + 1, nrows):
                year = parse_year(raw.iat[r, prov_c])
                if year is None:
                    continue
                for c, pname in prov_cols.items():
                    records.append(self._mk_record(item, indicator, pname,
                                                   year, raw.iat[r, c],
                                                   unit, caliber, now))
            return records

    def _locate_orientation(self, raw: pd.DataFrame):
        """Return (header_row, label_col, orientation) or None."""
        nrows, ncols = raw.shape
        best = None
        for r in range(min(15, nrows)):
            row = raw.iloc[r]
            province_hits = sum(normalize_province(v)[0] is not None
                                for v in row)
            year_hits = sum(parse_year(v) is not None for v in row)
            # orientation A: this row contains year headers; province column
            # is the column richest in province labels below the header.
            if year_hits >= 2:
                for c in range(ncols):
                    below = sum(normalize_province(raw.iat[rr, c])[0] is not None
                                for rr in range(r + 1, min(nrows, r + 40)))
                    if below >= 3:
                        score = year_hits * 2 + below
                        if best is None or score > best[0]:
                            best = (score, r, c, "province_rows")
            # orientation B: this row contains province headers.
            if province_hits >= 3:
                for c in range(ncols):
                    below = sum(parse_year(raw.iat[rr, c]) is not None
                                for rr in range(r + 1, min(nrows, r + 60)))
                    if below >= 2:
                        score = province_hits * 2 + below
                        if best is None or score > best[0]:
                            best = (score, r, c, "year_rows")
        return (best[1], best[2], best[3]) if best else None

    @staticmethod
    def _mk_record(item: dict, indicator: str, province_name: str, year: int,
                   value, unit: str, caliber: str, now: str) -> RawRecord:
        if isinstance(value, str):
            v = value.replace(",", "").strip()
            value = v if v not in ("", "…", "..", "-") else None
        return RawRecord(
            source="pinggu",
            dataset_key=f"pinggu_{indicator}",
            indicator_raw=indicator,
            province_raw=province_name,
            year_raw=year,
            value_raw=value,
            unit_raw=unit,
            caliber=caliber,
            source_url=f"inbox:{item['name']}",
            fetched_at=now,
            content_hash=item["hash"],
        )
