# -*- coding: utf-8 -*-
"""Helper: 从 cloudflared 日志中提取 trycloudflare.com URL。
如果任何一个日志文件中找到 URL 就打印到 stdout 并 exit 0；
否则 exit 1（bat 端继续等待下一轮）。
用法: python _helper_extract_cfurl.py <logfile1> [logfile2 ...]
"""
import sys
import re
import os

if len(sys.argv) < 2:
    print("Usage: helper_extract_cfurl.py <logfile1> [logfile2 ...]")
    sys.exit(2)

PAT = re.compile(r"https?://[a-zA-Z0-9-]+\.trycloudflare\.com")
all_text = []
for fp in sys.argv[1:]:
    if not os.path.exists(fp):
        continue
    try:
        with open(fp, "r", encoding="utf-8", errors="ignore") as f:
            all_text.append(f.read())
    except Exception:
        continue

blob = "\n".join(all_text)
m = PAT.search(blob)
if m:
    print(m.group(0), flush=True)
    sys.exit(0)
sys.exit(1)
