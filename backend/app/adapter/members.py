"""Member adapter — admin member list (no public adapter list yet)."""
from .common import AdapterError, call, match_text, normalize_column_list, project_rows, take_str_filters

COLUMNS = ("id", "email", "name", "phone", "created_at")
MEMBER_COLUMNS = COLUMNS  # back-compat
LIST_COLUMN_KEYS = COLUMNS
DEFAULT_LIST_COLUMNS = COLUMNS
LIST_FILTER_KEYS = ("q", "email", "name_like")
TOOLS = set()  # no write tools yet


def normalize_columns(columns=None) -> list:
    return normalize_column_list(columns, LIST_COLUMN_KEYS, DEFAULT_LIST_COLUMNS)


def normalize_filters(filters=None) -> dict:
    """Member list filters: q (이름·이메일·전화), email, name_like."""
    raw = dict(filters or {})
    # slots may use member_q
    if not raw.get("q") and raw.get("member_q"):
        raw["q"] = raw.get("member_q")
    out = take_str_filters(raw, LIST_FILTER_KEYS)
    # collapse name_like into q when q empty
    if "name_like" in out and "q" not in out:
        out["q"] = out.pop("name_like")
    elif "name_like" in out:
        out.pop("name_like", None)
    return out


def list_members(filters=None, columns=None):
    """GET /api/admin/members."""
    f = normalize_filters(filters)
    cols = normalize_columns(columns)
    rows = call("GET", "/api/admin/members")
    if not isinstance(rows, list):
        raise AdapterError("admin members: expected list")
    raw_count = len(rows)
    q = (f.get("q") or f.get("email") or "").strip()
    if q:
        rows = [r for r in rows if match_text(r, q, ("id", "email", "name", "phone"))]
    projected = project_rows(rows, cols)
    meta = {
        "http": "GET /api/admin/members",
        "domain": "member",
        "filters": f,
        "columns": cols,
        "raw_count": raw_count,
        "count": len(projected),
    }
    return projected, meta


def execute(tool, args):
    raise AdapterError(f"unknown member tool: {tool}")
