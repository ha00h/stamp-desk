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
        "min_price": {"type": "integer"},
        "max_price": {"type": "integer"},
    },
    "required": [
        "intent", "name", "price", "stock", "delta", "category", "description",
        "min_price", "max_price",
    ],
    "additionalProperties": False,
}

SYSTEM = (
    "너는 쇼핑몰 운영 에이전트다. 고객 상담이 아니라 판매자 운영 요청만 다룬다. "
    "intent를 고르고, 필드 의미를 엄격히 지켜라.\n"
    "intent:\n"
    "- list_products: 상품 목록/리스트/보여줘/필터 조회(가격 이상·이하·비싼·싼 포함)\n"
    "- inventory: 전체 재고 현황·품절·부족\n"
    "- check_stock: 특정 상품 재고 확인\n"
    "- register_product: 신규 등록\n"
    "- update_product: 기존 상품의 가격·설명·사진·이름 수정\n"
    "- adjust_stock: 재고 증감\n"
    "- hide_product: 비공개\n"
    "- unknown: 판단 불가\n"
    "필드 규칙:\n"
    "- name: 실제 상품명만. 문장 전체·숫자만·'50000원 보다…' 같은 요청문은 절대 name에 넣지 마라. 없으면 빈 문자열.\n"
    "- price/stock: 등록·수정에서 설정할 값만. 조회 필터에 쓰지 마라.\n"
    "- min_price/max_price: 목록 필터용. "
    "'N원 이상/보다 비싼/초과'→min_price=N, 'N원 이하/보다 싼/미만'→max_price=N. "
    "필터 없으면 0.\n"
    "- category: 사용자가 명시한 가족·전략·협력·모험·경영만. 추측하지 말고 없으면 빈 문자열.\n"
    "- delta: 재고 증감만. 없으면 0.\n"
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


# 붙여 쓰는 조사 — "윙스를" / "윙스팬으로" 를 상품명 경계로 인정
_JOSA = (
    "으로", "로서", "로써", "에서", "부터", "까지",
    "을", "를", "이", "가", "은", "는", "의", "과", "와", "도", "만", "에", "로",
)


def _josa_len_at(text: str, pos: int) -> int:
    if pos >= len(text):
        return 0
    rest = text[pos:]
    for j in _JOSA:
        if rest.startswith(j):
            return len(j)
    return 0


def _name_in_text(name: str, text: str) -> bool:
    """True if name appears as its own token (윙스 ⊄ 윙스팬, 윙스를 ✓)."""
    if not name:
        return False
    start = 0
    while True:
        idx = text.find(name, start)
        if idx < 0:
            return False
        end = idx + len(name)
        left_ok = idx == 0 or not _is_name_char(text[idx - 1])
        if end >= len(text) or not _is_name_char(text[end]):
            right_ok = True
        elif _josa_len_at(text, end):
            # 조사로 이름 토큰 종료 (윙스를 / 윙스팬으로고쳐)
            right_ok = True
        else:
            right_ok = False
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
    # 가격 필터 조회: "50000원 보다 비싼 상품만 보여줘"
    if re.search(r"\d[\d,]*\s*원", t) and any(
        k in t for k in ("이상", "이하", "보다 비", "보다 싼", "초과", "미만", "비싼", "싼 ")
    ) and any(k in t for k in ("보여", "상품", "리스트", "목록", "조회", "필터")):
        return "list_products"
    if any(k in t for k in ("리스트", "목록", "전체 상품", "상품 보여", "상품 가져와", "상품 현황", "만 보여")):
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
    if (("이름" in t or "상품명" in t) and any(k in t for k in ("고쳐", "바꿔", "변경", "틀렸"))) or any(
        k in t for k in ("수정", "설명 바꿔", "사진 바꿔")
    ) or ("가격" in t and ("원" in t or re.search(r"\d", t))):
        return "update_product"
    return None


_SLOT_LABELS = {
    "name": "상품명",
    "price": "가격",
    "stock": "재고 수량",
    "delta": "증감 수량",
    "update_fields": "수정 내용(가격·설명·이름 등)",
}


def _clean_product_name(name: str) -> str:
    name = (name or "").strip()
    name = re.sub(r"^(은|는|이|가)\s+", "", name)
    name = re.sub(r"(?:이야|예요|에요|입니다|인데요|인데|임|야)$", "", name).strip()
    name = re.sub(r"^(상품\s*)+", "", name).strip()
    if name in NOISE_NAMES:
        return ""
    return name


def _looks_like_price_token(s: str) -> bool:
    s = (s or "").strip()
    return bool(re.fullmatch(r"\d[\d,]*\s*원?", s))


def _is_rename_candidate(left: str, right: str) -> bool:
    """가격을 20000원으로 변경 — rename 아님. 윙스를 윙스팬으로 고쳐 — rename."""
    if not right or _looks_like_price_token(right):
        return False
    if "가격" in left or "재고" in left or "설명" in left:
        return False
    if _looks_like_price_token(left):
        return False
    return True


def _missing_slot_keys(intent: str, args: dict) -> list:
    missing = []
    if intent == "check_stock":
        if not (args.get("name") or args.get("product_name")):
            missing.append("name")
        return missing
    if intent == "register_product":
        if not (args.get("name") or "").strip():
            missing.append("name")
        if not args.get("price"):
            missing.append("price")
        if "stock" not in args or args.get("stock") is None:
            missing.append("stock")
        return missing
    if intent == "adjust_stock":
        if not (args.get("product_name") or args.get("name")):
            missing.append("name")
        if not args.get("delta"):
            missing.append("delta")
        return missing
    if intent == "hide_product":
        if not (args.get("product_name") or args.get("name")):
            missing.append("name")
        return missing
    if intent == "update_product":
        if not (args.get("product_name") or "").strip():
            missing.append("name")
        renamed = bool(
            args.get("name")
            and args.get("product_name")
            and args["name"] != args["product_name"]
        )
        if not renamed and not any(k in args for k in ("price", "description", "image_url")):
            missing.append("update_fields")
        return missing
    return missing


def _clarify(intent: str, text: str, args: Optional[dict] = None) -> str:
    args = args or {}
    missing = _missing_slot_keys(intent, args)
    known = []
    nm = (args.get("product_name") or args.get("name") or "").strip()
    if nm and "name" not in missing:
        known.append(f"상품명 '{nm}'")
    elif nm and intent == "register_product":
        known.append(f"상품명 '{nm}'")
    if args.get("price"):
        known.append(f"가격 {int(args['price']):,}원")
    if args.get("stock") is not None and "stock" in args:
        known.append(f"재고 {args['stock']}개")
    if args.get("delta"):
        known.append(f"증감 {args['delta']}")

    if intent in WRITE_INTENTS or intent == "check_stock":
        miss_labels = [_SLOT_LABELS.get(m, m) for m in missing] or ["추가 정보"]
        head = f"{', '.join(known)}까지 확인했어요. " if known else ""
        examples = {
            "register_product": "예: 42000원 재고 10개",
            "adjust_stock": "예: 캐스캐디아 재고 +5",
            "update_product": "예: 아크 노바 가격 79000원으로",
            "hide_product": "예: 아크 노바 비공개로 해줘",
            "check_stock": "예: 브라스 재고 있어?",
        }
        need = ", ".join(miss_labels)
        return (
            f"{head}아직 필요한 정보: {need}. "
            f"{examples.get(intent, '이어서 알려주세요.')}"
        )

    if len(text.strip()) <= 4:
        return "무엇을 도와드릴까요? 상품 리스트, 재고 현황, 등록, 재고 조정 등을 말씀해 주세요."
    return (
        "쇼핑몰 운영으로 이해했어요. 예: '상품 리스트 가져와', "
        "'윙스팬 55000원 재고 10개로 등록해줘', '캐스캐디아 재고 +5'"
    )


def _product_row(p, fields=("id", "name", "price", "stock", "category")):
    return {k: p[k] for k in fields}


def _apply_list_filters(products: list, slots: Optional[dict] = None) -> list:
    slots = slots or {}
    out = list(products)
    min_price = int(slots.get("min_price") or 0)
    max_price = int(slots.get("max_price") or 0)
    category = (slots.get("category") or "").strip()
    if min_price:
        out = [p for p in out if int(p.get("price") or 0) >= min_price]
    if max_price:
        out = [p for p in out if int(p.get("price") or 0) <= max_price]
    if category:
        out = [p for p in out if (p.get("category") or "") == category]
    return out


def _filter_summary(slots: Optional[dict] = None) -> str:
    slots = slots or {}
    parts = []
    if slots.get("min_price"):
        parts.append(f"{int(slots['min_price']):,}원 이상")
    if slots.get("max_price"):
        parts.append(f"{int(slots['max_price']):,}원 이하")
    if slots.get("category"):
        parts.append(f"카테고리 {slots['category']}")
    return " · ".join(parts)


def _do_read(db, intent: str, name: str = "", slots: Optional[dict] = None):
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
    products = _apply_list_filters([_product_row(r) for r in rows], slots)
    filt = _filter_summary(slots)
    if filt:
        msg = f"{filt} 조건으로 상품 {len(products)}개를 가져왔습니다."
    else:
        msg = f"상품 {len(products)}개를 가져왔습니다."
    return {
        "ok": True,
        "mode": "read",
        "intent": intent,
        "message": msg,
        "products": products,
        "filters": {k: slots.get(k) for k in ("min_price", "max_price", "category") if slots and slots.get(k)} if slots else {},
        "catalog_source": src,
        "trace": {"branch": "agent-read", "intent": intent, "source": src},
    }


def _find_product(db, name: str):
    products = _known_products(db)
    hit_name = _match_product_name(name, products) or name
    return next((p for p in products if p["name"] == hit_name), None)


def _build_changes(db, intent: str, args: dict):
    """Only the fields the request actually touches — before → after."""
    lookup = args.get("product_name") or args.get("name") or ""
    current = _find_product(db, lookup)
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
            "product": lookup,
            "action": intent,
            "changes": [],
            "warning": f"기존 상품 '{lookup}'을(를) 찾지 못했습니다. 승인 시 어댑터에서 실패할 수 있습니다.",
        }

    if intent == "update_product":
        new_name = args.get("name")
        if new_name and new_name != current["name"]:
            add("name", "상품명", current["name"], new_name)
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
    out = {
        "name": "",
        "new_name": "",
        "price": 0,
        "stock": 0,
        "delta": 0,
        "category": "",
        "description": "",
        "min_price": 0,
        "max_price": 0,
    }

    known = _match_product_name(text, products)
    if known:
        out["name"] = known

    # 목록 필터: 50000원 이상 / 보다 비싼 / 이하 / 보다 싼
    min_m = re.search(
        r"(\d[\d,]*)\s*원\s*(?:이상|초과|보다\s*비싸|보다\s*비싼|부터)",
        text,
    ) or re.search(r"(\d[\d,]*)\s*원\s*보다\s*비", text)
    max_m = re.search(
        r"(\d[\d,]*)\s*원\s*(?:이하|미만|보다\s*싸|보다\s*싼|까지)",
        text,
    ) or re.search(r"(\d[\d,]*)\s*원\s*보다\s*싸", text)
    if min_m:
        out["min_price"] = int(min_m.group(1).replace(",", ""))
    if max_m:
        out["max_price"] = int(max_m.group(1).replace(",", ""))
    # "비싼 상품만" without explicit bound — ignore; need a number
    list_filter = bool(out["min_price"] or out["max_price"]) or any(
        k in text for k in ("리스트", "목록", "보여줘", "보여 줘", "만 보여")
    )

    # rename pair: 윙스를 윙스팬으로 고쳐 — "가격을 20000원으로 변경"은 제외
    # 왼쪽(을/를)=기존명, 오른쪽(으로)=새이름. 전체문장 known이 새이름을 집어가면 덮어씀.
    pair = re.search(
        r"([가-힣A-Za-z0-9:·\- ]+?)\s*(?:을|를)\s*([가-힣A-Za-z0-9:·\- ]+?)\s*(?:으로|로)\s*(?:고쳐|바꿔|변경|해)",
        text,
    )
    if pair:
        left, right_raw = pair.group(1).strip(), pair.group(2).strip()
        if _is_rename_candidate(left, right_raw):
            right = _clean_product_name(right_raw)
            left_hit = _match_product_name(left, products)
            if not left_hit:
                # "… 잘못됐어 윙스" → 마지막 토큰
                tail = re.findall(r"[가-힣A-Za-z0-9:·\-]+", left)
                if tail:
                    left_hit = _match_product_name(tail[-1], products) or _clean_product_name(tail[-1])
            if left_hit and not _looks_like_price_token(left_hit):
                out["name"] = left_hit
            if right and right != out["name"] and not _looks_like_price_token(right):
                out["new_name"] = right

    # rename: 이름을 윙스팬으로 고쳐 (기존 상품은 known/앞에서 확보)
    if not out["new_name"]:
        renamed = re.search(
            r"(?:이름|상품명)(?:을|를|이|가)?\s*([가-힣A-Za-z0-9:·\-]+)\s*(?:으로|로)\s*(?:고쳐|바꿔|변경|해)",
            text,
        )
        if renamed:
            cand = _clean_product_name(renamed.group(1))
            if cand and cand != out["name"] and not _looks_like_price_token(cand):
                out["new_name"] = cand

    # register: 이름은 카르카손이야 / 이름 카르카손
    if not out["new_name"]:
        named = re.search(
            r"(?:이름|상품명)(?:은|는|이|가)?\s*([가-힣A-Za-z0-9:·\-]+)"
            r"(?:이야|예요|에요|입니다|임|야)?(?:\s*[,.]|\s+가격|\s+재고|$)",
            text,
        )
        if named:
            cand = _clean_product_name(named.group(1))
            if cand and "잘못" not in cand:
                # 카탈로그에 있으면 기존 상품, 없으면 신규명
                if not out["name"]:
                    out["name"] = cand
                elif not known:
                    out["name"] = cand

    # 등록/수정 가격 — 목록 필터(min/max)로 이미 잡힌 금액은 price에 넣지 않음
    if not (out["min_price"] or out["max_price"]):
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

    # 가격/재고만 말하는 후속 문장·필터 조회에서 앞단어를 상품명으로 오인하지 않음
    if (
        not out["name"]
        and not list_filter
        and not re.match(r"^\s*(가격|재고|증감|\d)", text)
    ):
        name_m = re.match(
            r"^\s*(.+?)(?:\s+\d|\s*원|\s*가격|\s*재고|\s*등록|\s*비공개|\s*로\s)",
            text,
        )
        if name_m:
            name = _clean_product_name(name_m.group(1))
            name = re.sub(r"(가격|재고|등록|수정|비공개)$", "", name).strip()
            if name and not name.startswith("새로운") and not name.startswith("가격") and not name.startswith("재고"):
                out["name"] = name

    if out.get("name"):
        out["name"] = _clean_product_name(out["name"])
        # 숫자만/필터 잔여 토큰은 상품명 아님
        if out["name"].isdigit() or re.fullmatch(r"\d[\d,]*원?", out["name"]):
            out["name"] = ""
    if out.get("new_name"):
        out["new_name"] = _clean_product_name(out["new_name"])

    for cat in ("가족", "전략", "협력", "모험", "경영"):
        if cat in text:
            out["category"] = cat
            break
    return out


def _write_args(intent: str, out: dict, image_url: str):
    name = _clean_product_name(out.get("name") or "")
    new_name = _clean_product_name(out.get("new_name") or "")
    args = {"name": name, "product_name": name}
    if intent == "register_product":
        args.update(
            price=int(out.get("price") or 0),
            image_url=image_url or "",
            category=out.get("category") or "가족",
            description=out.get("description") or "",
        )
        # 재고는 사용자가 말한 경우에만 — 기본값으로 채워 슬롯 질문을 건너뛰지 않음
        if out.get("stock"):
            args["stock"] = int(out["stock"])
    elif intent == "update_product":
        # product_name=기존명으로 찾고, name=새 상품명으로 패치 (가격 토큰은 이름 아님)
        if new_name and not _looks_like_price_token(new_name):
            args["name"] = new_name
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
    return bool(_missing_slot_keys(intent, args))


def _merge_slots(base: dict, incoming: dict) -> dict:
    merged = dict(base or {})
    for k, v in (incoming or {}).items():
        if v in ("", 0, None):
            continue
        if k == "name" and merged.get("name"):
            # 후속 발화의 오탐 상품명으로 기존명을 덮지 않음
            if (
                v in NOISE_NAMES
                or str(v).startswith(("가격", "재고"))
                or str(v) in ("은", "는", "이", "가")
            ):
                continue
        merged[k] = v
    return merged


def _should_continue_pending(pending_intent: str, new_intent: str, out: dict) -> bool:
    """슬롯만 채우는 후속 발화는 이전 write 인텐트를 유지."""
    if new_intent in ("list_products", "inventory"):
        return False
    if new_intent == pending_intent or new_intent == "unknown":
        return True
    # "가격은 42000원이야" / "재고 8개" → update·check_stock 오분류여도 등록 pending 이어받기
    if pending_intent == "register_product":
        if out.get("price") or out.get("stock") or out.get("category"):
            return True
    if pending_intent in WRITE_INTENTS and new_intent == "update_product" and not out.get("name"):
        if out.get("price") or out.get("description") or out.get("new_name"):
            return True
    if pending_intent == "adjust_stock" and out.get("delta") and not out.get("name"):
        return True
    return False


def _slot_summary(slots: dict) -> str:
    parts = []
    if slots.get("name"):
        parts.append(f"name={slots['name']}")
    if slots.get("new_name"):
        parts.append(f"new_name={slots['new_name']}")
    if slots.get("product_name") and slots.get("name") and slots["product_name"] != slots["name"]:
        parts.append(f"rename {slots['product_name']}→{slots['name']}")
    if slots.get("price"):
        parts.append(f"price={slots['price']}")
    if slots.get("min_price"):
        parts.append(f"min_price={slots['min_price']}")
    if slots.get("max_price"):
        parts.append(f"max_price={slots['max_price']}")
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
            f"min_price={out.get('min_price') or 0} · max_price={out.get('max_price') or 0} · "
            f"stock={out.get('stock') or 0} · delta={out.get('delta') or 0}"
        )
        intent = ruled if ruled else out["intent"]
        if ruled:
            think.append(f"최종 인텐트는 규칙 우선: {intent}")
        merged = {**slots}
        for k, v in out.items():
            if k == "intent":
                continue
            if v in ("", 0, None):
                continue
            if k == "name":
                cleaned = _clean_product_name(str(v))
                if not cleaned or cleaned.isdigit() or len(cleaned) > 40:
                    think.append(f"LLM name 폐기(상품명 아님): {v}")
                    continue
                if slots.get("name"):
                    think.append(f"LLM name 무시(규칙/DB name 유지): {slots['name']}")
                    continue
                merged["name"] = cleaned
                continue
            if k == "category" and "카테고리" not in text and not any(
                c in text for c in ("가족", "전략", "협력", "모험", "경영")
            ):
                think.append(f"LLM category 폐기(미언급): {v}")
                continue
            if k == "description" and "설명" not in text:
                think.append("LLM description 폐기(미언급)")
                continue
            if k == "price" and (slots.get("min_price") or slots.get("max_price")):
                think.append("LLM price 무시(목록 필터 구간 사용)")
                continue
            merged[k] = v
        if not merged.get("name") and slots.get("name"):
            merged["name"] = slots["name"]
        if merged.get("name"):
            if str(merged["name"]).isdigit():
                merged["name"] = ""
            else:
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


def _ask_payload(intent: str, text: str, args: dict, slots: dict, missing: list):
    return {
        "ok": False,
        "mode": "ask",
        "intent": intent,
        "message": _clarify(intent, text, args),
        "args": args,
        "missing_slots": missing,
        "pending": {"intent": intent, "slots": slots},
    }


def handle(db, text: str, image_url: str = "", pending: Optional[dict] = None):
    """Route one agent utterance. Never enters customer classify/RAG pipeline.

    pending: 이전 ask에서 받은 {intent, slots} — 슬롯 이어채우기에 사용.
    """
    intent, out, source, think = _extract(db, text)

    if pending and isinstance(pending, dict) and pending.get("intent"):
        p_intent = pending.get("intent")
        p_slots = pending.get("slots") or {}
        if p_intent in WRITE_INTENTS or p_intent == "check_stock":
            if _should_continue_pending(p_intent, intent, out):
                think.append(
                    f"이전 요청 이어받기: {p_intent} · 기존 슬롯 {_slot_summary(p_slots)}"
                )
                intent = p_intent
                out = _merge_slots(p_slots, out)
                source = f"pending+{source}"
            elif intent in ("list_products", "inventory"):
                think.append("조회 요청 → 이전 pending 폐기")
            elif intent in WRITE_INTENTS and intent != p_intent:
                think.append(f"새 쓰기 인텐트 {intent} → pending 교체")

    if intent in READ_INTENTS:
        if intent == "check_stock":
            name = (out.get("name") or "").strip()
            args = {"name": name, "product_name": name}
            if not name:
                missing = _missing_slot_keys(intent, args)
                return _with_meta(
                    _ask_payload(intent, text, args, out, missing),
                    source,
                    think,
                    "agent-ask",
                    intent,
                    "ask — check_stock에 상품명 필요",
                )
            result = _do_read(db, intent, name)
            cat = result.get("catalog_source") or "db"
            result["pending"] = None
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
        if intent == "list_products" and (out.get("min_price") or out.get("max_price") or out.get("category")):
            think.append(f"목록 필터 적용: {_filter_summary(out)}")
        result = _do_read(db, intent, slots=out)
        result["pending"] = None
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
        missing = _missing_slot_keys(intent, args)
        if missing:
            think.append(f"부족한 슬롯: {', '.join(missing)}")
            return _with_meta(
                _ask_payload(intent, text, args, out, missing),
                source,
                think,
                "agent-ask",
                intent,
                f"ask — {intent} 슬롯 부족 ({', '.join(missing)})",
            )
        # register: 재고를 이제야 채웠으면 기본 보장
        if intent == "register_product" and "stock" not in args:
            args["stock"] = int(out.get("stock") or 10)
        result = _do_write(db, text, intent, args, source, think)
        result["pending"] = None
        return result

    return _with_meta(
        {
            "ok": False,
            "mode": "ask",
            "intent": "unknown",
            "message": _clarify("unknown", text),
            "pending": None,
        },
        source,
        think,
        "agent-ask",
        "unknown",
        "ask — 운영 인텐트 불명",
    )
