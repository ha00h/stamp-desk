"""Agent-tab router for shop operations (not customer inquiry pipeline).

Branches:
  read  — list/inventory/check_stock: answer immediately, no approval
  write — register/update/stock/hide: approval card then adapter
  ask   — missing slots: clarify and wait for next turn
"""
import re
from typing import Optional
from . import adapter, service
from .db import uid, now
from .llm import chat_json
from .seed import TENANT

READ_INTENTS = ("list_products", "inventory", "check_stock")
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
    "전체 재고 현황·품절·부족 재고=inventory, "
    "특정 상품 재고 확인=check_stock, "
    "신규 등록=register_product, 가격·설명·사진 수정=update_product, "
    "재고 증감=adjust_stock, 비공개=hide_product, "
    "판단 불가면 unknown. "
    "카테고리는 가족·전략·협력·모험·경영 중 하나. "
    "상품명은 요청에 적힌 이름 그대로. 없는 숫자는 0, 없는 문자열은 빈 문자열. "
    "조회(list_products/inventory)는 상품명이 필요 없다. check_stock·변경은 상품명이 필요하다."
)

NOISE_NAMES = {
    "새로운", "상품", "신규", "신상", "이거", "저거", "그거", "게임", "이름", "가격", "재고",
}


def _catalog_from_adapter():
    """Shop live catalog. Returns (rows, source) or raises."""
    rows = []
    for p in adapter.list_products():
        rows.append({
            "id": p.get("id"),
            "name": p.get("name") or "",
            "price": int(p.get("price") or 0),
            "stock": int(p.get("stock") or 0),
            "category": p.get("category") or "",
        })
    rows.sort(key=lambda r: len(r["name"]), reverse=True)
    return rows


def _known_products(db):
    """Prefer 한판 즐겨봐 adapter catalog; fall back to local seed DB."""
    try:
        rows = _catalog_from_adapter()
        if rows:
            return rows
    except adapter.AdapterError:
        pass
    return db.all("SELECT id, name, price, stock, category FROM product ORDER BY length(name) DESC")


def _catalog_source(db):
    try:
        rows = _catalog_from_adapter()
        if rows:
            return rows, "adapter"
    except adapter.AdapterError:
        pass
    return (
        db.all("SELECT id, name, price, stock, category FROM product ORDER BY length(name) DESC"),
        "db",
    )


def _is_name_char(ch: str) -> bool:
    return ch.isalnum() or ("가" <= ch <= "힣")


def _name_in_text(name: str, text: str) -> bool:
    """True if name appears as its own token (윙스 ⊄ 윙스팬)."""
    if not name:
        return False
    start = 0
    while True:
        idx = text.find(name, start)
        if idx < 0:
            return False
        end = idx + len(name)
        left_ok = idx == 0 or not _is_name_char(text[idx - 1])
        right_ok = end >= len(text) or not _is_name_char(text[end])
        if left_ok and right_ok:
            return True
        start = idx + 1


def _match_product_name(text: str, products) -> str:
    for p in products:
        if _name_in_text(p["name"], text):
            return p["name"]
    # partial: "브라스" → "브라스: 버밍엄"
    for p in products:
        head = p["name"].split(":")[0].split("(")[0].strip()
        if len(head) >= 2 and _name_in_text(head, text):
            return p["name"]
    return ""


def _rule_intent(text: str, products) -> Optional[str]:
    """Fast keyword branch before LLM. Returns intent or None."""
    t = text.strip()
    if any(k in t for k in ("승인 대기", "담당자 확인")):
        return None
    if any(k in t for k in ("리스트", "목록", "전체 상품", "상품 보여", "상품 가져와", "상품 현황")):
        return "list_products"
    if any(k in t for k in ("재고 현황", "재고 리스트", "인벤토리", "재고 알려", "재고 보여")):
        return "inventory"
    if "품절" in t and not _match_product_name(t, products):
        return "inventory"
    if any(k in t for k in ("비공개", "숨겨")):
        return "hide_product"
    if any(k in t for k in ("등록", "올려줘", "올려 줘", "신상")):
        return "register_product"
    # "추가" alone is ambiguous; treat as register only with 상품/등록 context
    if "추가" in t and any(k in t for k in ("상품", "등록", "신상")):
        return "register_product"
    if any(k in t for k in ("입고", "출고", "더 넣", "더넣", "빼줘", "줄여", "늘려", "올려줘", "올려 줘")):
        return "adjust_stock"
    if re.search(r"재고\s*[+-]?\d+", t) and _match_product_name(t, products):
        return "adjust_stock"
    if re.search(r"재고\s*[+-]\d+", t):
        return "adjust_stock"
    # specific product stock question (ops read)
    if "재고" in t and _match_product_name(t, products) and any(
        k in t for k in ("있어", "있나", "얼마", "몇", "확인", "조회", "어때", "?")
    ):
        return "check_stock"
    if any(k in t for k in ("수정", "설명 바꿔", "사진 바꿔")) or (
        "가격" in t and ("원" in t or re.search(r"\d", t))
    ):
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
    if intent == "check_stock":
        return "재고를 확인할 상품명을 알려주세요. 예: 브라스 재고 있어?"
    if len(text.strip()) <= 4:
        return "무엇을 도와드릴까요? 상품 리스트, 재고 현황, 등록, 재고 조정 등을 말씀해 주세요."
    return (
        "쇼핑몰 운영으로 이해했어요. 예: '상품 리스트 가져와', "
        "'윙스팬 55000원 재고 10개로 등록해줘', '캐스캐디아 재고 +5'"
    )


def _product_row(p, fields=("id", "name", "price", "stock", "category")):
    return {k: p[k] for k in fields}


def _do_read(db, intent: str, name: str = ""):
    rows, src = _catalog_source(db)
    # stable display order by name
    rows = sorted(rows, key=lambda r: r["name"])
    if intent == "check_stock":
        products = [_product_row(r) for r in rows]
        hit = next((p for p in products if p["name"] == name), None)
        if not hit:
            return {
                "ok": False,
                "mode": "ask",
                "intent": intent,
                "message": f"'{name}' 상품을 찾지 못했습니다. 상품명을 확인해 주세요.",
                "trace": {"branch": "agent-ask", "intent": intent, "source": src},
            }
        msg = f"{hit['name']} 재고는 {hit['stock']}개입니다. 가격 {hit['price']:,}원."
        return {
            "ok": True,
            "mode": "read",
            "intent": intent,
            "message": msg,
            "products": [hit],
            "catalog_source": src,
            "trace": {"branch": "agent-read", "intent": intent, "source": src},
        }
    if intent == "inventory":
        products = [_product_row(r) for r in rows]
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
            "catalog_source": src,
            "trace": {"branch": "agent-read", "intent": intent, "source": src},
        }
    products = [_product_row(r) for r in rows]
    msg = f"상품 {len(products)}개를 가져왔습니다."
    return {
        "ok": True,
        "mode": "read",
        "intent": intent,
        "message": msg,
        "products": products,
        "catalog_source": src,
        "trace": {"branch": "agent-read", "intent": intent, "source": src},
    }


def _find_product(db, name: str):
    products = _known_products(db)
    hit_name = _match_product_name(name, products) or name
    return next((p for p in products if p["name"] == hit_name), None)


def _build_changes(db, intent: str, args: dict):
    """Only the fields the request actually touches — before → after."""
    name = args.get("name") or ""
    current = _find_product(db, name)
    changes = []

    def add(field, label, before, after):
        changes.append({"field": field, "label": label, "before": before, "after": after})

    if intent == "register_product":
        add("name", "상품명", None, args.get("name"))
        add("price", "가격", None, args.get("price"))
        add("stock", "재고", None, args.get("stock"))
        if args.get("category"):
            add("category", "카테고리", None, args.get("category"))
        if args.get("description"):
            add("description", "설명", None, args.get("description"))
        return {"product": args.get("name"), "action": "신규 등록", "changes": changes}

    if not current and intent != "register_product":
        return {
            "product": name,
            "action": intent,
            "changes": [],
            "warning": f"기존 상품 '{name}'을(를) 찾지 못했습니다. 승인 시 어댑터에서 실패할 수 있습니다.",
        }

    if intent == "update_product":
        if "price" in args:
            add("price", "가격", current["price"], args["price"])
        if "description" in args:
            add("description", "설명", "(기존)", args["description"])
        if "image_url" in args:
            add("image_url", "이미지", "(기존)", args["image_url"])
        return {"product": current["name"], "action": "상품 수정", "changes": changes}

    if intent == "adjust_stock":
        before = current["stock"]
        after = max(0, before + int(args.get("delta") or 0))
        add("stock", "재고", before, after)
        add("delta", "증감", None, args.get("delta"))
        return {"product": current["name"], "action": "재고 조정", "changes": changes}

    if intent == "hide_product":
        add("visibility", "노출", "공개", "비공개")
        return {"product": current["name"], "action": "비공개 전환", "changes": changes}

    return {"product": name, "action": intent, "changes": changes}


def _rule_slots(text: str, products) -> dict:
    """Pull name/price/stock/delta from common Korean ops phrases."""
    out = {"name": "", "price": 0, "stock": 0, "delta": 0, "category": "", "description": ""}

    known = _match_product_name(text, products)
    if known:
        out["name"] = known

    # explicit "이름 X" / "상품명 X"
    named = re.search(r"(?:이름|상품명)\s*([가-힣A-Za-z0-9:·\- ]+?)(?:\s+가격|\s+재고|$)", text)
    if named and not out["name"]:
        out["name"] = named.group(1).strip()

    price = re.search(r"(?:가격\s*)?(\d[\d,]*)\s*원", text) or re.search(r"가격\s*(\d[\d,]*)", text)
    if price:
        out["price"] = int(price.group(1).replace(",", ""))

    # stock absolute: 재고 10개 / 재고 3
    stock = re.search(r"재고\s*(\d+)\s*개?", text)
    # delta: 재고 +5 / 5개 더 / 2개 늘려 / 3개 줄여·빼
    # (더|늘|올 단독 검색은 '스플렌더' 같은 상품명에 오탐하므로 숫자+조사 패턴만 씀)
    delta_m = re.search(r"재고\s*([+-]\d+)", text)
    more = re.search(r"(\d+)\s*개?\s*(?:더|늘려|늘|올려)", text)
    less = re.search(r"(\d+)\s*개?\s*(?:빼|줄여|줄|내려)", text)
    if delta_m:
        out["delta"] = int(delta_m.group(1))
    elif more:
        out["delta"] = int(more.group(1))
    elif less:
        out["delta"] = -int(less.group(1))
    elif stock:
        out["stock"] = int(stock.group(1))

    if not out["name"]:
        name_m = re.match(
            r"^\s*(.+?)(?:\s+\d|\s*원|\s*가격|\s*재고|\s*등록|\s*비공개|\s*로\s)",
            text,
        )
        if name_m:
            name = name_m.group(1).strip()
            for noise in ("을", "를", "이", "가", "은", "는", "의"):
                if name.endswith(noise) and len(name) > 1:
                    name = name[:-1]
            # strip trailing intent words stuck to name
            name = re.sub(r"(가격|재고|등록|수정|비공개)$", "", name).strip()
            if name and name not in NOISE_NAMES and not name.startswith("새로운"):
                out["name"] = name

    for cat in ("가족", "전략", "협력", "모험", "경영"):
        if cat in text:
            out["category"] = cat
            break
    return out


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
    if intent == "check_stock":
        return not bool(args.get("name"))
    if intent not in WRITE_INTENTS:
        return False
    if not args.get("name"):
        return True
    if intent == "register_product" and not args.get("price"):
        return True
    if intent == "adjust_stock" and not args.get("delta"):
        return True
    if intent == "update_product" and not any(k in args for k in ("price", "description", "image_url")):
        return True
    return False


def _slot_summary(slots: dict) -> str:
    parts = []
    if slots.get("name"):
        parts.append(f"name={slots['name']}")
    if slots.get("price"):
        parts.append(f"price={slots['price']}")
    if slots.get("stock"):
        parts.append(f"stock={slots['stock']}")
    if slots.get("delta"):
        parts.append(f"delta={slots['delta']}")
    if slots.get("category"):
        parts.append(f"category={slots['category']}")
    return ", ".join(parts) if parts else "(비어 있음)"


def _extract(db, text: str):
    """Returns intent, slots, source, think steps."""
    think = [f"입력: {text}"]
    products, catalog_src = _catalog_source(db)
    think.append(
        f"{'어댑터' if catalog_src == 'adapter' else '로컬 DB'} 상품 {len(products)}개 로드"
    )

    ruled = _rule_intent(text, products)
    slots = _rule_slots(text, products)
    think.append(
        f"규칙 분류: {ruled or '없음'} · 슬롯 {_slot_summary(slots)}"
    )

    # Clear read list/inventory: no LLM
    if ruled in ("list_products", "inventory"):
        think.append("조회 인텐트 → LLM 생략, 즉시 읽기 분기")
        return ruled, slots, "rule", think

    # Complete rule path (slots enough): skip LLM
    if ruled in WRITE_INTENTS or ruled == "check_stock":
        args = _write_args(ruled, slots, "") if ruled in WRITE_INTENTS else {"name": slots.get("name", "")}
        if not _needs_slots(ruled, args):
            think.append(f"슬롯 충분 → LLM 생략, {ruled} 확정")
            return ruled, slots, "rule", think
        think.append(f"규칙 인텐트={ruled} 이지만 슬롯 부족 → LLM 보완 시도")

    elif ruled is None:
        think.append("규칙 미매칭 → LLM 분류 시도")

    out = chat_json(SYSTEM, text, INTENT_SCHEMA)
    if out and out.get("intent") in ALL_INTENTS:
        think.append(
            f"LLM 결과: intent={out.get('intent')} · "
            f"name={out.get('name') or '-'} · price={out.get('price') or 0} · "
            f"stock={out.get('stock') or 0} · delta={out.get('delta') or 0}"
        )
        intent = ruled if ruled else out["intent"]
        if ruled:
            think.append(f"최종 인텐트는 규칙 우선: {intent}")
        merged = {**slots}
        for k, v in out.items():
            if v not in ("", 0, None):
                if k == "name" and slots.get("name"):
                    think.append(f"LLM name 무시(규칙/DB name 유지): {slots['name']}")
                    continue
                merged[k] = v
        if not merged.get("name") and slots.get("name"):
            merged["name"] = slots["name"]
        if merged.get("name"):
            hit = _match_product_name(merged["name"], products) or _match_product_name(text, products)
            if hit and hit != merged.get("name"):
                think.append(f"상품명 DB 매칭: {merged.get('name')} → {hit}")
                merged["name"] = hit
            elif hit:
                merged["name"] = hit
        think.append(f"병합 슬롯: {_slot_summary(merged)}")
        source = "rule+llm" if ruled else "llm"
        return intent, merged, source, think

    think.append("LLM 응답 없음/실패")
    if ruled:
        think.append(f"규칙 인텐트로 진행: {ruled}")
        return ruled, slots, "rule", think
    think.append("unknown으로 분류")
    return "unknown", slots, "fallback", think


def _with_meta(result: dict, source: str, think: list, branch: str, intent: str, decision: str):
    steps = list(think)
    steps.append(f"결정: {decision}")
    result["think"] = steps
    result["trace"] = {
        "branch": branch,
        "intent": intent,
        "source": source,
        "decision": decision,
    }
    return result


def _do_write(db, text: str, intent: str, args: dict, source: str, think: list):
    iid = uid()
    db.execute(
        "INSERT INTO inquiry VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (iid, TENANT, "operator", "operator", text, "ops", None,
         "received", None, now(), now()),
    )
    doc = db.one("SELECT id FROM document LIMIT 1")
    diff = _build_changes(db, intent, args)
    think.append(
        "변경 미리보기: "
        + (", ".join(
            f"{c['label']} {c['before']}→{c['after']}" for c in diff.get("changes", [])
        ) or "(없음)")
    )
    plan = service.create_plan(
        db,
        iid,
        f"{args['name']} {intent} 처리안을 만들었습니다.",
        [{"tool": intent, "args": args}],
        [doc["id"]] if doc else [],
        model="operator-agent",
    )
    return _with_meta(
        {
            "ok": True,
            "mode": "write",
            "intent": intent,
            "tool": intent,
            "args": args,
            "plan_id": plan["id"],
            "risk_level": plan["risk_level"],
            "message": "요청한 항목의 변경안입니다. 승인하면 반영됩니다.",
            "diff": diff,
        },
        source,
        think,
        "agent-write",
        intent,
        f"write/{intent} → 승인 대기 (risk={plan['risk_level']})",
    )


def handle(db, text: str, image_url: str = ""):
    """Route one agent utterance. Never enters customer classify/RAG pipeline."""
    intent, out, source, think = _extract(db, text)

    if intent in READ_INTENTS:
        if intent == "check_stock":
            name = (out.get("name") or "").strip()
            if not name:
                return _with_meta(
                    {
                        "ok": False,
                        "mode": "ask",
                        "intent": intent,
                        "message": _clarify(intent, text),
                    },
                    source,
                    think,
                    "agent-ask",
                    intent,
                    "ask — check_stock에 상품명 필요",
                )
            result = _do_read(db, intent, name)
            cat = result.get("catalog_source") or "db"
            return _with_meta(
                result,
                source,
                think,
                result.get("trace", {}).get("branch", "agent-read"),
                intent,
                (
                    f"read/check_stock — {cat} 즉시 응답"
                    if result.get("ok")
                    else "ask — 상품 미발견"
                ),
            )
        result = _do_read(db, intent)
        cat = result.get("catalog_source") or "db"
        return _with_meta(
            result,
            source if source != "fallback" else "rule",
            think,
            "agent-read",
            intent,
            f"read/{intent} — {cat}에서 승인 없이 즉시 응답",
        )

    if intent in WRITE_INTENTS:
        args = _write_args(intent, out, image_url)
        think.append(f"쓰기 인자: {_slot_summary(args)}")
        if _needs_slots(intent, args):
            return _with_meta(
                {
                    "ok": False,
                    "mode": "ask",
                    "intent": intent,
                    "message": _clarify(intent, text),
                },
                source,
                think,
                "agent-ask",
                intent,
                f"ask — {intent} 슬롯 부족",
            )
        return _do_write(db, text, intent, args, source, think)

    return _with_meta(
        {
            "ok": False,
            "mode": "ask",
            "intent": "unknown",
            "message": _clarify("unknown", text),
        },
        source,
        think,
        "agent-ask",
        "unknown",
        "ask — 운영 인텐트 불명",
    )
