# -*- coding: utf-8 -*-
"""Helper: 读取文件内容（公网 URL）并复制到剪贴板（CP1252 的 clip.exe 兼容方式：
Python 写入 stdout 以 UTF-16-LE 编码，再 pipe 给 clip.exe，会正确识别中文）。
用法: type url.txt | clip   (bat 里的 pipe 更稳，这个 helper 作为备用)
也支持: python _helper_copy_to_clip.py <file>  会把文件内容打印到 stdout
"""
import sys

if len(sys.argv) < 2:
    data = sys.stdin.read()
else:
    with open(sys.argv[1], "r", encoding="utf-8", errors="ignore") as f:
        data = f.read().strip()
sys.stdout.write(data)
sys.stdout.flush()
