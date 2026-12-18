"""Member adapter — admin member list (no public adapter list yet)."""
from .common import AdapterError, call, match_text, project_rows

COLUMNS = ("id", "email", "name", "phone", "created_at")
MEMBER_COLUMNS = COLUMNS  # back-compat
TOOLS = set()  # no write tools yet


def list_members(filters=None, columns=None):
    """GET /api/admin/members."""
    f = filters or {}
    cols = list(columns or COLUMNS)
    rows = call("GET", "/api/admin/members")
    if not isinstance(rows, list):
        raise AdapterError("admin members: expected list")
    raw_count = len(rows)
    q = (f.get("q") or f.get("name_like") or f.get("email") or "").strip()
    if q:
        rows = [r for r in rows if match_text(r, q, ("id", "email", "name", "phone"))]
    projected = project_rows(rows, cols)
    meta = {
        "http": "GET /api/admin/members",
        "domain": "member",
        "filters": {k: v for k, v in f.items() if v not in ("", None)},
        "columns": cols,
        "raw_count": raw_count,
        "count": len(projected),
    }
    return projected, meta


def execute(tool, args):
    raise AdapterError(f"unknown member tool: {tool}")
