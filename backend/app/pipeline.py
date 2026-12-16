"""AI pipeline: classify -> RAG -> plan -> guardrail (in service.create_plan)."""
import re, time
from . import llm, service
from .seed import TENANT

CATEGORIES = ["delivery", "exchange", "refund", "product", "other"]
CLASSIFY_SCHEMA = {"type": "object", "properties": {
    "category": {"type": "string", "enum": CATEGORIES},
    "urgency": {"type": "string", "enum": ["low", "normal", "high"]},
    "secondary_category": {"type": ["string", "null"], "enum": CATEGORIES + [None]}},
    "required": ["category", "urgency", "secondary_category"], "additionalProperties": False}
PLAN_SCHEMA = {"type": "object", "properties": {
    "reply_draft": {"type": "string"},
    "actions": {"type": "array", "items": {"type": "object", "properties": {
        "tool": {"type": "string", "enum": sorted(service.ALLOWED_TOOLS)}},
        "required": ["tool"], "additionalProperties": False}}},
    "required": ["reply_draft", "actions"], "additionalProperties": False}

RULES = [("refund", ["환불"]), ("exchange", ["교환", "누락", "휘어", "파손", "구성품", "없어요"]),
         ("delivery", ["배송", "언제 와", "주소", "늦"]), ("product", ["재고", "몇 명", "호환", "시간"])]

def classify(body):
    out = llm.chat_json(
        "쇼핑몰 문의를 분류해 JSON으로만 답하라. 배송 조회·주소 변경·배송 지연은 delivery, "
        "교환·구성품 누락·파손은 exchange, 환불은 refund, 상품 정보·재고·호환 질문은 product, 어디에도 안 맞으면 other. 두 가지 용건이 섞이면 주된 것을 category, 나머지를 secondary_category에 넣어라. 하나면 secondary_category는 null.",
        body, CLASSIFY_SCHEMA)
    if out and out.get("category") in CATEGORIES:
        return out["category"], out.get("urgency", "normal"), "local-qwen", out.get("secondary_category")
    for category, keywords in RULES:
        if any(k in body for k in keywords):
            return category, "normal", "rule-fallback", None
    return "other", "normal", "rule-fallback", None

def rag(db, body, limit=3):
    """Keyword RAG over product/policy documents. Returns evidence doc ids.
    Embedding search replaces the scoring here; interface stays the same."""
    docs = db.all("SELECT * FROM document WHERE tenant_id=?", (TENANT,))
    words = set(re.findall(r"[가-힣a-zA-Z0-9]+", body))
    scored = []
    for doc in docs:
        text = doc["title"] + " " + doc["body"]
        score = sum(1 for w in words if len(w) >= 2 and w in text)
        if score: scored.append((score, doc))
    scored.sort(key=lambda x: -x[0])
    result = [doc for _, doc in scored[:limit]]
    if not result:
        policy_docs = [d for d in docs if d["kind"] == "policy"]
        result = policy_docs[:1]
    return result

DEFAULT_ACTIONS = {
    "delivery": [{"tool": "lookup_delivery"}],
    "exchange": [{"tool": "create_exchange"}],
    "refund": [{"tool": "create_refund"}],
    "product": [{"tool": "check_stock"}],
    "other": [],
}

def process(db, inquiry_id):
    """Full pipeline for one inquiry. Returns created plan."""
    started = time.time()
    inquiry = db.one("SELECT * FROM inquiry WHERE id=?", (inquiry_id,))
    category, urgency, model, secondary = classify(inquiry["body"])
    db.execute("UPDATE inquiry SET category=?, urgency=?, status='classifying' WHERE id=?",
               (category, urgency, inquiry_id))
    evidence = rag(db, inquiry["body"])
    evidence_text = "\n".join(f"[{d['title']}] {d['body']}" for d in evidence)
    out = llm.chat_json(
        "쇼핑몰 상담 처리안을 만들어라. 근거 문서 안에서만 답하라. 답변은 반드시 올바른 한국어로만 작성하고, 외국어·깨진 글자를 섞지 마라. 행동은 분류에 맞게 하나만 골라라: "
        "delivery 조회는 lookup_delivery, 주소 변경은 change_address, exchange는 create_exchange, "
        "refund는 create_refund, product는 check_stock. 답변은 반드시 올바른 한국어로만, 맞춤법을 정확히 지켜 2문장 이내로 짧게 써라. ",
        f"문의: {inquiry['body']}\n분류: {category}" + (f" + {secondary}" if secondary else "") + f"\n근거 문서:\n{evidence_text}",
        PLAN_SCHEMA)
    if out and out.get("actions") is not None:
        reply, actions = out["reply_draft"], out["actions"]
    else:
        model = "rule-fallback"
        actions = DEFAULT_ACTIONS[category]
        reply = f"{category} 문의 확인했습니다. 처리안을 준비했습니다."
        if "주소" in inquiry["body"]:
            actions = [{"tool": "change_address"}]
    order = db.one("SELECT * FROM shop_order WHERE id=?", (inquiry["order_id"],)) if inquiry["order_id"] else None
    amount = order["amount"] if order and category == "refund" else 0
    plan = service.create_plan(db, inquiry_id, reply, actions,
                               [d["id"] for d in evidence], model=model, amount=amount)
    db.execute("UPDATE plan SET latency_ms=? WHERE id=?", (int((time.time() - started) * 1000), plan["id"]))
    return db.one("SELECT * FROM plan WHERE id=?", (plan["id"],))

def process_pending(db, limit=100):
    rows = db.all("SELECT id FROM inquiry WHERE status='received' ORDER BY created_at LIMIT ?", (limit,))
    return [process(db, r["id"]) for r in rows]
