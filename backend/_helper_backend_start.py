# -*- coding: utf-8 -*-
"""Helper: 启动后端 uvicorn 进程，将 PID 写入 stdout（第一个 token）。
用法: python _helper_backend_start.py <backend_dir> <log_dir> <port>
Stdout 第一行就是 PID，方便 bat 读取。
"""
import sys
import os
import subprocess

if len(sys.argv) != 4:
    print("Usage: helper_backend_start.py <backend_dir> <log_dir> <port>", file=sys.stderr)
    sys.exit(2)

backend_dir, log_dir, port = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(log_dir, exist_ok=True)

out_log = os.path.join(log_dir, "backend-out.log")
err_log = os.path.join(log_dir, "backend-err.log")

# 用 utf-8 写日志，Windows 下中文不会乱码
out_fh = open(out_log, "w", encoding="utf-8", buffering=1)
err_fh = open(err_log, "w", encoding="utf-8", buffering=1)

proc = subprocess.Popen(
    [
        sys.executable, "-m", "uvicorn", "app.main:app",
        "--host", "0.0.0.0",
        "--port", port,
        "--reload",
    ],
    cwd=backend_dir,
    stdout=out_fh,
    stderr=err_fh,
)
print(proc.pid, flush=True)
sys.exit(0)
