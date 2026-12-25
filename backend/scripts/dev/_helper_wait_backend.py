# -*- coding: utf-8 -*-
"""Helper: 轮询等待后端就绪 (返回 200)。
成功 exit 0，超时 exit 1。每步打印一个 "." 到 stdout。
用法: python _helper_wait_backend.py <url> <max_seconds>
"""
import sys
import time
import urllib.request

if len(sys.argv) != 3:
    print("Usage: helper_wait_backend.py <url> <max_seconds>")
    sys.exit(2)
url = sys.argv[1]
max_sec = int(sys.argv[2])
deadline = time.time() + max_sec

while time.time() < deadline:
    try:
        with urllib.request.urlopen(url, timeout=2) as r:
            if r.status == 200:
                sys.exit(0)
    except Exception:
        pass
    sys.stdout.write(".")
    sys.stdout.flush()
    time.sleep(0.8)
sys.exit(1)
