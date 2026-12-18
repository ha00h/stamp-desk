"""Product domain — intents only; heavy read/write stay in agent.py for now."""

READ_INTENTS = ("list_products", "inventory", "check_stock")
WRITE_INTENTS = (
    "register_product",
    "update_product",
    "adjust_stock",
    "hide_product",
    "delete_product",
)
