"""Order adapter — admin list + adapter get + status update."""
from .common import AdapterError, call, match_text, project_rows

COLUMNS = ("id", "status", "customer_ref", "total", "created_at", "product_name")
ORDER_COLUMNS = COLUMNS
TOOLS = {"update_order_status"}


def list_orders(filters=None, columns=None):
    """GET /api/admin/orders with optional status / q filters."""
    f = filters or {}
    cols = list(columns or COLUMNS)
    rows = call("GET", "/api/admin/orders")
    if not isinstance(rows, list):
        raise AdapterError("admin orders: expected list")
    status = (f.get("status") or "").strip()
    if status:
        rows = [r for r in rows if str(r.get("status") or "").lower() == status.lower()]
    q = (f.get("q") or f.get("order_id") or f.get("customer_ref") or "").strip()
    if q:
        rows = [
            r for r in rows
            if match_text(r, q, ("id", "customer_ref", "product_name", "status"))
        ]
    projected = project_rows(rows, cols)
    meta = {
        "http": "GET /api/admin/orders",
        "domain": "order",
        "filters": {k: v for k, v in f.items() if v not in ("", None)},
        "columns": cols,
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
    return row, meta


def execute(tool, args):
    args = args or {}
    if tool == "update_order_status":
        oid = (args.get("order_id") or args.get("id") or "").strip()
        status = (args.get("status") or "").strip()
        if not oid or not status:
            raise AdapterError("order_id and status required")
        return call("POST", f"/api/admin/orders/{oid}/status", {"status": status})
    raise AdapterError(f"unknown order tool: {tool}")
