"""Inquiry domain — list/get + answer/status write intents."""
from typing import Optional

from ... import adapter
from ._util import ask, fail, inquiry_filters_from_slots, ok_list, resolve_columns

READ_INTENTS = ("list_inquiries", "get_inquiry")
WRITE_INTENTS = ("answer_inquiry", "update_inquiry_status")
DOMAIN = "inquiry"
LABEL = "문의"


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
