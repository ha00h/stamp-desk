"""Shared HTTP client for shop adapter / admin APIs."""
import json
import os
import urllib.error
import urllib.request

BASE = os.environ.get("SHOP_ADAPTER_URL", "https://shop.hyeheaglab.com").rstrip("/")


class AdapterError(Exception):
    pass


def call(method, path, body=None):
    req = urllib.request.Request(
        BASE + path,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json", "User-Agent": "StampDesk-Adapter/1.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise AdapterError(f"adapter {method} {path} -> {e.code}")
    except Exception as e:
        raise AdapterError(f"adapter unreachable: {e}")


# Back-compat alias used by older call sites / tests
_call = call


def project_rows(rows, columns):
    cols = [c for c in (columns or []) if c]
    if not cols:
        return [dict(r) for r in (rows or [])]
    out = []
    for r in rows or []:
        item = {c: r.get(c) for c in cols}
        if "id" in r:
            item["id"] = r.get("id")
        out.append(item)
    return out


def match_text(row, needle, keys):
    n = (needle or "").strip().lower()
    if not n:
        return True
    for k in keys:
        v = row.get(k)
        if v is not None and n in str(v).lower():
            return True
    return False
