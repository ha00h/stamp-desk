"""Shop adapter client. Agent tools execute through the shop's adapter API,
never by touching the shop DB directly. Default target: 한판 즐겨봐.

List reads send filter query params so the shop can apply SQL server-side.
Until the shop honors those params, the client also applies the same filters
locally (same predicates as the requested SQL).
"""
import json, os, urllib.request, urllib.error, urllib.parse

BASE = os.environ.get("SHOP_ADAPTER_URL", "https://shop.hyeheaglab.com").rstrip("/")

class AdapterError(Exception): pass

# Query params the shop adapter should map to SQL WHERE clauses.
LIST_FILTER_KEYS = (
    "min_price", "max_price",
    "min_stock", "max_stock",
    "stock_lt", "stock_gt",
    "category",
)


def normalize_filters(filters=None) -> dict:
    """Keep only supported list filters. 0 is valid for stock/price bounds."""
    if not filters:
        return {}
    out = {}
    for k in LIST_FILTER_KEYS:
        if k not in filters:
            continue
        v = filters[k]
        if k == "category":
            s = str(v or "").strip()
            if s:
                out[k] = s
            continue
        if v in (None, ""):
            continue
        try:
            out[k] = int(v)
        except (TypeError, ValueError):
            continue
    return out


def product_list_sql(filters=None) -> str:
    """SQL the shop (or local fallback) should run for a filtered product list."""
    f = normalize_filters(filters)
    where = ["COALESCE(visible, 1) = 1"]
    if "min_price" in f:
        where.append(f"price >= {int(f['min_price'])}")
    if "max_price" in f:
        where.append(f"price <= {int(f['max_price'])}")
    if "min_stock" in f:
        where.append(f"stock >= {int(f['min_stock'])}")
    if "max_stock" in f:
        where.append(f"stock <= {int(f['max_stock'])}")
    if "stock_lt" in f:
        where.append(f"stock < {int(f['stock_lt'])}")
    if "stock_gt" in f:
        where.append(f"stock > {int(f['stock_gt'])}")
    if "category" in f:
        cat = str(f["category"]).replace("'", "''")
        where.append(f"category = '{cat}'")
    return (
        "SELECT id, name, price, stock, category FROM product WHERE "
        + " AND ".join(where)
        + " ORDER BY name"
    )


def product_list_path(filters=None) -> str:
    f = normalize_filters(filters)
    if not f:
        return "/adapter/products"
    qs = urllib.parse.urlencode({k: f[k] for k in LIST_FILTER_KEYS if k in f})
    return f"/adapter/products?{qs}"


def _apply_filters_rows(rows: list, filters=None) -> list:
    """Same predicates as product_list_sql (client shim / local fallback)."""
    f = normalize_filters(filters)
    out = list(rows or [])
    if "min_price" in f:
        out = [p for p in out if int(p.get("price") or 0) >= int(f["min_price"])]
    if "max_price" in f:
        out = [p for p in out if int(p.get("price") or 0) <= int(f["max_price"])]
    if "min_stock" in f:
        out = [p for p in out if int(p.get("stock") or 0) >= int(f["min_stock"])]
    if "max_stock" in f:
        out = [p for p in out if int(p.get("stock") or 0) <= int(f["max_stock"])]
    if "stock_lt" in f:
        out = [p for p in out if int(p.get("stock") or 0) < int(f["stock_lt"])]
    if "stock_gt" in f:
        out = [p for p in out if int(p.get("stock") or 0) > int(f["stock_gt"])]
    if "category" in f:
        out = [p for p in out if (p.get("category") or "") == f["category"]]
    return out


def local_product_sql(filters=None) -> str:
    """Local stamp_desk.db has no visible column."""
    f = normalize_filters(filters)
    where = ["1=1"]
    if "min_price" in f:
        where.append(f"price >= {int(f['min_price'])}")
    if "max_price" in f:
        where.append(f"price <= {int(f['max_price'])}")
    if "min_stock" in f:
        where.append(f"stock >= {int(f['min_stock'])}")
    if "max_stock" in f:
        where.append(f"stock <= {int(f['max_stock'])}")
    if "stock_lt" in f:
        where.append(f"stock < {int(f['stock_lt'])}")
    if "stock_gt" in f:
        where.append(f"stock > {int(f['stock_gt'])}")
    if "category" in f:
        cat = str(f["category"]).replace("'", "''")
        where.append(f"category = '{cat}'")
    return (
        "SELECT id, name, price, stock, category FROM product WHERE "
        + " AND ".join(where)
        + " ORDER BY name"
    )


def _call(method, path, body=None):
    req = urllib.request.Request(BASE + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json", "User-Agent": "StampDesk-Adapter/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise AdapterError(f"adapter {method} {path} -> {e.code}")
    except Exception as e:
        raise AdapterError(f"adapter unreachable: {e}")

def list_products(filters=None):
    """Live shop catalog via GET /adapter/products[?filters].

    Returns (rows, meta) where meta includes http path and requested SQL.
    """
    f = normalize_filters(filters)
    path = product_list_path(f)
    sql = product_list_sql(f)
    rows = _call("GET", path)
    if not isinstance(rows, list):
        raise AdapterError("adapter products: expected list")
    # Shop may ignore query params until it maps them to SQL — enforce locally.
    filtered = _apply_filters_rows(rows, f)
    meta = {
        "http": f"GET {path}",
        "sql": sql,
        "filters": f,
        "raw_count": len(rows),
        "count": len(filtered),
    }
    return filtered, meta

def _resolve_product_id(args):
    pid = args.get("product_id") or args.get("pid") or args.get("id")
    if pid: return pid
    name = args.get("product_name") or args.get("name")
    if name:
        rows, _ = list_products()
        for p in rows:
            if p["name"] == name: return p["id"]
        raise AdapterError(f"product not found: {name}")
    raise AdapterError("product_id or product_name required")

def execute_tool(tool, args):
    """Run one allowed tool through the adapter. Returns adapter response.
    Tools without an adapter endpoint yet return a simulated marker."""
    args = args or {}
    if tool == "adjust_stock":
        pid = _resolve_product_id(args)
        return _call("POST", f"/adapter/stock/{pid}/adjust", {"delta": int(args.get("delta", 0))})
    if tool == "register_product":
        body = {"name": args["name"], "price": int(args["price"]),
                "stock": int(args.get("stock", 0)),
                "category": args.get("category", "가족"),
                "description": args.get("description", ""), "image_url": args.get("image_url", "")}
        return _call("POST", "/adapter/products", body)
    if tool == "hide_product":
        pid = _resolve_product_id(args)
        return _call("POST", f"/adapter/products/{pid}/hide", {})
    if tool == "update_product":
        pid = _resolve_product_id(args)
        body = {k: args[k] for k in ("name","price","stock","category","description","image_url") if k in args}
        return _call("PATCH", f"/adapter/products/{pid}", body)
    if tool == "check_stock":
        pid = _resolve_product_id(args)
        return _call("GET", f"/adapter/stock/{pid}")
    return {"ok": True, "simulated": True, "tool": tool}
