"""Customer inquiry adapter — list/get + answer/status writes."""
from .common import AdapterError, call, match_text, project_rows

COLUMNS = ("id", "status", "customer_ref", "body", "created_at", "channel")
INQUIRY_COLUMNS = COLUMNS
TOOLS = {"answer_inquiry", "update_inquiry_status"}


def list_inquiries(filters=None, columns=None):
    """Prefer adapter inquiries; fall back to admin list."""
    f = filters or {}
    cols = list(columns or COLUMNS)
    http = "GET /adapter/inquiries"
    try:
        rows = call("GET", "/adapter/inquiries")
    except AdapterError:
        http = "GET /api/admin/inquiries"
        rows = call("GET", "/api/admin/inquiries")
    if not isinstance(rows, list):
        raise AdapterError("inquiries: expected list")
    status = (f.get("status") or "").strip()
    if status:
        rows = [r for r in rows if str(r.get("status") or "").lower() == status.lower()]
    q = (f.get("q") or f.get("inquiry_id") or f.get("customer_ref") or "").strip()
    if q:
        rows = [
            r for r in rows
            if match_text(r, q, ("id", "customer_ref", "body", "channel", "status"))
        ]
    projected = project_rows(rows, cols)
    meta = {
        "http": http,
        "domain": "inquiry",
        "filters": {k: v for k, v in f.items() if v not in ("", None)},
        "columns": cols,
        "count": len(projected),
    }
    return projected, meta


def get_inquiry(inquiry_id: str):
    iid = (inquiry_id or "").strip()
    if not iid:
        raise AdapterError("inquiry_id required")
    rows, meta = list_inquiries({"inquiry_id": iid}, COLUMNS)
    row = next((r for r in rows if str(r.get("id")) == iid), None)
    if not row and rows and len(rows) == 1:
        row = rows[0]
    if not row:
        raise AdapterError(f"inquiry not found: {iid}")
    return row, {**meta, "id": iid}


def execute(tool, args):
    args = args or {}
    if tool == "answer_inquiry":
        iid = (args.get("inquiry_id") or args.get("id") or "").strip()
        answer = (args.get("answer") or args.get("reply") or args.get("body") or "").strip()
        if not iid or not answer:
            raise AdapterError("inquiry_id and answer required")
        return call("POST", f"/adapter/inquiries/{iid}/answer", {"answer": answer})
    if tool == "update_inquiry_status":
        iid = (args.get("inquiry_id") or args.get("id") or "").strip()
        status = (args.get("status") or "").strip()
        if not iid or not status:
            raise AdapterError("inquiry_id and status required")
        return call("POST", f"/api/admin/inquiries/{iid}/status", {"status": status})
    raise AdapterError(f"unknown inquiry tool: {tool}")
