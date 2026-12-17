"""SQLite storage. Repository boundary: swap this module for MySQL/PostgreSQL later."""
import json, sqlite3, uuid
from datetime import datetime, timezone

def now(): return datetime.now(timezone.utc).isoformat()
def uid(): return str(uuid.uuid4())

SCHEMA = """
CREATE TABLE IF NOT EXISTS product(id TEXT PRIMARY KEY, tenant_id TEXT, name TEXT, price INTEGER, stock INTEGER, players_min INTEGER, players_max INTEGER, play_time INTEGER, weight REAL, category TEXT, options TEXT);
CREATE TABLE IF NOT EXISTS shop_order(id TEXT PRIMARY KEY, tenant_id TEXT, customer_ref TEXT, product_id TEXT, amount INTEGER, status TEXT, tracking_no TEXT, ordered_at TEXT);
CREATE TABLE IF NOT EXISTS policy(id TEXT PRIMARY KEY, tenant_id TEXT, version INTEGER, effective_from TEXT, auto_refund_limit INTEGER, exchange_window_days INTEGER, coupon_max_amount INTEGER, escalate_keywords TEXT, require_evidence INTEGER);
CREATE TABLE IF NOT EXISTS inquiry(id TEXT PRIMARY KEY, tenant_id TEXT, channel TEXT, customer_ref TEXT, body TEXT, category TEXT, urgency TEXT, status TEXT, order_id TEXT, created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS plan(id TEXT PRIMARY KEY, inquiry_id TEXT, version INTEGER, reply_draft TEXT, actions TEXT, evidence_ids TEXT, risk_level TEXT, risk_reasons TEXT, model TEXT, latency_ms INTEGER, token_cost INTEGER, policy_version INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS approval(id TEXT PRIMARY KEY, plan_id TEXT, approver TEXT, decision TEXT, edit_note TEXT, idempotency_key TEXT UNIQUE, decided_at TEXT);
CREATE TABLE IF NOT EXISTS execution(id TEXT PRIMARY KEY, plan_id TEXT, step_index INTEGER, tool TEXT, status TEXT, result TEXT, retry_count INTEGER, compensated_at TEXT);
CREATE TABLE IF NOT EXISTS audit_log(id TEXT PRIMARY KEY, tenant_id TEXT, actor TEXT, event TEXT, target_type TEXT, target_id TEXT, detail TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS document(id TEXT PRIMARY KEY, tenant_id TEXT, title TEXT, body TEXT, kind TEXT);
"""

class DB:
    def __init__(self, path=":memory:"):
        self.conn = sqlite3.connect(path, check_same_thread=False, timeout=30)
        self.conn.row_factory = sqlite3.Row
        if path != ":memory:":
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA busy_timeout=30000")
        self.conn.executescript(SCHEMA)
    def execute(self, sql, params=()):
        cur = self.conn.execute(sql, params); self.conn.commit(); return cur
    def one(self, sql, params=()):
        r = self.conn.execute(sql, params).fetchone()
        return dict(r) if r else None
    def all(self, sql, params=()):
        return [dict(r) for r in self.conn.execute(sql, params).fetchall()]
    def audit(self, tenant_id, actor, event, target_type, target_id, detail=None):
        self.execute("INSERT INTO audit_log VALUES (?,?,?,?,?,?,?,?)",
                     (uid(), tenant_id, actor, event, target_type, target_id, json.dumps(detail or {}, ensure_ascii=False), now()))
