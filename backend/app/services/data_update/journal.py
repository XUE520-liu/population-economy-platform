# -*- coding: utf-8 -*-
"""Plain-text append-only update log (JSON Lines).

Mirrors the structured batch/journal rows stored in DuckDB but lives outside
the database so auditors can trace "who downloaded what, how much, quality?"
without DuckDB. One JSON object per line, UTF-8, no emojis (Windows GBK log
redirects stay safe).
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone

from . import config


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def append_log(event: dict) -> None:
    config.ensure_dirs()
    os.makedirs(os.path.dirname(config.JOURNAL_JSONL), exist_ok=True)
    event = {"logged_at": utc_now_iso(), **event}
    with open(config.JOURNAL_JSONL, "a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")
