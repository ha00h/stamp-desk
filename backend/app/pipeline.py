"""AI pipeline: classify -> RAG -> plan -> guardrail (in service.create_plan)."""
import json, os, re, time
from . import llm, service
from .seed import TENANT

_PROMPTS_PATH = os.path.join(os.path.dirname(__file__), "..", "prompts.json")
def _prompts():
    with open(_PROMPTS_PATH, encoding="utf-8") as f:
        return json.load(f)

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

def _non_korean(db, reply):
    """한자·가나 누수 검사. 상품명·브랜드명 같은 고유명사는 허용한다."""
    text = reply
    for row in db.all("SELECT name FROM product"):
        text = text.replace(row["name"], "")
    for term in _prompts().get("allowed_terms", []):
        text = text.replace(term, "")
    return bool(re.search(r"[\u4e00-\u9fff\u3040-\u30ff]", text))

def classify(body):
    out = llm.chat_json(_prompts()["classify"], body, CLASSIFY_SCHEMA)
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
    history = db.all("""SELECT i.body, p.reply_draft FROM inquiry i
                        LEFT JOIN plan p ON p.inquiry_id=i.id
                        WHERE i.customer_ref=? AND i.id!=? AND i.created_at<?
                        ORDER BY i.created_at DESC LIMIT 3""",
                     (inquiry["customer_ref"], inquiry_id, inquiry["created_at"]))
    context = ""
    if history:
        lines = []
        for h in reversed(history):
            lines.append(f"고객: {h['body']}")
            if h["reply_draft"]: lines.append(f"상담원: {h['reply_draft']}")
        context = "이전 대화:\n" + "\n".join(lines) + "\n"
    category, urgency, model, secondary = classify(context + "현재 문의: " + inquiry["body"] if context else inquiry["body"])
    db.execute("UPDATE inquiry SET category=?, urgency=?, status='classifying' WHERE id=?",
               (category, urgency, inquiry_id))
    evidence = rag(db, inquiry["body"])
    evidence_text = "\n".join(f"[{d['title']}] {d['body']}" for d in evidence)
    out = llm.chat_json(_prompts()["plan"], f"{context}문의: {inquiry['body']}\n분류: {category}" + (f" + {secondary}" if secondary else "") + f"\n근거 문서:\n{evidence_text}",
        PLAN_SCHEMA)
    if out and out.get("actions") is not None:
        reply, actions = out["reply_draft"], out["actions"]
        if _non_korean(db, reply):
            # 한글이 아닌 글자가 섞이면 한글만으로 재생성, 그래도 걸리면 안전한 문구로 교체
            retry = llm.chat_json(_prompts()["plan"] + " 답변은 반드시 한글로만 작성하라. 한자·일본어 글자를 절대 섞지 마라.",
                f"{context}문의: {inquiry['body']}\n분류: {category}\n근거 문서:\n{evidence_text}", PLAN_SCHEMA)
            if retry and retry.get("reply_draft") and not _non_korean(db, retry["reply_draft"]):
                reply, actions = retry["reply_draft"], retry.get("actions", actions)
            else:
                reply = "문의 확인했습니다. 담당자가 확인해 안내드리겠습니다."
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
