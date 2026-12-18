"""Inquiry domain — list/get + answer/status write intents."""
from typing import List, Optional, Tuple

from ... import adapter
from ._util import ask, fail, inquiry_filters_from_slots, ok_list, resolve_columns

READ_INTENTS = ("list_inquiries", "get_inquiry")
WRITE_INTENTS = ("answer_inquiry", "update_inquiry_status")
DOMAIN = "inquiry"
LABEL = "문의"


def resolve_for_answer(
    slots: Optional[dict] = None,
    think: Optional[list] = None,
) -> Tuple[str, List[dict], Optional[dict]]:
    """inquiry_id가 없으면 고객명/검색어로 미답변 문의 1건을 고른다.

    Returns (inquiry_id, candidates, hit_row).
    id가 확정되면 candidates는 [] 이고 hit_row는 검색으로 찾은 행(있을 때).
    여러 건이면 id="" 와 후보 목록.
    """
    slots = slots or {}
    iid = (slots.get("inquiry_id") or "").strip()
    if iid:
        return iid, [], None
    q = (
        slots.get("inquiry_q")
        or slots.get("customer_ref")
        or slots.get("q")
        or ""
    ).strip()
    if not q:
        return "", [], None
    try:
        rows, _meta = adapter.list_inquiries(
            {"q": q, "status": "open", "has_answer": False},
            adapter.inquiries.DEFAULT_LIST_COLUMNS,
        )
    except adapter.AdapterError as e:
        if think is not None:
            think.append(f"문의 대상 검색 실패: {e}")
        return "", [], None
    if think is not None:
        think.append(f"답글 대상 검색 q={q!r} → {len(rows)}건")
    if len(rows) == 1:
        return str(rows[0].get("id") or ""), [], rows[0]
    return "", rows, None


def read_list(
    intent: str,
    slots: Optional[dict] = None,
    think: Optional[list] = None,
    text: str = "",
):
    slots = slots or {}
    filters = adapter.inquiries.normalize_filters(inquiry_filters_from_slots(slots))
    columns = resolve_columns(
        DOMAIN,
        slots,
        text,
        adapter.inquiries.normalize_columns,
        adapter.inquiries.DEFAULT_LIST_COLUMNS,
    )
    # 대기(open)·답글없음만 볼 때는 답글 컬럼이 항상 비어 있으므로 제외
    # (명시적으로 columns 슬롯을 준 경우는 그대로 둠)
    if not slots.get("columns"):
        if filters.get("status") == "open" or filters.get("has_answer") is False:
            columns = [c for c in columns if c != "answer"]
    try:
        rows, meta = adapter.list_inquiries(filters, columns)
    except adapter.AdapterError as e:
        return fail(intent, e, think)
    return ok_list(intent, DOMAIN, LABEL, rows, columns, filters, meta, think)


def read_one(
    intent: str,
    slots: Optional[dict] = None,
    think: Optional[list] = None,
    text: str = "",
):
    slots = slots or {}
    inquiry_id = (slots.get("inquiry_id") or "").strip()
    if not inquiry_id:
        return ask(
            intent,
            DOMAIN,
            "문의 ID를 알려 주세요. 예: 문의번호 xyz 조회",
            ["inquiry_id"],
            slots,
        )
    columns = resolve_columns(
        DOMAIN,
        slots,
        text,
        adapter.inquiries.normalize_columns,
        adapter.inquiries.DEFAULT_LIST_COLUMNS,
    )
    try:
        row, meta = adapter.get_inquiry(inquiry_id)
    except adapter.AdapterError as e:
        return fail(intent, e, think)
    if row and columns:
        projected = {c: row.get(c) for c in columns}
        if "id" in row:
            projected["id"] = row.get("id")
        row = projected
    return ok_list(
        intent,
        DOMAIN,
        LABEL,
        [row],
        columns,
        {"inquiry_id": inquiry_id},
        meta,
        think,
    )
