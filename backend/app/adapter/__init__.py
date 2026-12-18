"""Shop adapter facade — domain clients under one package.

Usage stays `from app import adapter` / `from . import adapter`.
Domain modules: products, members, orders, inquiries (+ common HTTP).
"""
from .common import BASE, AdapterError, call, _call  # noqa: F401
from . import products, members, orders, inquiries

# --- product re-exports (legacy flat API) ---
LIST_FILTER_KEYS = products.LIST_FILTER_KEYS
LIST_COLUMN_KEYS = products.LIST_COLUMN_KEYS
DEFAULT_LIST_COLUMNS = products.DEFAULT_LIST_COLUMNS
normalize_columns = products.normalize_columns
normalize_filters = products.normalize_filters
product_list_sql = products.product_list_sql
product_list_path = products.product_list_path
_apply_filters_rows = products.apply_filters_rows
local_product_sql = products.local_product_sql
list_products = products.list_products
_resolve_product_id = products.resolve_product_id

# --- member / order / inquiry ---
MEMBER_COLUMNS = members.COLUMNS
ORDER_COLUMNS = orders.COLUMNS
INQUIRY_COLUMNS = inquiries.COLUMNS
list_members = members.list_members
list_orders = orders.list_orders
get_order = orders.get_order
list_inquiries = inquiries.list_inquiries
get_inquiry = inquiries.get_inquiry
# 도메인별 filter/columns 정규화는 adapter.members|orders|inquiries.normalize_* 사용
# 상품은 패키지 루트 normalize_* 가 기본 (하위 호환)

_DOMAINS = (products, members, orders, inquiries)


def execute_tool(tool, args):
    """Dispatch write/read tools to the owning domain adapter."""
    args = args or {}
    for domain in _DOMAINS:
        if tool in getattr(domain, "TOOLS", ()):
            return domain.execute(tool, args)
    return {"ok": True, "simulated": True, "tool": tool}


__all__ = [
    "BASE",
    "AdapterError",
    "call",
    "_call",
    "products",
    "members",
    "orders",
    "inquiries",
    "LIST_FILTER_KEYS",
    "LIST_COLUMN_KEYS",
    "DEFAULT_LIST_COLUMNS",
    "MEMBER_COLUMNS",
    "ORDER_COLUMNS",
    "INQUIRY_COLUMNS",
    "normalize_columns",
    "normalize_filters",
    "product_list_sql",
    "product_list_path",
    "local_product_sql",
    "list_products",
    "list_members",
    "list_orders",
    "get_order",
    "list_inquiries",
    "get_inquiry",
    "execute_tool",
]
