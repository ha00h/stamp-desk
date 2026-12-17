"""Agent-tab router for shop operations (not customer inquiry pipeline).

Branches:
  read  — list/inventory: answer immediately, no approval
  write — register/update/stock/hide: approval card then adapter
  ask   — missing slots: clarify and wait for next turn
"""
import re
from . import service
from .db import uid, now
from .llm import chat_json
from .seed import TENANT

READ_INTENTS = ("list_products", "inventory")
WRITE_INTENTS = ("register_product", "update_product", "adjust_stock", "hide_product")
ALL_INTENTS = READ_INTENTS + WRITE_INTENTS + ("unknown",)

INTENT_SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": list(ALL_INTENTS)},
        "name": {"type": "string"},
        "price": {"type": "integer"},
        "stock": {"type": "integer"},
        "delta": {"type": "integer"},
        "category": {"type": "string"},
        "description": {"type": "string"},
    },
    "required": ["intent", "name", "price", "stock", "delta", "category", "description"],
    "additionalProperties": False,
}

SYSTEM = (
    "너는 쇼핑몰 운영 에이전트다. 고객 상담이 아니라 판매자 운영 요청만 다룬다. "
    "intent만 골라라. "
    "상품 목록·리스트·전체 상품 조회=list_products, "
    "재고 현황·품절·부족 재고=inventory, "
    "신규 등록=register_product, 가격·설명·사진 수정=update_product, "
    "재고 증감=adjust_stock, 비공개=hide_product, "
    "판단 불가면 unknown. "
    "카테고리는 가족·전략·협력·모험·경영 중 하나. "
    "상품명은 요청에 적힌 이름 그대로. 없는 숫자는 0, 없는 문자열은 빈 문자열. "
    "조회(list_products/inventory)는 상품명이 필요 없다."
)


def _rule_intent(text: str):
    """Fast keyword branch before LLM. Returns intent or None."""
    t = text.strip()
    if any(k in t for k in ("승인 대기", "담당자 확인")):
        return None  # inbox stays on frontend
    if any(k in t for k in ("리스트", "목록", "전체 상품", "상품 보여", "상품 가져와", "뭐 있어", "상품 현황")):
        return "list_products"
    if any(k in t for k in ("재고 현황", "품절", "재고 부족", "인벤토리", "재고 리스트", "재고 알려")):
        return "inventory"
    if any(k in t for k in ("비공개", "숨겨", "내려")) and any(k in t for k in ("상품", "게임")):
        return "hide_product"
    if any(k in t for k in ("등록", "올려", "추가", "신상")):
        return "register_product"
    if any(k in t for k in ("입고", "출고", "재고 +", "재고+", "재고 -", "재고-")) or (
        "재고" in t and any(c.isdigit() for c in t) and not any(k in t for k in ("현황", "리스트", "목록"))
    ):
        return "adjust_stock"
    if any(k in t for k in ("수정", "가격", "설명 바꿔", "사진 바꿔")):
        return "update_product"
    return None


def _clarify(intent: str, text: str) -> str:
    if intent == "register_product":
        return "등록할 상품명·가격·재고를 이어서 알려주세요. 예: 윙스팬 55000원 재고 10개"
    if intent == "adjust_stock":
        return "어느 상품 재고를 얼마나 바꿀지 알려주세요. 예: 캐스캐디아 재고 +5"
    if intent == "update_product":
        return "어떤 상품을 어떻게 수정할지 알려주세요. 예: 아크 노바 가격 79000원으로"
    if intent == "hide_product":
        return "비공개로 돌릴 상품명을 알려주세요. 예: 아크 노바 비공개로 해줘"
    if len(text.strip()) <= 4:
        return "무엇을 도와드릴까요? 상품 리스트, 재고 현황, 등록, 재고 조정 등을 말씀해 주세요."
    return (
        "쇼핑몰 운영으로 이해했어요. 예: '상품 리스트 가져와', "
        "'윙스팬 55000원 재고 10개로 등록해줘', '캐스캐디아 재고 +5'"
    )


def _product_row(p):
    return {
        "id": p["id"],
        "name": p["name"],
        "price": p["price"],
        "stock": p["stock"],
        "category": p["category"],
    }


def _do_read(db, intent: str):
    rows = db.all("SELECT * FROM product ORDER BY name")
    products = [_product_row(r) for r in rows]
    if intent == "inventory":
        low = [p for p in products if p["stock"] <= 5]
        out = [p for p in products if p["stock"] == 0]
        msg = (
            f"재고 현황입니다. 전체 {len(products)}개 · "
            f"부족 {len(low)}개 · 품절 {len(out)}개."
        )
        return {
            "ok": True,
            "mode": "read",
            "intent": intent,
            "message": msg,
            "products": products,
            "low_stock": low,
            "out_of_stock": out,
            "trace": {"branch": "agent-read", "intent": intent, "source": "db"},
        }
    msg = f"상품 {len(products)}개를 가져왔습니다."
    return {
        "ok": True,
        "mode": "read",
        "intent": intent,
        "message": msg,
        "products": products,
        "trace": {"branch": "agent-read", "intent": intent, "source": "db"},
    }


def _rule_slots(text: str) -> dict:
    """Pull name/price/stock/delta from common Korean ops phrases."""
    out = {"name": "", "price": 0, "stock": 0, "delta": 0, "category": "", "description": ""}
    price = re.search(r"(\d[\d,]*)\s*원", text)
    stock = re.search(r"재고\s*(\d+)\s*개?", text)
    delta = re.search(r"재고\s*([+-]?\d+)", text)
    if price:
        out["price"] = int(price.group(1).replace(",", ""))
    if stock:
        out["stock"] = int(stock.group(1))
    if delta and not stock:
        out["delta"] = int(delta.group(1))
    elif delta and ("+" in delta.group(0) or delta.group(1).startswith("-")):
        out["delta"] = int(delta.group(1))
    # name: leading token before price/stock keywords
    name_m = re.match(
        r"^\s*(.+?)(?:\s+\d|\s*원|\s*재고|\s*등록|\s*비공개|\s*로\s)",
        text,
    )
    if name_m:
        name = name_m.group(1).strip()
        for noise in ("을", "를", "이", "가", "은", "는"):
            if name.endswith(noise) and len(name) > 1:
                name = name[:-1]
        out["name"] = name
    for cat in ("가족", "전략", "협력", "모험", "경영"):
        if cat in text:
            out["category"] = cat
            break
    return out


def _extract(text: str):
    ruled = _rule_intent(text)
    slots = _rule_slots(text)
    # Read intents: never wait on LLM — shop DB lookup only
    if ruled in READ_INTENTS:
        return ruled, slots, "rule"
    # Write: if rule already decided, use utterance slots (complete or ask) — skip LLM
    if ruled in WRITE_INTENTS:
        return ruled, slots, "rule"

    out = chat_json(SYSTEM, text, INTENT_SCHEMA)
    if out and out.get("intent") in ALL_INTENTS:
        intent = out["intent"]
        if ruled in WRITE_INTENTS:
            intent = ruled
        merged = {**slots}
        for k, v in out.items():
            if v not in ("", 0, None):
                merged[k] = v
        if slots.get("name") and not out.get("name"):
            merged["name"] = slots["name"]
        source = "rule+llm" if ruled else "llm"
        return intent, merged, source
    if ruled:
        return ruled, slots, "rule"
    return "unknown", slots, "fallback"


def _write_args(intent: str, out: dict, image_url: str):
    name = (out.get("name") or "").strip()
    args = {"name": name, "product_name": name}
    if intent == "register_product":
        args.update(
            price=int(out.get("price") or 0),
            stock=int(out.get("stock") or 10),
            image_url=image_url or "",
            category=out.get("category") or "가족",
            description=out.get("description") or "",
        )
    elif intent == "update_product":
        if out.get("price"):
            args["price"] = int(out["price"])
        if out.get("description"):
            args["description"] = out["description"]
        if image_url:
            args["image_url"] = image_url
    elif intent == "adjust_stock":
        args["delta"] = int(out.get("delta") or 0)
    return args


def _needs_slots(intent: str, args: dict) -> bool:
    if intent not in WRITE_INTENTS:
        return False
    if not args.get("name"):
        return True
    if intent == "register_product" and not args.get("price"):
        return True
    if intent == "adjust_stock" and not args.get("delta"):
        return True
    return False


def _do_write(db, text: str, intent: str, args: dict, source: str):
    iid = uid()
    db.execute(
        "INSERT INTO inquiry VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (iid, TENANT, "operator", "operator", text, "ops", None,
         "received", None, now(), now()),
    )
    doc = db.one("SELECT id FROM document LIMIT 1")
    plan = service.create_plan(
        db,
        iid,
        f"{args['name']} {intent} 처리안을 만들었습니다.",
        [{"tool": intent, "args": args}],
        [doc["id"]] if doc else [],
        model="operator-agent",
    )
    return {
        "ok": True,
        "mode": "write",
        "intent": intent,
        "tool": intent,
        "args": args,
        "plan_id": plan["id"],
        "risk_level": plan["risk_level"],
        "message": "승인 직전 처리안을 만들었습니다.",
        "trace": {"branch": "agent-write", "intent": intent, "source": source},
    }


def handle(db, text: str, image_url: str = ""):
    """Route one agent utterance. Never enters customer classify/RAG pipeline."""
    intent, out, source = _extract(text)

    if intent in READ_INTENTS:
        result = _do_read(db, intent)
        result["trace"]["source"] = source if source != "fallback" else "rule"
        return result

    if intent in WRITE_INTENTS:
        args = _write_args(intent, out, image_url)
        if _needs_slots(intent, args):
            return {
                "ok": False,
                "mode": "ask",
                "intent": intent,
                "message": _clarify(intent, text),
                "trace": {"branch": "agent-ask", "intent": intent, "source": source},
            }
        return _do_write(db, text, intent, args, source)

    return {
        "ok": False,
        "mode": "ask",
        "intent": "unknown",
        "message": _clarify("unknown", text),
        "trace": {"branch": "agent-ask", "intent": "unknown", "source": source},
    }
