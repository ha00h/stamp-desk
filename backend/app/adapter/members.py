"""Member adapter — admin member list (no public adapter list yet)."""
from .common import AdapterError, call, match_text, normalize_column_list, project_rows, take_str_filters

# 샵 실제 필드: name, email, grade, point (+ id, created_at)
COLUMNS = ("id", "name", "email", "grade", "point")
MEMBER_COLUMNS = COLUMNS  # back-compat
LIST_COLUMN_KEYS = ("id", "name", "email", "grade", "point", "created_at")
DEFAULT_LIST_COLUMNS = COLUMNS
LIST_FILTER_KEYS = ("q", "email", "name_like", "grade")
TOOLS = set()  # no write tools yet


def normalize_columns(columns=None) -> list:
    return normalize_column_list(columns, LIST_COLUMN_KEYS, DEFAULT_LIST_COLUMNS)


def normalize_filters(filters=None) -> dict:
    """Member list filters: q (이름·이메일), email, name_like, grade."""
    raw = dict(filters or {})
    if not raw.get("q") and raw.get("member_q"):
        raw["q"] = raw.get("member_q")
    out = take_str_filters(raw, LIST_FILTER_KEYS)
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
    grade = (f.get("grade") or "").strip()
    if grade:
        rows = [r for r in rows if str(r.get("grade") or "") == grade]
    q = (f.get("q") or f.get("email") or "").strip()
    if q:
        rows = [r for r in rows if match_text(r, q, ("id", "email", "name", "grade"))]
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
