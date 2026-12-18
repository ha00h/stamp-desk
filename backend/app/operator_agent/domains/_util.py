"""Shared helpers for domain read responses."""
from typing import Optional


def filters_from_slots(slots: Optional[dict] = None) -> dict:
    slots = slots or {}
    filters = {}
    q = (slots.get("member_q") or slots.get("q") or slots.get("name") or "").strip()
    if q:
        filters["q"] = q
    status = (slots.get("status") or "").strip()
    if status:
        filters["status"] = status
    order_id = (slots.get("order_id") or "").strip()
    inquiry_id = (slots.get("inquiry_id") or "").strip()
    if order_id:
        filters["order_id"] = order_id
    if inquiry_id:
        filters["inquiry_id"] = inquiry_id
    return filters


def ask(intent: str, domain: str, message: str, missing, slots: dict):
    return {
        "ok": False,
        "mode": "ask",
        "intent": intent,
        "domain": domain,
        "message": message,
        "missing_slots": missing,
        "pending": {"intent": intent, "slots": slots},
    }


def ok_list(intent, domain, label, rows, cols, filters, meta, think):
    if think is not None:
        think.append(f"도메인={domain} · {meta.get('http')}")
        if filters:
            think.append(f"filters: {filters}")
        think.append(f"결과 {len(rows)}건")
    filt_bits = []
    if filters.get("q"):
        filt_bits.append(f"검색 '{filters['q']}'")
    if filters.get("status"):
        filt_bits.append(f"상태={filters['status']}")
    if filters.get("order_id"):
        filt_bits.append(f"주문={filters['order_id']}")
    if filters.get("inquiry_id"):
        filt_bits.append(f"문의={filters['inquiry_id']}")
    head = " · ".join(filt_bits)
    if intent.startswith("get_"):
        msg = f"{label} 1건을 가져왔습니다." if rows else f"{label}을(를) 찾지 못했습니다."
    elif head:
        msg = f"{head} 조건으로 {label} {len(rows)}건을 가져왔습니다."
    else:
        msg = f"{label} {len(rows)}건을 가져왔습니다."
    return {
        "ok": True,
        "mode": "read",
        "intent": intent,
        "domain": domain,
        "message": msg,
        "rows": rows,
        "columns": cols,
        "filters": filters,
        "query": meta,
        "catalog_source": "adapter",
        "trace": {
            "branch": "agent-read",
            "intent": intent,
            "source": "adapter",
            "domain": domain,
        },
    }


def fail(intent: str, err, think=None):
    if think is not None:
        think.append(f"도메인 조회 실패: {err}")
    return {
        "ok": False,
        "mode": "ask",
        "intent": intent,
        "message": f"{intent} 조회에 실패했습니다: {err}",
        "pending": None,
    }
