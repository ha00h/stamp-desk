"""Inquiry domain — list/get + answer/status write intents."""
from typing import Optional

from ... import adapter
from ._util import ask, fail, filters_from_slots, ok_list

READ_INTENTS = ("list_inquiries", "get_inquiry")
WRITE_INTENTS = ("answer_inquiry", "update_inquiry_status")
DOMAIN = "inquiry"
LABEL = "문의"


def read_list(intent: str, slots: Optional[dict] = None, think: Optional[list] = None):
    slots = slots or {}
    filters = filters_from_slots(slots)
    try:
        rows, meta = adapter.list_inquiries(filters, adapter.INQUIRY_COLUMNS)
    except adapter.AdapterError as e:
        return fail(intent, e, think)
    return ok_list(
        intent, DOMAIN, LABEL, rows, list(adapter.INQUIRY_COLUMNS), filters, meta, think
    )


def read_one(intent: str, slots: Optional[dict] = None, think: Optional[list] = None):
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
    try:
        row, meta = adapter.get_inquiry(inquiry_id)
    except adapter.AdapterError as e:
        return fail(intent, e, think)
    return ok_list(
        intent,
        DOMAIN,
        LABEL,
        [row],
        list(adapter.INQUIRY_COLUMNS),
        {"inquiry_id": inquiry_id},
        meta,
        think,
    )
