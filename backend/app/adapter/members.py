"""Member adapter — admin member list (no public adapter list yet)."""
from .common import AdapterError, call, match_text, normalize_column_list, project_rows, take_str_filters

# 샵 실제 필드: name, email, grade, point (+ id, created_at)
COLUMNS = ("id", "name", "email", "grade", "point")
MEMBER_COLUMNS = COLUMNS  # back-compat
LIST_COLUMN_KEYS = ("id", "name", "email", "grade", "point", "created_at")
DEFAULT_LIST_COLUMNS = COLUMNS
LIST_FILTER_KEYS = ("q", "email", "name_like", "grade")
LIST_INT_FILTER_KEYS = ("min_point", "max_point", "point_lt", "point_gt")
KNOWN_GRADES = ("VIP", "골드", "일반")
TOOLS = set()  # no write tools yet


def normalize_columns(columns=None) -> list:
    return normalize_column_list(columns, LIST_COLUMN_KEYS, DEFAULT_LIST_COLUMNS)


def normalize_grade(value) -> str:
    s = str(value or "").strip()
    if not s:
        return ""
    for g in KNOWN_GRADES:
        if s.lower() == g.lower() or s == g:
            return g
    return s


def normalize_filters(filters=None) -> dict:
    """Member filters: q/email/grade + point range (min/max/lt/gt)."""
    raw = dict(filters or {})
    if not raw.get("q") and raw.get("member_q"):
        raw["q"] = raw.get("member_q")
    out = take_str_filters(raw, LIST_FILTER_KEYS)
    if "name_like" in out and "q" not in out:
        out["q"] = out.pop("name_like")
    elif "name_like" in out:
        out.pop("name_like", None)
    if out.get("grade"):
        out["grade"] = normalize_grade(out["grade"])
    # q가 등급명만이면 grade 필터로 승격
    q = out.get("q") or ""
    if q and not out.get("grade"):
        g = normalize_grade(q)
        if g in KNOWN_GRADES or any(g.lower() == k.lower() for k in KNOWN_GRADES):
            out["grade"] = normalize_grade(g)
            out.pop("q", None)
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
        rows = [
            r for r in rows
            if str(r.get("grade") or "").lower() == grade.lower()
        ]
    if "min_point" in f:
        rows = [r for r in rows if int(r.get("point") or 0) >= int(f["min_point"])]
    if "max_point" in f:
        rows = [r for r in rows if int(r.get("point") or 0) <= int(f["max_point"])]
    if "point_lt" in f:
        rows = [r for r in rows if int(r.get("point") or 0) < int(f["point_lt"])]
    if "point_gt" in f:
        rows = [r for r in rows if int(r.get("point") or 0) > int(f["point_gt"])]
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
