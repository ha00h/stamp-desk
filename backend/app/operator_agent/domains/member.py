"""Member domain — list reads via adapter.members."""
from typing import Optional

from ... import adapter
from ._util import fail, ok_list

READ_INTENTS = ("list_members",)
WRITE_INTENTS = ()
DOMAIN = "member"
LABEL = "회원"


def read_list(intent: str, slots: Optional[dict] = None, think: Optional[list] = None):
    slots = slots or {}
    # 상품 name/visible 슬롯을 쓰지 않음 — member_q만 검색어
    filters = {}
    q = (slots.get("member_q") or slots.get("q") or "").strip()
    if q:
        filters["q"] = q
    try:
        rows, meta = adapter.list_members(filters, adapter.MEMBER_COLUMNS)
    except adapter.AdapterError as e:
        return fail(intent, e, think)
    return ok_list(
        intent, DOMAIN, LABEL, rows, list(adapter.MEMBER_COLUMNS), filters, meta, think
    )
