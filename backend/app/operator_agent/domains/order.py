"""Order domain — list/get + status write intents."""
from typing import Optional

from ... import adapter
from ._util import ask, fail, ok_list, order_filters_from_slots, resolve_columns

READ_INTENTS = ("list_orders", "get_order")
WRITE_INTENTS = ("update_order_status",)
DOMAIN = "order"
LABEL = "주문"


def read_list(
    intent: str,
    slots: Optional[dict] = None,
    think: Optional[list] = None,
    text: str = "",
):
    slots = slots or {}
    filters = adapter.orders.normalize_filters(order_filters_from_slots(slots))
    columns = resolve_columns(
        DOMAIN,
        slots,
        text,
        adapter.orders.normalize_columns,
        adapter.orders.DEFAULT_LIST_COLUMNS,
    )
    try:
        rows, meta = adapter.list_orders(filters, columns)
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
    order_id = (slots.get("order_id") or "").strip()
    if not order_id:
        return ask(
            intent,
            DOMAIN,
            "주문 ID를 알려 주세요. 예: 주문번호 abc-123 조회",
            ["order_id"],
            slots,
        )
    columns = resolve_columns(
        DOMAIN,
        slots,
        text,
        adapter.orders.normalize_columns,
        adapter.orders.DEFAULT_LIST_COLUMNS,
    )
    try:
        row, meta = adapter.get_order(order_id)
    except adapter.AdapterError as e:
        return fail(intent, e, think)
    # 단건도 요청 컬럼으로 투영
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
        {"order_id": order_id},
        meta,
        think,
    )
