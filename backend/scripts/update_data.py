# -*- coding: utf-8 -*-
"""Command line entry for the automatic data download & update module.

Run from the backend/ directory::

    python scripts/update_data.py                     # full incremental batch
    python scripts/update_data.py --dry-run           # preview download plan
    python scripts/update_data.py --source nbs --force
    python scripts/update_data.py --source pinggu     # ingest inbox Excel files
    python scripts/update_data.py --list-tree nbs     # browse NBS indicator codes
    python scripts/update_data.py --selftest          # offline end-to-end checks
"""
import argparse
import os
import sys

# Make `app` importable when executed directly from backend/.
_BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="深度学习驱动的数据自动下载与更新模块")
    parser.add_argument("--source", action="append", default=[],
                        help="数据源, 可多次指定或逗号分隔: "
                             "nbs / nbs_dg / pinggu / jiang_grid")
    parser.add_argument("--force", action="store_true",
                        help="忽略增量与更新周期门禁, 强制重新下载")
    parser.add_argument("--dry-run", action="store_true",
                        help="只生成智能下载计划, 不实际下载")
    parser.add_argument("--list-tree", nargs="?", const="nbs", default=None,
                        help="浏览数据源指标树(默认 nbs; 新版门户用 nbs_dg), "
                             "用于核对指标代码/指标ID")
    parser.add_argument("--dbcode", default="fsnd")
    parser.add_argument("--node", default="zb")
    parser.add_argument("--recursive", action="store_true")
    parser.add_argument("--selftest", action="store_true",
                        help="运行离线端到端自检(无需网络)")
    args = parser.parse_args()

    if args.selftest:
        import unittest
        loader = unittest.TestLoader()
        here = os.path.dirname(os.path.abspath(__file__))
        suite = loader.discover(os.path.join(_BACKEND_ROOT, "tests"),
                                pattern="test_data_update.py")
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        return 0 if result.wasSuccessful() else 1

    if args.list_tree:
        import json
        from app.services.data_update.sources import get_source
        src = get_source(args.list_tree)
        try:
            nodes = src.tree(dbcode=args.dbcode, node_id=args.node,
                             recursive=args.recursive)
        except Exception as exc:
            print(f"指标树获取失败: {exc}")
            if args.list_tree == "nbs":
                print("提示: 旧版 easyquery 接口已被边缘 ACL 封禁(403); "
                      "新版门户请改用 --list-tree nbs_dg")
            else:
                print("提示: 网络异常时可配置 DATA_UPDATE_HTTP_PROXY 后重试")
            return 2
        print(json.dumps(nodes, ensure_ascii=False, indent=2))
        return 0

    from app.services.data_update import run_pipeline

    names = [s for raw in args.source for s in raw.split(",") if s.strip()] or None
    report = run_pipeline(names, force=args.force, dry_run=args.dry_run)

    print("=" * 64)
    print(f"批次号:   {report.batch_id}")
    print(f"状态:     {report.status}")
    print(f"数据集:   总 {report.datasets_total} / 成功 {report.datasets_ok}"
          f" / 失败 {report.datasets_failed}")
    print(f"数据行:   抓取 {report.rows_fetched} / 新增 {report.rows_new}"
          f" / 更新 {report.rows_updated} / 跳过 {report.rows_skipped}")
    print(f"质量评分: {report.quality_score}")
    if report.message:
        print(f"备注:     {report.message}")
    print("=" * 64)
    for step in report.steps:
        if step.get("step") == "fetch":
            print(f"[{step['status']:7s}] {step['source']}/{step['dataset']} "
                  f"rows={step['rows']} new={step['new']} "
                  f"updated={step['updated']} skipped={step['skipped']} "
                  f"304={step['not_modified']} {step['message']}")
        elif step.get("step") == "schedule" and args.dry_run:
            for item in step.get("plan", []):
                flag = "DOWNLOAD" if item["fetch"] else "SKIP"
                print(f"[{flag:8s}] score={item['score']:+.3f} "
                      f"{item['source']}/{item['dataset']} - {item['reason']}"
                      + (" [上游不可达, 沉底]" if item["blocked"] else ""))
    return 0 if report.status in ("success",) else (1 if report.status == "failed" else 0)


if __name__ == "__main__":
    raise SystemExit(main())
