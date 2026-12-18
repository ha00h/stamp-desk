"""Customer inquiry adapter — list/get + answer/status writes."""
from .common import AdapterError, call, match_text, normalize_column_list, project_rows, take_str_filters

# 샵 실제 필드: customer_ref, title, body, status, created_at, answer
COLUMNS = ("id", "customer_ref", "title", "status", "body", "answer", "created_at")
INQUIRY_COLUMNS = COLUMNS
LIST_COLUMN_KEYS = (
    "id", "customer_ref", "title", "status", "body", "answer", "created_at", "channel",
)
DEFAULT_LIST_COLUMNS = COLUMNS
LIST_FILTER_KEYS = ("q", "status", "inquiry_id", "customer_ref")
STATUS_ALIASES = {
    "open": "open",
    "대기": "open",
    "미답변": "open",
    "미처리": "open",
    "신규": "open",
    "열림": "open",
    "answered": "answered",
    "답변완료": "answered",
    "답변됨": "answered",
    "답글완료": "answered",
    "완료": "answered",
    "처리완료": "answered",
    "닫힘": "answered",
    "closed": "answered",
}
TOOLS = {"answer_inquiry", "update_inquiry_status"}


def normalize_columns(columns=None) -> list:
    return normalize_column_list(columns, LIST_COLUMN_KEYS, DEFAULT_LIST_COLUMNS)


def normalize_status(value) -> str:
    s = str(value or "").strip()
    if not s:
        return ""
    key = s.lower() if s.isascii() else s
    if key in STATUS_ALIASES:
        return STATUS_ALIASES[key]
    compact = s.replace(" ", "")
    for alias, canon in STATUS_ALIASES.items():
        if alias in compact or alias in s:
            return canon
    return s.lower() if s.isascii() else s


def has_answer(row: dict) -> bool:
    """답글(answer) 본문이 있는지."""
    ans = (row or {}).get("answer")
    if ans is None:
        return False
    return bool(str(ans).strip())


def is_answered(row: dict) -> bool:
    """상태=answered 이거나 답글이 있으면 답변됨."""
    st = str((row or {}).get("status") or "").lower()
    return st == "answered" or has_answer(row)


def is_open(row: dict) -> bool:
    """상태=open 이고 답글이 없으면 대기."""
    return not is_answered(row)


def normalize_filters(filters=None) -> dict:
    """Inquiry filters: status, customer_ref/q, inquiry_id, has_answer (bool)."""
    raw = dict(filters or {})
    out = take_str_filters(raw, LIST_FILTER_KEYS)
    if out.get("status"):
        out["status"] = normalize_status(out["status"])
    # has_answer: True / False / 미지정
    if "has_answer" in raw and raw.get("has_answer") is not None and raw.get("has_answer") != "":
        v = raw.get("has_answer")
        if isinstance(v, bool):
            out["has_answer"] = v
        elif str(v).strip().lower() in ("1", "true", "yes", "y", "있음", "있는"):
            out["has_answer"] = True
        elif str(v).strip().lower() in ("0", "false", "no", "n", "없음", "없는"):
            out["has_answer"] = False
    return out


def list_inquiries(filters=None, columns=None):
    """Prefer adapter inquiries; fall back to admin list.

    대기/답변 여부는 status + answer(답글) 유무로 함께 판단한다.
    """
    f = normalize_filters(filters)
    cols = normalize_columns(columns)
    http = "GET /adapter/inquiries"
    try:
        rows = call("GET", "/adapter/inquiries")
    except AdapterError:
        http = "GET /api/admin/inquiries"
        rows = call("GET", "/api/admin/inquiries")
    if not isinstance(rows, list):
        raise AdapterError("inquiries: expected list")
    raw_count = len(rows)

    status = (f.get("status") or "").strip()
    if status == "open":
        rows = [r for r in rows if is_open(r)]
    elif status == "answered":
        rows = [r for r in rows if is_answered(r)]
    elif status:
        rows = [r for r in rows if str(r.get("status") or "").lower() == status.lower()]

    if "has_answer" in f:
        want = bool(f["has_answer"])
        rows = [r for r in rows if has_answer(r) is want]

    q = (f.get("q") or f.get("inquiry_id") or f.get("customer_ref") or "").strip()
    if q:
        rows = [
            r for r in rows
            if match_text(
                r, q, ("id", "customer_ref", "title", "body", "status", "answer")
            )
        ]
    projected = project_rows(rows, cols)
    meta = {
        "http": http,
        "domain": "inquiry",
        "filters": f,
        "columns": cols,
        "raw_count": raw_count,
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
        status = normalize_status(args.get("status") or "")
        if not iid or not status:
            raise AdapterError("inquiry_id and status required")
        return call("POST", f"/api/admin/inquiries/{iid}/status", {"status": status})
    raise AdapterError(f"unknown inquiry tool: {tool}")
