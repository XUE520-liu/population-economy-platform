"""One-off helper to fetch a community post detail via the local API.

Fill in credentials via environment variables or a local .env file
(copied from .env.example) — NEVER hard-code real credentials in source.
"""
import os
import urllib.request
import json

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))
except ImportError:
    pass

BASE = os.environ.get("CHECK_DETAIL_BASE", "http://localhost:8000")
EMAIL    = os.environ.get("ADMIN_EMAIL", "")
PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
POST_ID  = int(os.environ.get("CHECK_DETAIL_POST_ID", "4"))

if not EMAIL or not PASSWORD:
    raise SystemExit("Set ADMIN_EMAIL / ADMIN_PASSWORD in .env before running check_detail.py")


def api(method, path, token=None, data=None):
    url = BASE + path
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    body = json.dumps(data).encode() if data else None
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    r = urllib.request.urlopen(req)
    return json.loads(r.read())


r = api("POST", "/api/v1/auth/login", data={"email": EMAIL, "password": PASSWORD})
token = r["data"]["token"]["access_token"]

r = api("GET", f"/api/v1/community/posts/{POST_ID}", token)
print("Post detail response:")
print(json.dumps(r, indent=2, ensure_ascii=False))
