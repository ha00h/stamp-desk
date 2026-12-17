"""Shop adapter client. Agent tools execute through the shop's adapter API,
never by touching the shop DB directly. Default target: 한판 즐겨봐."""
import json, os, urllib.request, urllib.error

BASE = os.environ.get("SHOP_ADAPTER_URL", "https://shop.hyeheaglab.com").rstrip("/")

class AdapterError(Exception): pass

def _call(method, path, body=None):
    req = urllib.request.Request(BASE + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json", "User-Agent": "StampDesk-Adapter/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise AdapterError(f"adapter {method} {path} -> {e.code}")
    except Exception as e:
        raise AdapterError(f"adapter unreachable: {e}")

def list_products():
    """Live shop catalog via GET /adapter/products."""
    rows = _call("GET", "/adapter/products")
    if not isinstance(rows, list):
        raise AdapterError("adapter products: expected list")
    return rows

def _resolve_product_id(args):
    pid = args.get("product_id") or args.get("pid") or args.get("id")
    if pid: return pid
    name = args.get("product_name") or args.get("name")
    if name:
        for p in list_products():
            if p["name"] == name: return p["id"]
        raise AdapterError(f"product not found: {name}")
    raise AdapterError("product_id or product_name required")

def execute_tool(tool, args):
    """Run one allowed tool through the adapter. Returns adapter response.
    Tools without an adapter endpoint yet return a simulated marker."""
    args = args or {}
    if tool == "adjust_stock":
        pid = _resolve_product_id(args)
        return _call("POST", f"/adapter/stock/{pid}/adjust", {"delta": int(args.get("delta", 0))})
    if tool == "register_product":
        body = {"name": args["name"], "price": int(args["price"]),
                "stock": int(args.get("stock", 0)),
                "category": args.get("category", "가족"),
                "description": args.get("description", ""), "image_url": args.get("image_url", "")}
        return _call("POST", "/adapter/products", body)
    if tool == "hide_product":
        pid = _resolve_product_id(args)
        return _call("POST", f"/adapter/products/{pid}/hide", {})
    if tool == "update_product":
        pid = _resolve_product_id(args)
        body = {k: args[k] for k in ("name","price","stock","category","description","image_url") if k in args}
        return _call("PATCH", f"/adapter/products/{pid}", body)
    if tool == "check_stock":
        pid = _resolve_product_id(args)
        return _call("GET", f"/adapter/stock/{pid}")
    return {"ok": True, "simulated": True, "tool": tool}
