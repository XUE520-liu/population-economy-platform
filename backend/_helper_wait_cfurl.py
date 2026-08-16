# -*- coding: utf-8 -*-
"""Helper: 阻塞等待 cloudflared 日志出现公网 URL（最多 wait_max 秒）
用法: python _helper_wait_cfurl.py <logfile> [wait_max_seconds]
成功: stdout 打印 URL，exit 0
失败: exit 1
"""
import re
import sys
import time
import os

if len(sys.argv) < 2:
    print("Usage: helper_wait_cfurl.py <logfile> [wait_max_seconds]", file=sys.stderr)
    sys.exit(2)

logfile = sys.argv[1]
wait_max = int(sys.argv[2]) if len(sys.argv) >= 3 else 90
PAT = re.compile(r"https?://[a-zA-Z0-9-]+\.trycloudflare\.com")

start = time.time()
last_size = -1
while time.time() - start < wait_max:
    if os.path.exists(logfile):
        # 文件大小变化或第一次读
        try:
            sz = os.path.getsize(logfile)
            if sz != last_size:
                last_size = sz
                # 用 utf-8 打开，兼容 cloudflared.log
                try:
                    with open(logfile, "r", encoding="utf-8", errors="replace") as f:
                        blob = f.read()
                except (OSError, PermissionError):
                    time.sleep(1.2)
                    continue
                m = PAT.search(blob)
                if m:
                    print(m.group(0), flush=True)
                    sys.exit(0)
        except OSError:
            pass
    # 用 bat 风格的 . 进度，写到 stderr，免得 stdout 污染 URL
    sys.stderr.write(".")
    sys.stderr.flush()
    time.sleep(1.2)

# 超时退出，失败
sys.stderr.write("\n")
sys.exit(1)
