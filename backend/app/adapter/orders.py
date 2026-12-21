"""Order adapter — admin list + adapter get + status update."""
from .common import AdapterError, call, match_text, normalize_column_list, project_rows, take_str_filters

# 샵 실제 필드: customer_ref, total, status, tracking_no, ordered_at, items[]
# product_name 은 items 요약용 파생 컬럼
COLUMNS = (
    "id",
    "customer_ref",
    "status",
    "total",
    "amount",
    "tracking_no",
    "ordered_at",
    "product_name",
    "product_id",
)
ORDER_COLUMNS = COLUMNS
LIST_COLUMN_KEYS = COLUMNS
DEFAULT_LIST_COLUMNS = COLUMNS
LIST_FILTER_KEYS = ("q", "status", "order_id", "customer_ref", "tracking_no")
LIST_INT_FILTER_KEYS = ("min_total", "max_total")
# 한국어·영문 상태 → 샵 status
STATUS_ALIASES = {
    "paid": "paid",
    "결제": "paid",
    "결제완료": "paid",
    "결제됨": "paid",
    "입금": "paid",
    "입금완료": "paid",
    "shipped": "shipped",
    "배송중": "shipped",
    "출고": "shipped",
    "출고완료": "shipped",
    "발송": "shipped",
    "발송완료": "shipped",
    "delivered": "delivered",
    "배송완료": "delivered",
    "배달완료": "delivered",
    "완료": "delivered",
    "수령": "delivered",
}
TOOLS = {"update_order_status"}


def normalize_columns(columns=None) -> list:
    return normalize_column_list(columns, LIST_COLUMN_KEYS, DEFAULT_LIST_COLUMNS)


def normalize_status(value) -> str:
    s = str(value or "").strip()
    if not s:
        return ""
    key = s.lower() if s.isascii() else s
    if key in STATUS_ALIASES:
        return STATUS_ALIASES[key]
    # 부분 매칭: "배송 중" 등
    compact = s.replace(" ", "")
    for alias, canon in STATUS_ALIASES.items():
        if alias in compact or alias in s:
            return canon
    return s.lower() if s.isascii() else s


def normalize_filters(filters=None) -> dict:
    """Order filters: status, customer_ref/q, order_id, tracking_no, min/max total."""
    raw = dict(filters or {})
    out = take_str_filters(raw, LIST_FILTER_KEYS)
    if out.get("status"):
        out["status"] = normalize_status(out["status"])
    for k in LIST_INT_FILTER_KEYS:
        if k not in raw:
            continue
        v = raw.get(k)
        if v in (None, "", 0, "0"):
            continue
        try:
            n = int(str(v).replace(",", ""))
        except (TypeError, ValueError):
            continue
        if n > 0:
            out[k] = n
    return out


def _enrich_row(row: dict) -> dict:
    r = dict(row or {})
    items = r.get("items") if isinstance(r.get("items"), list) else []
    names = []
    for it in items:
        if not isinstance(it, dict):
            continue
        nm = (it.get("product_name") or "").strip()
        if nm and nm not in names:
            names.append(nm)
        if not r.get("product_id") and it.get("product_id"):
            r["product_id"] = it.get("product_id")
    if names and not r.get("product_name"):
        r["product_name"] = ", ".join(names)
    elif not r.get("product_name"):
        r["product_name"] = ""
    if r.get("ordered_at") and not r.get("created_at"):
        r["created_at"] = r.get("ordered_at")
    # total → amount alias for Desk console
    if r.get("amount") is None and r.get("total") is not None:
        try:
            r["amount"] = int(r.get("total") or 0)
        except (TypeError, ValueError):
            r["amount"] = r.get("total")
    return r


def _row_search_blob(row: dict) -> dict:
    """match_text용 — items 상품명도 검색되게 평탄화."""
    r = _enrich_row(row)
    items = row.get("items") if isinstance(row.get("items"), list) else []
    extra = " ".join(
        str(it.get("product_name") or "") for it in items if isinstance(it, dict)
    )
    r["_search"] = f"{r.get('product_name') or ''} {extra}".strip()
    return r


def list_orders(filters=None, columns=None):
    """GET /api/admin/orders with optional status / q / total filters."""
    f = normalize_filters(filters)
    cols = normalize_columns(columns)
    rows = call("GET", "/api/admin/orders")
    if not isinstance(rows, list):
        raise AdapterError("admin orders: expected list")
    raw_count = len(rows)
    status = (f.get("status") or "").strip()
    if status:
        rows = [r for r in rows if str(r.get("status") or "").lower() == status.lower()]
    if "min_total" in f:
        rows = [r for r in rows if int(r.get("total") or 0) >= int(f["min_total"])]
    if "max_total" in f:
        rows = [r for r in rows if int(r.get("total") or 0) <= int(f["max_total"])]
    q = (
        f.get("q")
        or f.get("order_id")
        or f.get("customer_ref")
        or f.get("tracking_no")
        or ""
    ).strip()
    if q:
        matched = []
        for r in rows:
            blob = _row_search_blob(r)
            if match_text(
                blob,
                q,
                ("id", "customer_ref", "product_name", "status", "tracking_no", "_search"),
            ):
                matched.append(r)
        rows = matched
    enriched = [_enrich_row(r) for r in rows]
    projected = project_rows(enriched, cols)
    meta = {
        "http": "GET /api/admin/orders",
        "domain": "order",
        "filters": f,
        "columns": cols,
        "raw_count": raw_count,
        "count": len(projected),
    }
    return projected, meta


def get_order(order_id: str):
    oid = (order_id or "").strip()
    if not oid:
        raise AdapterError("order_id required")
    try:
        row = call("GET", f"/adapter/orders/{oid}")
        http = f"GET /adapter/orders/{oid}"
    except AdapterError:
        rows, _ = list_orders({"order_id": oid}, COLUMNS)
        row = next((r for r in rows if str(r.get("id")) == oid), None)
        if not row:
            raise AdapterError(f"order not found: {oid}")
        http = "GET /api/admin/orders (local match)"
    meta = {"http": http, "domain": "order", "id": oid}
    return _enrich_row(row) if isinstance(row, dict) else row, meta


def execute(tool, args):
    args = args or {}
    if tool == "update_order_status":
        oid = (args.get("order_id") or args.get("id") or "").strip()
        status = normalize_status(args.get("status") or "")
        if not oid or not status:
            raise AdapterError("order_id and status required")
        return call("POST", f"/api/admin/orders/{oid}/status", {"status": status})
    raise AdapterError(f"unknown order tool: {tool}")
