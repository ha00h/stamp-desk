"""Approval state machine + guardrail. Server enforces transitions; UI only sends decisions."""
import json
from .db import uid, now
from .seed import TENANT

ALLOWED_TOOLS = {
    "lookup_delivery", "check_stock", "issue_coupon", "create_exchange", "create_refund",
    "change_address", "recommend_products", "adjust_stock", "register_product",
    "hide_product", "delete_product", "update_product",
    "answer_inquiry", "update_order_status", "update_inquiry_status",
}
READ_ONLY = {"lookup_delivery", "check_stock", "recommend_products"}

class InvalidTransition(Exception): pass

def policy(db):
    p = db.one("SELECT * FROM policy WHERE tenant_id=? ORDER BY version DESC LIMIT 1", (TENANT,))
    if not p:
        raise InvalidTransition("policy not found")
    p["escalate_keywords"] = json.loads(p["escalate_keywords"])
    return p


def save_policy(db, *, auto_refund_limit, exchange_window_days, coupon_max_amount,
                escalate_keywords, require_evidence, actor="operator"):
    """Insert a new policy version. Guardrail always reads the latest row."""
    current = policy(db)
    try:
        refund = int(auto_refund_limit)
        exchange_days = int(exchange_window_days)
        coupon = int(coupon_max_amount)
    except (TypeError, ValueError) as e:
        raise InvalidTransition(f"invalid policy numbers: {e}") from e
    if refund < 0 or exchange_days < 0 or coupon < 0:
        raise InvalidTransition("policy amounts/days must be >= 0")
    if isinstance(escalate_keywords, str):
        raw = [k.strip() for k in escalate_keywords.replace(",", " ").split() if k.strip()]
    else:
        raw = [str(k).strip() for k in (escalate_keywords or []) if str(k).strip()]
    # de-dupe preserving order
    keywords = []
    for k in raw:
        if k not in keywords:
            keywords.append(k)
    evidence = 1 if require_evidence in (True, 1, "1", "true", "True", "yes") else 0
    new_version = int(current["version"] or 0) + 1
    pid = uid()
    db.execute(
        "INSERT INTO policy VALUES (?,?,?,?,?,?,?,?,?)",
        (
            pid,
            TENANT,
            new_version,
            now(),
            refund,
            exchange_days,
            coupon,
            json.dumps(keywords, ensure_ascii=False),
            evidence,
        ),
    )
    db.audit(
        TENANT,
        actor,
        "policy_updated",
        "policy",
        pid,
        {
            "version": new_version,
            "auto_refund_limit": refund,
            "exchange_window_days": exchange_days,
            "coupon_max_amount": coupon,
            "escalate_keywords": keywords,
            "require_evidence": evidence,
            "prev_version": current["version"],
        },
    )
    return policy(db)


def guardrail(db, inquiry, actions, evidence_ids, amount=0):
    """Returns (risk_level, reasons). Order: red -> yellow -> green."""
    pol = policy(db); reasons = []
    if inquiry.get("category") == "other":
        return "red", ["분류 범위 밖 문의 → 사람에게 넘김"]
    tools = [a["tool"] for a in actions]
    unknown = [t for t in tools if t not in ALLOWED_TOOLS]
    if unknown:
        return "red", [f"허용되지 않은 도구: {', '.join(unknown)}"]
    if inquiry.get("category") == "exchange" and any(k in inquiry["body"] for k in ["한 달 전", "두 달 전", "작년", "몇 달 전"]):
        return "red", [f"교환 기간({pol['exchange_window_days']}일) 초과로 추정 → 정책 밖, 사람에게 넘김"]
    hit = [k for k in pol["escalate_keywords"] if k in inquiry["body"]]
    if hit:
        return "red", [f"위험 키워드 포함: {', '.join(hit)} → 사람에게 넘김"]
    if amount > pol["auto_refund_limit"] * 3:
        return "red", [f"금액 {amount:,}원이 자동 한도의 3배 초과 → 사람에게 넘김"]
    money_moves = [t for t in tools if t not in READ_ONLY]
    if money_moves and pol["require_evidence"] and not evidence_ids:
        return "red", ["근거 문서 없이 돈·재고가 움직이는 처리 → 사람에게 넘김"]
    if money_moves:
        reasons.append(f"돈·재고가 움직이는 처리 포함: {', '.join(money_moves)} → 승인 필요")
        if amount > pol["auto_refund_limit"]:
            reasons.append(f"금액 {amount:,}원이 자동 한도 {pol['auto_refund_limit']:,}원 초과")
        return "yellow", reasons
    if not evidence_ids:
        return "red", ["근거 문서 없음 → 환각 차단, 사람에게 넘김"]
    return "green", ["읽기 전용 처리 + 근거 문서 있음 → 자동 처리"]

def create_plan(db, inquiry_id, reply_draft, actions, evidence_ids, model="local-qwen", amount=0):
    inquiry = db.one("SELECT * FROM inquiry WHERE id=?", (inquiry_id,))
    if not inquiry: raise InvalidTransition("inquiry not found")
    risk, reasons = guardrail(db, inquiry, actions, evidence_ids, amount)
    if risk == "red":
        # 답변-정책 불일치 차단: 빨강 건은 AI 답변을 그대로 내보내지 않는다
        reply_draft = "담당자가 직접 확인해 안내드리겠습니다. 잠시만 기다려주세요."
    version = (db.one("SELECT MAX(version) v FROM plan WHERE inquiry_id=?", (inquiry_id,))["v"] or 0) + 1
    pid = uid()
    db.execute("INSERT INTO plan VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
               (pid, inquiry_id, version, reply_draft, json.dumps(actions, ensure_ascii=False),
                json.dumps(evidence_ids), risk, json.dumps(reasons, ensure_ascii=False),
                model, 0, 0, policy(db)["version"], now()))
    status = {"green": "planned", "yellow": "awaiting_approval", "red": "escalated"}[risk]
    db.execute("UPDATE inquiry SET status=?, updated_at=? WHERE id=?", (status, now(), inquiry_id))
    db.audit(TENANT, "agent", "plan_created", "plan", pid, {"risk": risk, "reasons": reasons})
    if risk == "green":
        execute_plan(db, pid)
    return db.one("SELECT * FROM plan WHERE id=?", (pid,))

def execute_plan(db, plan_id):
    from .adapter import execute_tool, AdapterError
    plan = db.one("SELECT * FROM plan WHERE id=?", (plan_id,))
    actions = json.loads(plan["actions"])
    ok = True
    for i, action in enumerate(actions):
        eid = uid()
        try:
            result = execute_tool(action["tool"], action.get("args"))
            status, detail = "done", result
        except AdapterError as e:
            ok = False
            status, detail = "failed", {"ok": False, "error": str(e)}
        db.execute("INSERT INTO execution VALUES (?,?,?,?,?,?,?,?)",
                   (eid, plan_id, i, action["tool"], status,
                    json.dumps(detail, ensure_ascii=False, default=str), 0, None))
        db.audit(TENANT, "system", "executed" if status == "done" else "execution_failed",
                 "execution", eid, {"tool": action["tool"], "status": status})
    db.execute("UPDATE inquiry SET status=?, updated_at=? WHERE id=?",
               ("closed" if ok else "escalated", now(), plan["inquiry_id"]))
    return ok

def decide(db, plan_id, approver, decision, idempotency_key, edit_note=None):
    """approve / reject / edit. Idempotent: same key returns existing decision."""
    existing = db.one("SELECT * FROM approval WHERE idempotency_key=?", (idempotency_key,))
    if existing: return existing
    plan = db.one("SELECT * FROM plan WHERE id=?", (plan_id,))
    if not plan: raise InvalidTransition("plan not found")
    inquiry = db.one("SELECT * FROM inquiry WHERE id=?", (plan["inquiry_id"],))
    if inquiry["status"] != "awaiting_approval":
        raise InvalidTransition(f"cannot decide in status {inquiry['status']}")
    aid = uid()
    db.execute("INSERT INTO approval VALUES (?,?,?,?,?,?,?)",
               (aid, plan_id, approver, decision, edit_note, idempotency_key, now()))
    db.audit(TENANT, approver, f"decision_{decision}", "plan", plan_id, {"edit_note": edit_note})
    if decision == "approved":
        execute_plan(db, plan_id)
    elif decision == "rejected":
        db.execute("UPDATE inquiry SET status='escalated', updated_at=? WHERE id=?", (now(), plan["inquiry_id"]))
    elif decision == "edited":
        # new plan version, original preserved; edited plan goes back to approval
        create_plan(db, plan["inquiry_id"], plan["reply_draft"] + f" ({edit_note})",
                    json.loads(plan["actions"]), json.loads(plan["evidence_ids"]), plan["model"])
    return db.one("SELECT * FROM approval WHERE id=?", (aid,))

def inbox(db, risk=None):
    sql = """SELECT i.*, p.id plan_id, p.risk_level, p.risk_reasons, p.reply_draft, p.actions,
                    a.decision AS decision, a.approver AS approver, a.decided_at AS decided_at
             FROM inquiry i
             JOIN plan p ON p.inquiry_id=i.id
             LEFT JOIN approval a ON a.plan_id=p.id
             WHERE p.version=(SELECT MAX(version) FROM plan WHERE inquiry_id=i.id)
               AND (a.id IS NULL OR a.id=(
                    SELECT id FROM approval WHERE plan_id=p.id ORDER BY decided_at DESC LIMIT 1))"""
    params = ()
    if risk:
        sql += " AND p.risk_level=?"; params = (risk,)
        if risk == "yellow":
            sql += " AND i.status='awaiting_approval'"
    return db.all(sql + " ORDER BY i.created_at DESC", params)

def metrics(db):
    total = db.one("SELECT COUNT(*) c FROM inquiry")["c"] or 1
    by_risk = {r["risk_level"]: r["c"] for r in db.all(
        "SELECT risk_level, COUNT(*) c FROM plan WHERE version=(SELECT MAX(version) FROM plan p2 WHERE p2.inquiry_id=plan.inquiry_id) GROUP BY risk_level")}
    decisions = {r["decision"]: r["c"] for r in db.all("SELECT decision, COUNT(*) c FROM approval GROUP BY decision")}
    decided = sum(decisions.values()) or 1
    latency = db.one("SELECT AVG(latency_ms) a FROM plan WHERE latency_ms>0")["a"] or 0
    by_model = {r["model"]: r["c"] for r in db.all("SELECT model, COUNT(*) c FROM plan GROUP BY model")}
    by_category = {r["category"]: r["c"] for r in db.all(
        "SELECT category, COUNT(*) c FROM inquiry WHERE category IS NOT NULL GROUP BY category")}
    return {"total_inquiries": total, "by_risk": by_risk, "decisions": decisions,
            "auto_rate": by_risk.get("green", 0) / total,
            "approval_rate": decisions.get("approved", 0) / decided,
            "edit_rate": decisions.get("edited", 0) / decided,
            "escalation_rate": by_risk.get("red", 0) / total,
            "guardrail_block_rate": by_risk.get("red", 0) / total,
            "avg_latency_ms": round(latency), "by_model": by_model, "by_category": by_category}

def daily_summary(db):
    m = metrics(db)
    return (f"오늘 문의 {m['total_inquiries']}건 중 자동 처리 {m['by_risk'].get('green',0)}건"
            f"({m['auto_rate']*100:.0f}%), 승인 대기 {m['by_risk'].get('yellow',0)}건, "
            f"사람 넘김 {m['by_risk'].get('red',0)}건({m['escalation_rate']*100:.0f}%). "
            f"평균 처리 시간 {m['avg_latency_ms']}ms.")
