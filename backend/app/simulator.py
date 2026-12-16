"""Channel simulator: fake TalkTalk/Kakao/Coupang inquiries.

Real channel integration is separated behind adapters: each adapter converts a
channel payload into the common inquiry format. Swapping in a real partner API
means replacing the adapter, not the core.
"""
import random
from .db import uid, now
from .seed import TENANT, INQUIRIES

CHANNELS = ["talktalk", "kakao", "coupang"]

def adapt(channel, payload):
    """Channel payload -> common inquiry dict."""
    if channel == "talktalk":
        return {"channel": channel, "customer_ref": payload.get("user_id", "talktalk-user"),
                "body": payload.get("message", "")}
    if channel == "kakao":
        return {"channel": channel, "customer_ref": payload.get("sender", "kakao-user"),
                "body": payload.get("text", "")}
    if channel == "coupang":
        return {"channel": channel, "customer_ref": payload.get("buyer_id", "coupang-buyer"),
                "body": payload.get("inquiry_content", "")}
    return {"channel": "simulator", "customer_ref": payload.get("customer_ref", "sim-user"),
            "body": payload.get("body", "")}

def receive(db, channel, payload):
    data = adapt(channel, payload)
    iid = uid()
    db.execute("INSERT INTO inquiry VALUES (?,?,?,?,?,?,?,?,?,?,?)",
               (iid, TENANT, data["channel"], data["customer_ref"], data["body"],
                None, None, "received", None, now(), now()))
    db.audit(TENANT, "system", "inquiry_received", "inquiry", iid, {"channel": channel})
    return db.one("SELECT * FROM inquiry WHERE id=?", (iid,))

VARIATIONS = [
    "{body}", "{body} 부탁드려요", "안녕하세요, {body}", "{body} 빨리 부탁해요",
]

def burst(db, count=12, seed_value=None):
    """Overnight burst: generate `count` inquiries from demo scenarios with variations."""
    rng = random.Random(seed_value)
    created = []
    for i in range(count):
        channel, body, _category = INQUIRIES[i % len(INQUIRIES)]
        text = rng.choice(VARIATIONS).format(body=body)
        payloads = {
            "talktalk": {"user_id": f"tt-{i}", "message": text},
            "kakao": {"sender": f"kk-{i}", "text": text},
            "coupang": {"buyer_id": f"cp-{i}", "inquiry_content": text},
        }
        created.append(receive(db, channel, payloads[channel]))
    return created
