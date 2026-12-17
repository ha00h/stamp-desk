"""FastAPI entrypoint. Run: uvicorn app.main:app --reload (from backend/)"""
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path
from pydantic import BaseModel
from .db import DB, uid, now
from .seed import seed, TENANT
from . import service, simulator, pipeline

db = DB("stamp_desk.db"); seed(db)
app = FastAPI(title="Stamp Desk")

FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
FRONTEND_INDEX = FRONTEND_DIST / "index.html"


class InquiryIn(BaseModel):
    channel: str = "simulator"; customer_ref: str = "customer-x"; body: str
class PlanIn(BaseModel):
    reply_draft: str; actions: list; evidence_ids: list = []; amount: int = 0
class DecisionIn(BaseModel):
    approver: str; idempotency_key: str; edit_note: object = None

@app.post("/inquiries")
def create_inquiry(body: InquiryIn):
    iid = uid()
    db.execute("INSERT INTO inquiry VALUES (?,?,?,?,?,?,?,?,?,?,?)",
               (iid, TENANT, body.channel, body.customer_ref, body.body, None, None, "received", None, now(), now()))
    db.audit(TENANT, "system", "inquiry_received", "inquiry", iid, {})
    return db.one("SELECT * FROM inquiry WHERE id=?", (iid,))

@app.post("/inquiries/{inquiry_id}/plan")
def make_plan(inquiry_id: str, body: PlanIn):
    try:
        return service.create_plan(db, inquiry_id, body.reply_draft, body.actions, body.evidence_ids, amount=body.amount)
    except service.InvalidTransition as e:
        raise HTTPException(400, str(e))

@app.get("/inbox")
def get_inbox(risk: str = None):
    return service.inbox(db, risk)

@app.post("/plans/{plan_id}/{decision}")
def decide(plan_id: str, decision: str, body: DecisionIn):
    mapping = {"approve": "approved", "reject": "rejected", "edit": "edited"}
    if decision not in mapping: raise HTTPException(404, "unknown decision")
    try:
        return service.decide(db, plan_id, body.approver, mapping[decision], body.idempotency_key, body.edit_note)
    except service.InvalidTransition as e:
        raise HTTPException(400, str(e))

@app.get("/inquiries/{inquiry_id}/timeline")
def timeline(inquiry_id: str):
    return db.all("SELECT * FROM audit_log WHERE target_id=? OR target_id IN (SELECT id FROM plan WHERE inquiry_id=?) ORDER BY created_at",
                  (inquiry_id, inquiry_id))

@app.get("/metrics/daily")
def daily_metrics():
    return service.metrics(db)


class BurstIn(BaseModel):
    count: int = 12

@app.post("/simulator/burst")
def burst(body: BurstIn):
    created = simulator.burst(db, body.count)
    return {"created": len(created), "inquiry_ids": [c["id"] for c in created]}

@app.post("/channels/{channel}/webhook")
def channel_webhook(channel: str, payload: dict):
    return simulator.receive(db, channel, payload)

@app.post("/pipeline/run")
def run_pipeline(limit: int = 100):
    plans = pipeline.process_pending(db, limit)
    return {"processed": len(plans),
            "by_risk": {r: sum(1 for p in plans if p["risk_level"] == r) for r in ("green", "yellow", "red")}}

@app.get("/metrics/summary")
def summary():
    return {"summary": service.daily_summary(db), "metrics": service.metrics(db)}

@app.post("/demo/reset")
def demo_reset():
    """Reset to clean seed state for demo."""
    global db
    import os
    try: os.remove("stamp_desk.db")
    except FileNotFoundError: pass
    db = DB("stamp_desk.db"); seed(db)
    return {"reset": True, "inquiries": db.one("SELECT COUNT(*) c FROM inquiry")["c"]}

@app.post("/demo/prepare")
def demo_prepare():
    """Reset + pre-generate cards so demo starts from approval inbox."""
    demo_reset()
    plans = pipeline.process_pending(db, limit=12)
    return {"prepared": len(plans),
            "by_risk": {r: sum(1 for p in plans if p["risk_level"] == r) for r in ("green", "yellow", "red")},
            "summary": service.daily_summary(db)}

@app.get("/admin/prompts")
def admin_prompts():
    import json as _json
    from pathlib import Path as _P
    return _json.loads((_P(__file__).resolve().parents[1] / "prompts.json").read_text(encoding="utf-8"))

@app.get("/admin/documents")
def admin_documents():
    return db.all("SELECT id, title, body, kind FROM document ORDER BY kind, title")

@app.get("/admin/policy")
def admin_policy():
    return service.policy(db)

@app.get("/inquiries/{inquiry_id}/reply")
def inquiry_reply(inquiry_id: str):
    inquiry = db.one("SELECT * FROM inquiry WHERE id=?", (inquiry_id,))
    if not inquiry: raise HTTPException(404, "inquiry not found")
    plan = db.one("SELECT * FROM plan WHERE inquiry_id=? ORDER BY version DESC LIMIT 1", (inquiry_id,))
    return {"status": inquiry["status"],
            "risk_level": plan["risk_level"] if plan else None,
            "reply": plan["reply_draft"] if plan else None}

@app.get("/products")
def products(players: int = None, max_time: int = None, max_weight: float = None, category: str = None):
    rows = db.all("SELECT * FROM product ORDER BY price")
    def ok(r):
        if players and not (r["players_min"] <= players <= r["players_max"]): return False
        if max_time and r["play_time"] > max_time: return False
        if max_weight and r["weight"] > max_weight: return False
        if category and r["category"] != category: return False
        return True
    return [r for r in rows if ok(r)]

@app.post("/recommend")
def recommend(payload: dict):
    text = payload.get("text", "")
    players = next((int(c) for c in text if c.isdigit()), None)
    max_time = 60 if any(k in text for k in ("가볍", "짧", "빠른")) else None
    max_weight = 2.5 if any(k in text for k in ("가볍", "쉬운", "입문")) else None
    category = next((c for c in ("모험", "협력", "전략", "경영", "가족") if c in text), None)
    return {"filters": {"players": players, "max_time": max_time, "max_weight": max_weight, "category": category},
            "products": products(players, max_time, max_weight, category)}

@app.post("/orders")
def create_order(payload: dict):
    items = payload.get("items", [])
    total = 0
    for item in items:
        product = db.one("SELECT * FROM product WHERE id=?", (item["product_id"],))
        if not product or product["stock"] < item.get("qty", 1):
            raise HTTPException(400, "재고가 부족합니다")
        total += product["price"] * item.get("qty", 1)
    from .db import uid, now
    oid = uid()
    first = items[0]["product_id"] if items else None
    db.execute("INSERT INTO shop_order VALUES (?,?,?,?,?,?,?,?)",
               (oid, "boardgame-shop", payload.get("customer_ref", "shop-visitor"), first, total, "paid", f"TRK{oid[:4].upper()}", now()))
    for item in items:
        db.execute("UPDATE product SET stock=stock-? WHERE id=?", (item.get("qty", 1), item["product_id"]))
    return {"id": oid, "amount": total, "status": "paid"}


@app.get("/admin/audit")
def admin_audit(limit: int = 50):
    return db.all("SELECT * FROM audit_log ORDER BY created_at DESC LIMIT ?", (limit,))

@app.get("/admin/channels")
def admin_channels():
    rows = db.all("SELECT channel, COUNT(*) AS inquiries FROM inquiry GROUP BY channel")
    known = ["talktalk", "kakao", "coupang"]
    counts = {r["channel"]: r["inquiries"] for r in rows}
    return [{"channel": c, "status": "simulator", "inquiries": counts.get(c, 0)} for c in known]

@app.get("/admin/tenant")
def admin_tenant():
    return {"tenant_id": TENANT, "name": "보드게임샵", "plan": "pro",
            "approvers": ["상담원", "사장님"], "channels": ["talktalk", "kakao", "coupang"]}


class ProductIn(BaseModel):
    name: str; price: int; stock: int = 0
    players_min: int = 1; players_max: int = 4
    play_time: int = 60; weight: float = 2.0; category: str = "가족"

@app.post("/admin/products")
def create_product(body: ProductIn):
    pid = uid()
    db.execute("INSERT INTO product VALUES (?,?,?,?,?,?,?,?,?,?,?)",
               (pid, TENANT, body.name, body.price, body.stock, body.players_min,
                body.players_max, body.play_time, body.weight, body.category, None))
    # 상품 등록 시 RAG 근거 문서도 함께 만든다 (어댑터 동기화 지점)
    db.execute("INSERT INTO document VALUES (?,?,?,?,?)",
               (uid(), TENANT, f"{body.name} 상품 설명",
                f"{body.name} {body.players_min}~{body.players_max}인 {body.play_time}분 난이도 {body.weight} {body.category} 재고 {body.stock}개 가격 {body.price}원", "product"))
    db.audit(TENANT, "operator", "product_created", "product", pid, {"name": body.name})
    return db.one("SELECT * FROM product WHERE id=?", (pid,))

@app.post("/admin/products/{product_id}/stock")
def adjust_stock(product_id: str, payload: dict):
    delta = int(payload.get("delta", 0))
    db.execute("UPDATE product SET stock=MAX(stock+?,0) WHERE id=?", (delta, product_id))
    db.audit(TENANT, "operator", "stock_adjusted", "product", product_id, {"delta": delta})
    return db.one("SELECT * FROM product WHERE id=?", (product_id,))

@app.get("/admin/inventory")
def inventory():
    rows = db.all("SELECT * FROM product ORDER BY stock")
    return {"products": rows,
            "low_stock": [r for r in rows if r["stock"] <= 5],
            "out_of_stock": [r for r in rows if r["stock"] == 0]}

class OperatorIn(BaseModel):
    name: str; price: int; stock: int = 0; category: str = "가족"
    description: str = ""; channel: str = "한판 즐겨봐"

@app.post("/operator/requests")
def operator_request(body: OperatorIn):
    """운영자 자료 입력 -> 승인 직전 처리안 생성 (실행은 승인 후 어댑터 호출)"""
    iid = uid()
    text = f"[{body.channel} 상품 등록 요청] {body.name} {body.price:,}원 재고 {body.stock}"
    db.execute("INSERT INTO inquiry VALUES (?,?,?,?,?,?,?,?,?,?,?)",
               (iid, TENANT, "operator", "operator", text, "product", None,
                "received", None, now(), now()))
    doc = db.one("SELECT id FROM document LIMIT 1")
    actions = [{"tool": "register_product", "args": body.dict()}]
    plan = service.create_plan(db, iid, f"{body.name} 상품을 {body.channel}에 등록합니다.",
                               actions, [doc["id"]] if doc else [], model="operator")
    return {"inquiry_id": iid, "plan": plan, "preview": body.dict()}

class OperatorChatIn(BaseModel):
    text: str; image_url: str = ""

@app.post("/operator/chat")
def operator_chat(body: OperatorChatIn):
    """에이전트 탭 자연어 운영 요청 -> 승인 직전 처리안"""
    from .llm import chat_json
    schema = {"type": "object", "properties": {
        "tool": {"type": "string", "enum": ["register_product", "update_product", "adjust_stock", "hide_product", "unknown"]},
        "name": {"type": "string"}, "price": {"type": "integer"},
        "stock": {"type": "integer"}, "delta": {"type": "integer"},
        "category": {"type": "string"}, "description": {"type": "string"}},
        "required": ["tool", "name", "price", "stock", "delta", "category", "description"],
        "additionalProperties": False}
    out = chat_json("운영자 자연어 요청에서 쇼핑몰 관리 도구와 값을 추출하라. "
                    "등록=register_product, 가격·설명 수정=update_product, 재고 증감=adjust_stock, 비공개=hide_product. "
                    "카테고리는 가족·전략·협력·모험·경영 중 하나. 상품명은 요청에 적힌 이름 그대로. 없는 숫자는 0, 없는 문자열은 빈 문자열.",
                    body.text, schema)
    if not out or out.get("tool") == "unknown" or not out.get("name"):
        return {"ok": False, "message": "어떤 상품을 어떻게 처리할지 알려주세요. 예: '윙스팬 55000원 재고 10개로 등록해줘'"}
    tool = out["tool"]
    args = {"name": out["name"], "product_name": out["name"]}
    if tool == "register_product":
        args.update(price=out["price"], stock=out["stock"] or 10, image_url=body.image_url,
                    category=out["category"] or "가족", description=out["description"])
    elif tool == "update_product":
        if out["price"]: args["price"] = out["price"]
        if out["description"]: args["description"] = out["description"]
        if body.image_url: args["image_url"] = body.image_url
    elif tool == "adjust_stock":
        args["delta"] = out["delta"]
    iid = uid()
    db.execute("INSERT INTO inquiry VALUES (?,?,?,?,?,?,?,?,?,?,?)",
               (iid, TENANT, "operator", "operator", body.text, "product", None,
                "received", None, now(), now()))
    doc = db.one("SELECT id FROM document LIMIT 1")
    plan = service.create_plan(db, iid, f"{out['name']} 처리안을 만들었습니다.",
                               [{"tool": tool, "args": args}],
                               [doc["id"]] if doc else [], model="operator-chat")
    return {"ok": True, "tool": tool, "args": args, "plan_id": plan["id"],
            "risk_level": plan["risk_level"]}


def _spa_index():
    if not FRONTEND_INDEX.exists():
        raise HTTPException(
            503,
            "frontend/dist 없음. frontend에서 npm run build 후 다시 실행하세요.",
        )
    return FileResponse(FRONTEND_INDEX)


if FRONTEND_DIST.exists():
    assets = FRONTEND_DIST / "assets"
    if assets.exists():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")


@app.get("/")
def index():
    return _spa_index()


@app.get("/shop")
@app.get("/chat")
def spa_routes():
    return _spa_index()
