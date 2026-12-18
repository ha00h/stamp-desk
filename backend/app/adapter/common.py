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


def normalize_column_list(columns, allowed, defaults):
    """Whitelist projection columns. Empty → defaults."""
    allowed_set = set(allowed)
    defaults = list(defaults)
    if not columns:
        return defaults
    if isinstance(columns, str):
        raw = [c.strip() for c in columns.split(",") if c.strip()]
    else:
        raw = [str(c).strip() for c in columns if str(c).strip()]
    out = []
    for c in raw:
        key = c.lower()
        if key in allowed_set and key not in out:
            out.append(key)
    return out or defaults


def take_str_filters(filters, keys):
    """Keep non-empty string filters for the given keys only."""
    if not filters:
        return {}
    out = {}
    for k in keys:
        if k not in filters:
            continue
        s = str(filters.get(k) or "").strip()
        if s:
            out[k] = s
    return out
