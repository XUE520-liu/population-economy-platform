# -*- coding: utf-8 -*-
"""Jiang Tong team (NUIST) gridded population / climate data source.

The team publishes province-relevant research data as gridded archives
(GeoTIFF / ZIP of GeoTIFF / NetCDF) on its institutional portal. There is no
single stable public API, so archive URLs are configured per dataset with a
``path_tmpl`` against DATA_UPDATE_GRID_BASE and overridable in
source_mapping.json.

Pipeline for one year
---------------------
1. conditional GET (ETag / Last-Modified persisted in grid_registry) -- a 304
   means nothing to do; 404 for a future/unpublished year is tolerated
2. ZIP archives are extracted; the year of every raster is read from its file
   name via ``year_regex``
3. each raster is aggregated to provinces with a GeoJSON boundary file
   (rasterio feature rasterisation -- sum for stocks like population, mean for
   flows/indices)
4. province values are stored in grid_series AND emitted as RawRecords so they
   join the same normalisation/fusion path as tabular sources

Without the boundary file the source still downloads, hash-checks and
registers archives (requirements 4 & 7); aggregation is re-run automatically
on a later batch once ``config/china_provinces.geojson`` is provided.
"""
from __future__ import annotations

import json
import os
import re
import zipfile
from datetime import datetime, timezone
from typing import Optional

import numpy as np
import pandas as pd
import requests

from .. import config
from ..canonical import PROVINCE_NAME_BY_CODE, parse_year
from ..journal import utc_now_iso
from ..models import DatasetSpec, FetchResult, RawRecord
from .. import storage
from .base import DataSource

_RASTER_EXTS = (".tif", ".tiff")


class JiangGridSource(DataSource):
    name = "jiang_grid"
    label = "南京信息工程大学·姜彤团队格点数据"

    # ------------------------------------------------------------------ #
    def list_datasets(self) -> list[DatasetSpec]:
        return [
            DatasetSpec(
                source=self.name,
                dataset_key=d["dataset_key"],
                indicator=d["indicator"],
                update_frequency_days=d.get("update_frequency_days", 365),
                priority=d.get("priority", 5),
                params=d,
            )
            for d in config.grid_datasets()
        ]

    # ------------------------------------------------------------------ #
    def fetch(self, spec: DatasetSpec, state: Optional[dict],
              force: bool = False) -> FetchResult:
        p = spec.params
        result = FetchResult(source=self.name, dataset_key=spec.dataset_key,
                             ok=False)
        if not config.GRID_BASE_URL:
            result.message = ("GRID base URL not configured "
                              "(set DATA_UPDATE_GRID_BASE or grid_datasets override)")
            return result

        years = self._target_years(p)
        dataset_dir = os.path.join(config.GRID_DIR, spec.dataset_key)
        os.makedirs(dataset_dir, exist_ok=True)

        downloaded = 0
        unchanged = 0
        missing_years = 0
        for year in years:
            rel_path = p["path_tmpl"].format(year=year)
            url = config.GRID_BASE_URL.rstrip("/") + "/" + rel_path.lstrip("/")
            dest = os.path.join(dataset_dir, os.path.basename(rel_path))
            prev = storage.grid_file_state(spec.dataset_key, rel_path)
            try:
                meta = self.http.download(
                    url, dest,
                    etag="" if force else (prev or {}).get("etag", ""),
                    last_modified="" if force else (prev or {}).get("last_modified", ""),
                )
            except requests.HTTPError as exc:
                if "404" in str(exc):
                    missing_years += 1
                    continue
                result.message = f"{year}: {exc}"
                return result
            except Exception as exc:
                result.message = f"{year}: {exc}"
                return result

            if meta["not_modified"]:
                unchanged += 1
            else:
                downloaded += 1
                storage.register_grid_file(
                    batch_id="", source=self.name, spec=p, file_path=rel_path,
                    size=meta["bytes"], content_hash=meta["content_hash"],
                    year=year, downloaded_at=utc_now_iso(),
                    etag=meta["etag"], last_modified=meta["last_modified"],
                )
                result.bytes_received += meta["bytes"]
                result.content_hash = meta["content_hash"]

            raster_files = self._materialise(dest, rel_path, dataset_dir, year)
            if raster_files:
                try:
                    records, series = self._aggregate(
                        spec, raster_files, p, force or not meta["not_modified"])
                    result.records.extend(records)
                except BoundaryMissing as exc:
                    result.message = str(exc)
                except Exception as exc:
                    result.message = f"aggregation failed for {rel_path}: {exc}"
                    return result

        result.ok = True
        result.not_modified = downloaded == 0 and unchanged > 0
        result.message = (f"years requested={len(years)} downloaded={downloaded} "
                          f"unchanged={unchanged} unpublished={missing_years} "
                          f"cells={len(result.records)}")
        return result

    # ------------------------------------------------------------------ #
    @staticmethod
    def _target_years(p: dict) -> list[int]:
        if p.get("years"):
            return [int(y) for y in p["years"]]
        current = datetime.now(timezone.utc).year - 1   # publication lag
        back = int(p.get("years_back", 3))
        return list(range(current, current - back, -1))

    def _materialise(self, dest: str, rel_path: str, dataset_dir: str,
                     year: int) -> list[tuple[str, int]]:
        """Return [(raster_path, year)] after extracting archives."""
        if not os.path.exists(dest):
            return []
        low = dest.lower()
        if low.endswith(_RASTER_EXTS):
            return [(dest, year)]
        if low.endswith(".zip"):
            out_dir = os.path.join(dataset_dir,
                                   os.path.splitext(os.path.basename(dest))[0])
            os.makedirs(out_dir, exist_ok=True)
            with zipfile.ZipFile(dest) as zf:
                zf.extractall(out_dir)
            found: list[tuple[str, int]] = []
            for root, _, files in os.walk(out_dir):
                for fn in files:
                    if fn.lower().endswith(_RASTER_EXTS):
                        y = parse_year(fn) or year
                        found.append((os.path.join(root, fn), y))
            return found
        if low.endswith(".nc"):
            raise RuntimeError(
                "NetCDF aggregation needs the rasterio HDF5/NetCDF driver; "
                "publish a GeoTIFF version or convert the archive first")
        return []

    # ------------------------------------------------------------------ #
    def _load_boundaries(self) -> dict[str, dict]:
        if not os.path.exists(config.PROVINCE_BOUNDARY_FILE):
            raise BoundaryMissing(
                "province boundary file missing: place a GeoJSON "
                "FeatureCollection (feature properties: code) at "
                f"{config.PROVINCE_BOUNDARY_FILE}; archives were still "
                "downloaded and registered"
            )
        with open(config.PROVINCE_BOUNDARY_FILE, "r", encoding="utf-8") as f:
            gj = json.load(f)
        zones = {}
        for feat in gj.get("features", []):
            code = str(feat.get("properties", {}).get("code", ""))
            if code in PROVINCE_NAME_BY_CODE:
                zones[code] = feat["geometry"]
        if not zones:
            raise BoundaryMissing("no province features with valid code found")
        return zones

    def _aggregate(self, spec: DatasetSpec, raster_files: list[tuple[str, int]],
                   p: dict, changed: bool) -> tuple[list[RawRecord], pd.DataFrame]:
        import rasterio
        from rasterio import features as rio_features

        zones = self._load_boundaries()
        reduce_fn = np.sum if p.get("agg", "sum") == "sum" else np.mean
        scale = float(p.get("scale", 1.0))

        rows = []
        series_rows = []
        now = utc_now_iso()
        for raster_path, year in raster_files:
            with rasterio.open(raster_path) as src:
                band = src.read(1).astype("float64")
                nodata = src.nodata
                valid = np.ones(band.shape, dtype=bool)
                if nodata is not None:
                    valid &= band != nodata
                valid &= np.isfinite(band)
                for code, geometry in zones.items():
                    zone = rio_features.rasterize(
                        [(geometry, 1)], out_shape=band.shape,
                        transform=src.transform, fill=0, dtype="uint8",
                        all_touched=True,
                    ).astype(bool)
                    mask = zone & valid
                    if not mask.any():
                        continue
                    value = float(reduce_fn(band[mask])) * scale
                    pname = PROVINCE_NAME_BY_CODE[code]
                    rows.append(RawRecord(
                        source=self.name,
                        dataset_key=spec.dataset_key,
                        indicator_raw=spec.indicator,
                        province_raw=pname,
                        year_raw=year,
                        value_raw=value,
                        unit_raw=p.get("unit", ""),
                        caliber=p.get("caliber", "格点聚合"),
                        source_url=raster_path,
                        fetched_at=now,
                    ))
                    series_rows.append({
                        "dataset_key": spec.dataset_key,
                        "province_code": code, "province_name": pname,
                        "variable": p["variable"], "year": year,
                        "value": value, "unit": p.get("unit", ""),
                        "batch_id": "", "updated_at": now,
                    })
        series = pd.DataFrame(series_rows)
        if not series.empty:
            storage.upsert_grid_series("", series)
        return rows, series


class BoundaryMissing(RuntimeError):
    pass
