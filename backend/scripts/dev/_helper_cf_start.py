# -*- coding: utf-8 -*-
"""Helper: 启动 cloudflared 隧道进程。
用法: python _helper_cf_start.py <cloudflared_exe> <port> <logfile>
Stdout 第一行就是 PID，方便 bat 读取。
"""
import sys
import os
import subprocess

if len(sys.argv) != 4:
    print("Usage: helper_cf_start.py <cloudflared_exe> <port> <logfile>", file=sys.stderr)
    sys.exit(2)

cf_exe, port, logfile = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(os.path.dirname(logfile), exist_ok=True)

# 用 utf-8 打开日志，避免中文乱码
log_fh = open(logfile, "w", encoding="utf-8", buffering=1)

proc = subprocess.Popen(
    [
        cf_exe,
        "tunnel",
        "--url", f"http://localhost:{port}",
        "--no-autoupdate",
    ],
    stdout=log_fh,
    stderr=subprocess.STDOUT,  # 两者统一写到 logfile，方便 URL 提取脚本只搜一个文件
)
print(proc.pid, flush=True)
sys.exit(0)
