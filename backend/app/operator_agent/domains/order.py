"""Order domain — list/get + status write intents."""
from typing import Optional

from ... import adapter
from ._util import ask, fail, filters_from_slots, ok_list

READ_INTENTS = ("list_orders", "get_order")
WRITE_INTENTS = ("update_order_status",)
DOMAIN = "order"
LABEL = "주문"


def read_list(intent: str, slots: Optional[dict] = None, think: Optional[list] = None):
    slots = slots or {}
    filters = filters_from_slots(slots)
    try:
        rows, meta = adapter.list_orders(filters, adapter.ORDER_COLUMNS)
    except adapter.AdapterError as e:
        return fail(intent, e, think)
    return ok_list(
        intent, DOMAIN, LABEL, rows, list(adapter.ORDER_COLUMNS), filters, meta, think
    )


def read_one(intent: str, slots: Optional[dict] = None, think: Optional[list] = None):
    slots = slots or {}
    order_id = (slots.get("order_id") or "").strip()
    if not order_id:
        return ask(
            intent,
            DOMAIN,
            "주문 ID를 알려 주세요. 예: 주문번호 abc-123 조회",
            ["order_id"],
            slots,
        )
    try:
        row, meta = adapter.get_order(order_id)
    except adapter.AdapterError as e:
        return fail(intent, e, think)
    return ok_list(
        intent,
        DOMAIN,
        LABEL,
        [row],
        list(adapter.ORDER_COLUMNS),
        {"order_id": order_id},
        meta,
        think,
    )
