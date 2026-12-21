"""FastAPI entrypoint. Run: uvicorn app.main:app --reload (from backend/)"""
import json
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path
from pydantic import BaseModel
from typing import List, Optional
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


class PolicyIn(BaseModel):
    auto_refund_limit: int
    exchange_window_days: int
    coupon_max_amount: int
    escalate_keywords: List[str] = []
    require_evidence: bool = True


@app.post("/admin/policy")
def admin_policy_save(body: PolicyIn):
    """Bump policy version; next guardrail reads the new row."""
    try:
        return service.save_policy(
            db,
            auto_refund_limit=body.auto_refund_limit,
            exchange_window_days=body.exchange_window_days,
            coupon_max_amount=body.coupon_max_amount,
            escalate_keywords=body.escalate_keywords,
            require_evidence=body.require_evidence,
            actor="operator",
        )
    except service.InvalidTransition as e:
        raise HTTPException(400, str(e)) from e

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
    """Register on live shop via adapter (not local seed DB)."""
    from . import adapter
    try:
        result = adapter.execute_tool(
            "register_product",
            {
                "name": body.name,
                "price": body.price,
                "stock": body.stock,
                "category": body.category,
            },
        )
    except adapter.AdapterError as e:
        raise HTTPException(502, f"shop product create failed: {e}") from e
    db.audit(TENANT, "operator", "product_created", "product", str(result.get("id") if isinstance(result, dict) else ""), {"name": body.name, "source": "adapter"})
    return result

@app.post("/admin/products/{product_id}/stock")
def adjust_stock(product_id: str, payload: dict):
    """Adjust stock on live shop via adapter."""
    from . import adapter
    delta = int(payload.get("delta", 0))
    try:
        result = adapter.execute_tool("adjust_stock", {"product_id": product_id, "delta": delta})
    except adapter.AdapterError as e:
        raise HTTPException(502, f"shop stock adjust failed: {e}") from e
    db.audit(TENANT, "operator", "stock_adjusted", "product", product_id, {"delta": delta, "source": "adapter"})
    return result

@app.get("/admin/inventory")
def inventory():
    """Live shop catalog (public + hidden) via adapter."""
    from . import adapter
    try:
        rows, meta = adapter.list_products({"visible": -1})
    except adapter.AdapterError as e:
        raise HTTPException(502, f"shop inventory unreachable: {e}") from e
    products = sorted(rows, key=lambda r: int(r.get("stock") or 0))
    return {
        "products": products,
        "low_stock": [r for r in products if int(r.get("stock") or 0) <= 5],
        "out_of_stock": [r for r in products if int(r.get("stock") or 0) == 0],
        "source": "adapter",
        "http": meta.get("http"),
    }

@app.get("/admin/orders")
def admin_orders(limit: int = 100):
    """Live shop orders via adapter for console 주문 내역."""
    from . import adapter
    try:
        rows, meta = adapter.list_orders()
    except adapter.AdapterError as e:
        raise HTTPException(502, f"shop orders unreachable: {e}") from e
    out = []
    for r in rows[: max(1, min(limit, 500))]:
        items = r.get("items") if isinstance(r.get("items"), list) else []
        first_pid = None
        if items and isinstance(items[0], dict):
            first_pid = items[0].get("product_id")
        out.append({
            "id": r.get("id"),
            "customer_ref": r.get("customer_ref") or "",
            "product_id": first_pid or r.get("product_id"),
            "product_name": r.get("product_name") or "",
            "amount": int(r.get("total") or r.get("amount") or 0),
            "status": r.get("status") or "",
            "tracking_no": r.get("tracking_no"),
            "ordered_at": r.get("ordered_at"),
            "source": "adapter",
        })
    return out

@app.get("/admin/inquiries")
def admin_inquiries(status: Optional[str] = None, limit: int = 200):
    """Live shop customer inquiries via adapter for 문의 게시판."""
    from . import adapter
    filters = {}
    if status and status.strip():
        filters["status"] = status.strip()
    try:
        rows, meta = adapter.list_inquiries(filters or None)
    except adapter.AdapterError as e:
        raise HTTPException(502, f"shop inquiries unreachable: {e}") from e
    out = []
    for r in rows[: max(1, min(limit, 500))]:
        ans = r.get("answer")
        out.append({
            "id": r.get("id"),
            "customer_ref": r.get("customer_ref") or "",
            "title": r.get("title") or "",
            "body": r.get("body") or "",
            "status": r.get("status") or "",
            "answer": (str(ans).strip() if ans is not None and str(ans).strip() else None),
            "created_at": r.get("created_at"),
            "channel": r.get("channel"),
            "source": "adapter",
        })
    return {"inquiries": out, "source": "adapter", "http": meta.get("http"), "count": len(out)}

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


class WriteDraftIn(BaseModel):
    intent: str
    args: dict
    text: str = ""


@app.post("/operator/write-drafts")
def operator_write_draft(body: WriteDraftIn):
    """우측 초안 카드 제출 → 승인 직전 처리안만 생성 (실행 없음)."""
    from . import operator_agent
    try:
        result = operator_agent.create_write_plan(
            db, body.intent, body.args or {}, text=body.text or ""
        )
    except ValueError as e:
        raise HTTPException(400, str(e))
    if result.get("mode") != "write" or not result.get("plan_id"):
        raise HTTPException(400, result.get("message") or "처리안을 만들지 못했습니다.")
    return {
        "inquiry_id": None,
        "plan": {
            "id": result["plan_id"],
            "reply_draft": result.get("message") or "",
            "risk_level": result.get("risk_level") or "yellow",
            "risk_reasons": "[]",
            "actions": "[]",
        },
        "preview": result.get("args") or body.args,
        "result": result,
    }


class ChatHistoryTurn(BaseModel):
    role: str
    content: str

class OperatorChatIn(BaseModel):
    text: str
    image_url: str = ""
    pending: object = None
    history: Optional[List[ChatHistoryTurn]] = None

@app.post("/operator/chat")
def operator_chat(body: OperatorChatIn):
    """에이전트 전용 분기: 조회는 즉시, 변경은 승인 직전. 고객 문의 파이프라인과 분리."""
    from . import operator_agent
    pending = body.pending if isinstance(body.pending, dict) else None
    history = [t.dict() for t in (body.history or [])]
    return operator_agent.handle(
        db, body.text, body.image_url or "", pending=pending, history=history
    )


@app.post("/operator/chat/stream")
def operator_chat_stream(body: OperatorChatIn):
    """SSE: help는 token 스트림, act는 result 한 번에."""
    from . import operator_agent
    pending = body.pending if isinstance(body.pending, dict) else None
    history = [t.dict() for t in (body.history or [])]

    def gen():
        for ev in operator_agent.stream_events(
            db, body.text, body.image_url or "", pending=pending, history=history
        ):
            name = ev.get("event", "message")
            payload = {k: v for k, v in ev.items() if k != "event"}
            yield f"event: {name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")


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


@app.get("/favicon.svg")
@app.get("/stamp-mark.jpg")
@app.get("/icons.svg")
def frontend_public(request: Request):
    name = request.url.path.lstrip("/")
    path = FRONTEND_DIST / name
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(path)


@app.get("/shop")
@app.get("/chat")
def spa_routes():
    return _spa_index()
