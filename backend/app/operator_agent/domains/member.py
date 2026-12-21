"""Member domain — list reads via adapter.members."""
from typing import Optional

from ... import adapter
from ._util import fail, member_filters_from_slots, ok_list, resolve_columns

READ_INTENTS = ("list_members",)
WRITE_INTENTS = ()
DOMAIN = "member"
LABEL = "회원"


def read_list(
    intent: str,
    slots: Optional[dict] = None,
    think: Optional[list] = None,
    text: str = "",
):
    slots = slots or {}
    filters = adapter.members.normalize_filters(member_filters_from_slots(slots))
    columns = resolve_columns(
        DOMAIN,
        slots,
        text,
        adapter.members.normalize_columns,
        adapter.members.DEFAULT_LIST_COLUMNS,
    )
    # 누구인지 바로 보이게 이름은 항상 포함한다
    if "name" not in columns:
        if columns and columns[0] == "id":
            columns = ["id", "name"] + columns[1:]
        else:
            columns = ["name"] + columns
    try:
        rows, meta = adapter.list_members(filters, columns)
    except adapter.AdapterError as e:
        return fail(intent, e, think)
    return ok_list(intent, DOMAIN, LABEL, rows, columns, filters, meta, think)
