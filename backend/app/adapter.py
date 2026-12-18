"""Shop adapter client. Agent tools execute through the shop's adapter API,
never by touching the shop DB directly. Default target: 한판 즐겨봐.

List reads send filter/column query params so the shop can assemble SQL.
Until the shop honors those params, the client applies the same predicates
locally after fetch.
"""
import json, os, urllib.request, urllib.error, urllib.parse

BASE = os.environ.get("SHOP_ADAPTER_URL", "https://shop.hyeheaglab.com").rstrip("/")

class AdapterError(Exception): pass

# Query params the shop adapter should map to SQL WHERE / SELECT.
LIST_FILTER_KEYS = (
    "min_price", "max_price",
    "min_stock", "max_stock",
    "stock_lt", "stock_gt",
    "category",
    "name_eq", "name_like",
    # 1=공개, 0=비공개, -1=전체(공개+비공개). 미지정이면 키 자체 없음 → 공개만.
    "visible",
)
LIST_COLUMN_KEYS = ("id", "name", "price", "stock", "category", "visible")


DEFAULT_LIST_COLUMNS = ("id", "name", "price", "stock", "category", "visible")


def normalize_columns(columns=None) -> list:
    """Whitelist projection columns. Empty → full default set including visible."""
    if not columns:
        return list(DEFAULT_LIST_COLUMNS)
    if isinstance(columns, str):
        raw = [c.strip() for c in columns.split(",") if c.strip()]
    else:
        raw = [str(c).strip() for c in columns if str(c).strip()]
    out = []
    for c in raw:
        c = c.lower()
        if c in LIST_COLUMN_KEYS and c not in out:
            out.append(c)
    return out or list(DEFAULT_LIST_COLUMNS)


def normalize_filters(filters=None) -> dict:
    """Keep only supported list filters. 0 is unset for most ints; visible 0 is real."""
    if not filters:
        return {}
    out = {}
    for k in LIST_FILTER_KEYS:
        if k not in filters:
            continue
        v = filters[k]
        if k == "visible":
            if v in (None, ""):
                continue
            if isinstance(v, str) and v.strip().lower() in ("all", "any", "*"):
                out["visible"] = -1
                continue
            try:
                n = int(v)
            except (TypeError, ValueError):
                continue
            # 1=공개, 0=비공개, -1=전체. 그 외(예: 2=미지정)는 무시
            if n in (0, 1, -1):
                out["visible"] = n
            continue
        if k in ("category", "name_eq", "name_like"):
            s = str(v or "").strip()
            if s:
                out[k] = s
            continue
        if v in (None, ""):
            continue
        try:
            n = int(v)
        except (TypeError, ValueError):
            continue
        # 0 = unset in LLM/slots (품절은 stock_lt=1 등으로 표현)
        if n == 0:
            continue
        out[k] = n
    return out


def product_list_sql(filters=None, columns=None) -> str:
    """Reference SQL the shop should assemble from filters/columns."""
    f = normalize_filters(filters)
    cols = normalize_columns(columns)
    select = ", ".join(cols)
    where = []
    vis = f.get("visible")
    if vis is None or vis == 1:
        where.append("COALESCE(visible, 1) = 1")
    elif vis == 0:
        where.append("COALESCE(visible, 1) = 0")
    # vis == -1 → no visibility clause (전체)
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
    if "name_eq" in f:
        nm = str(f["name_eq"]).replace("'", "''")
        where.append(f"name = '{nm}'")
    if "name_like" in f:
        nm = str(f["name_like"]).replace("'", "''")
        where.append(f"name LIKE '%{nm}%'")
    if not where:
        where = ["1=1"]
    return (
        f"SELECT {select} FROM product WHERE "
        + " AND ".join(where)
        + " ORDER BY name"
    )


def product_list_path(filters=None, columns=None) -> str:
    f = normalize_filters(filters)
    cols = normalize_columns(columns)
    params = {k: f[k] for k in LIST_FILTER_KEYS if k in f}
    # only send columns when not the full default set
    if cols != list(DEFAULT_LIST_COLUMNS):
        params["columns"] = ",".join(cols)
    if not params:
        return "/adapter/products"
    qs = urllib.parse.urlencode(params)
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
    if "name_eq" in f:
        target = f["name_eq"]
        out = [p for p in out if (p.get("name") or "") == target]
    if "name_like" in f:
        needle = f["name_like"].lower()
        out = [p for p in out if needle in (p.get("name") or "").lower()]
    if "visible" in f:
        if f["visible"] == -1:
            pass
        else:
            want = int(f["visible"])
            out = [p for p in out if int(p.get("visible", 1) or 0) == want]
    elif any("visible" in (p or {}) for p in out):
        # 기본: 공개만 (어댑터가 visible을 줄 때 로컬 보정)
        out = [p for p in out if int(p.get("visible", 1) or 0) == 1]
    return out


def local_product_sql(filters=None, columns=None) -> str:
    """Local stamp_desk.db has no visible column."""
    f = normalize_filters(filters)
    cols = normalize_columns(columns)
    # local always needs id for UI even if projecting; drop shop-only visible
    select_cols = [c for c in cols if c != "visible"]
    if "id" not in select_cols:
        select_cols = ["id"] + select_cols
    select = ", ".join(select_cols)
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
    if "name_eq" in f:
        nm = str(f["name_eq"]).replace("'", "''")
        where.append(f"name = '{nm}'")
    if "name_like" in f:
        nm = str(f["name_like"]).replace("'", "''")
        where.append(f"name LIKE '%{nm}%'")
    return (
        f"SELECT {select} FROM product WHERE "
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

def list_products(filters=None, columns=None):
    """Live shop catalog via GET /adapter/products[?filters&columns].

    Adapter list is public-only. Requests for hidden or all products fall back
    to GET /api/admin/products, then apply the same filters locally.

    Returns (rows, meta) where meta includes http path and reference SQL.
    """
    f = normalize_filters(filters)
    cols = normalize_columns(columns)
    path = product_list_path(f, cols)
    sql = product_list_sql(f, cols)
    # Shop /adapter/products omits hidden rows; admin list includes visible=0.
    if f.get("visible") in (0, -1):
        http = "GET /api/admin/products"
        rows = _call("GET", "/api/admin/products")
    else:
        http = f"GET {path}"
        rows = _call("GET", path)
    if not isinstance(rows, list):
        raise AdapterError("adapter products: expected list")
    # Shop may ignore query params until it maps them to SQL — enforce locally.
    filtered = _apply_filters_rows(rows, f)
    meta = {
        "http": http,
        "sql": sql,
        "filters": f,
        "columns": cols,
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
    if tool == "delete_product":
        # Shop OpenAPI still has no DELETE on /adapter/products/{pid} (405).
        # Admin API already supports hard delete — use that until adapter catches up.
        pid = _resolve_product_id(args)
        try:
            return _call("DELETE", f"/adapter/products/{pid}")
        except AdapterError as e:
            if "-> 405" not in str(e):
                raise
            return _call("DELETE", f"/api/admin/products/{pid}")
    if tool == "update_product":
        pid = _resolve_product_id(args)
        body = {k: args[k] for k in ("name","price","stock","category","description","image_url") if k in args}
        return _call("PATCH", f"/adapter/products/{pid}", body)
    if tool == "check_stock":
        pid = _resolve_product_id(args)
        return _call("GET", f"/adapter/stock/{pid}")
    return {"ok": True, "simulated": True, "tool": tool}
