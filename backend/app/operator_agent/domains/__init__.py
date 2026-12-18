"""Domain handlers for operator agent (product / member / order / inquiry)."""
from . import product, member, order, inquiry

DOMAIN_READ_HANDLERS = {
    "list_members": member.read_list,
    "list_orders": order.read_list,
    "get_order": order.read_one,
    "list_inquiries": inquiry.read_list,
    "get_inquiry": inquiry.read_one,
}

PRODUCT_READ_INTENTS = product.READ_INTENTS
DOMAIN_READ_INTENTS = (
    *member.READ_INTENTS,
    *order.READ_INTENTS,
    *inquiry.READ_INTENTS,
)

__all__ = [
    "product",
    "member",
    "order",
    "inquiry",
    "DOMAIN_READ_HANDLERS",
    "PRODUCT_READ_INTENTS",
    "DOMAIN_READ_INTENTS",
]
