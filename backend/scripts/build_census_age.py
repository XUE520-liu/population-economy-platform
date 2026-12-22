# -*- coding: utf-8 -*-
"""Build the auditable census-year age-structure table for the Lab.

Why this exists
---------------
The Lab age-structure module otherwise relies on the NBS annual *sample
survey* (fsnd), whose age-composition table is empty in census years 2010
and 2020 (no sample survey is run in a census year). The census itself does
publish a province-level age composition, but only inside the census
yearbooks, not the new data portal ES API. This script extracts those
official census workbooks once and freezes them into a small CSV the
service can read offline.

Every value is real and traceable; nothing is estimated. The only derived
numbers are the 2020 dependency ratios, which the 7th-census workbook does
not print -- they are computed from the published census age bands using
the textbook definition (child / old population per 100 working-age), the
same definition the NBS uses. The script self-checks that formula against
the 6th-census *published* ratios before accepting it.

Sources (National Bureau of Statistics census yearbooks):

* 2010 / 6th census, table 3-3 "各地区人口年龄构成和抚养比(二)"
  0-14 / 15-64 / 65+ shares + published dependency ratios
  https://www.stats.gov.cn/sj/pcsj/rkpc/6rp/excel/A0303.xls
* 2020 / 7th census yearbook, table 3-2 "各地区人口年龄构成(一)"
  0-14 / 15-64 / 65+ population and shares (no printed dependency ratios)
  https://www.stats.gov.cn/sj/pcsj/rkpc/7rp/zk/html/A0302.xls

Run from the backend/ directory::

    python scripts/build_census_age.py
"""
import argparse
import csv
import os
import sys
import urllib.request

_BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)

from app.services.data_update.canonical import normalize_province  # noqa: E402

OUT_DIR = os.path.join(_BACKEND_ROOT, "data", "lab_census")
RAW_DIR = os.path.join(OUT_DIR, "raw")
OUT_CSV = os.path.join(OUT_DIR, "age_structure_census.csv")

SOURCES = {
    2010: {
        "file": "6rp_A0303.xls",
        "url": "https://www.stats.gov.cn/sj/pcsj/rkpc/6rp/excel/A0303.xls",
        "table": "3-3 各地区人口年龄构成和抚养比(二)",
        "dep_source": "official_published",
    },
    2020: {
        "file": "7rp_A0302.xls",
        "url": "https://www.stats.gov.cn/sj/pcsj/rkpc/7rp/zk/html/A0302.xls",
        "table": "3-2 各地区人口年龄构成(一)",
        "dep_source": "computed_from_census_bands",
    },
}
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
MAINLAND_EXPECTED = 31


def _ensure_raw():
    os.makedirs(RAW_DIR, exist_ok=True)
    for year, meta in SOURCES.items():
        path = os.path.join(RAW_DIR, meta["file"])
        if os.path.exists(path) and os.path.getsize(path) > 0:
            continue
        print("downloading", year, meta["url"])
        req = urllib.request.Request(meta["url"], headers=HEADERS)
        data = urllib.request.urlopen(req, timeout=90).read()
        with open(path, "wb") as f:
            f.write(data)
        print("  saved", len(data), "bytes ->", path)


def _num(v):
    if v is None or v == "":
        return None
    return float(v)


def _rows_from_sheet(sh):
    """Yield (raw_name, total, n014, n1564, n65, s014, s1564, s65,
              dep_total, dep_youth, dep_old) for region data rows."""
    for r in range(sh.nrows):
        name = str(sh.cell_value(r, 0)).strip()
        if not name or "地" in name and "区" in name and len(name) <= 4:
            continue
        code, _ = normalize_province(name)
        if code is None:
            continue
        vals = [sh.cell_value(r, c) for c in range(1, sh.ncols)]
        vals = [None if v == "" else v for v in vals]
        # Both sheets lead with four population counts, then shares.
        try:
            total, n014, n1564, n65 = (_num(vals[0]), _num(vals[1]),
                                       _num(vals[2]), _num(vals[3]))
        except (IndexError, ValueError):
            continue
        if not total:
            continue
        # 6rp: shares at idx 4..6 then deps 7..9 ; 7rp: idx 4 is 100,
        # shares at 5..7 and no dependency columns.
        if sh.ncols >= 11:
            s014, s1564, s65 = _num(vals[4]), _num(vals[5]), _num(vals[6])
            dep_total, dep_youth, dep_old = (_num(vals[7]), _num(vals[8]),
                                             _num(vals[9]))
        else:
            s014, s1564, s65 = _num(vals[5]), _num(vals[6]), _num(vals[7])
            dep_total = dep_youth = dep_old = None
        yield (name, total, n014, n1564, n65, s014, s1564, s65,
               dep_total, dep_youth, dep_old)


def _computed_deps(n014, n1564, n65):
    """Dependency ratios straight from census age-band counts (people)."""
    if not n1564:
        return None, None, None
    youth = round(n014 / n1564 * 100.0, 2)
    old = round(n65 / n1564 * 100.0, 2)
    return round(youth + old, 2), youth, old


def build():
    try:
        import xlrd
    except ImportError:
        print("xlrd is required to read the .xls census workbooks: "
              "pip install xlrd", file=sys.stderr)
        return 2
    _ensure_raw()
    records = []
    for year, meta in SOURCES.items():
        path = os.path.join(RAW_DIR, meta["file"])
        sh = xlrd.open_workbook(path).sheet_by_index(0)
        seen = {}
        for (name, total, n014, n1564, n65, s014, s1564, s65,
             dep_total, dep_youth, dep_old) in _rows_from_sheet(sh):
            code, cname = normalize_province(name)
            if code in seen:
                continue
            seen[code] = 1
            # integrity: shares match counts and roughly sum to 100
            calc65 = round(n65 / total * 100.0, 2)
            if abs(calc65 - s65) > 0.06:
                raise AssertionError(
                    f"{year} {cname}: 65+ share {s65} != counts {calc65}")
            if abs((s014 + s1564 + s65) - 100.0) > 0.15:
                raise AssertionError(
                    f"{year} {cname}: shares sum to "
                    f"{s014 + s1564 + s65:.2f}")
            if dep_total is None:
                dep_total, dep_youth, dep_old = _computed_deps(
                    n014, n1564, n65)
            else:
                # verify the textbook formula reproduces the official ratios
                ct, cy, co = _computed_deps(n014, n1564, n65)
                if max(abs(ct - dep_total), abs(cy - dep_youth),
                       abs(co - dep_old)) > 0.06:
                    raise AssertionError(
                        f"{year} {cname}: computed deps {ct}/{cy}/{co} "
                        f"!= published {dep_total}/{dep_youth}/{dep_old}")
            records.append({
                "year": year, "province_code": code,
                "province_name": cname,
                "census_total_pop": int(total),
                "pop_age_0_14": int(n014), "pop_age_15_64": int(n1564),
                "pop_age_65_plus": int(n65),
                "share_0_14": round(s014, 2),
                "share_15_64": round(s1564, 2),
                "share_65_plus": round(s65, 2),
                "dep_youth": dep_youth, "dep_old": dep_old,
                "dep_total": dep_total,
                "dependency_source": meta["dep_source"],
                "census_round": "sixth" if year == 2010 else "seventh",
                "source_table": meta["table"], "source_url": meta["url"],
            })
        n_mainland = len([r for r in records
                          if r["year"] == year and r["province_code"] !=
                          "000000"])
        if n_mainland != MAINLAND_EXPECTED:
            raise AssertionError(
                f"{year}: expected {MAINLAND_EXPECTED} provinces, "
                f"got {n_mainland}")
        print(f"{year}: {n_mainland} provinces + national row OK")

    fieldnames = list(records[0].keys())
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(OUT_CSV, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(records)
    print("wrote", len(records), "rows ->", OUT_CSV)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.parse_args()
    sys.exit(build())


if __name__ == "__main__":
    main()
