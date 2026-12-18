"""Shared helpers for domain read responses."""
from typing import Optional

# 한국어 컬럼 힌트 → 도메인 컬럼키
COLUMN_ALIASES = {
    "member": {
        "이름": "name",
        "성함": "name",
        "이메일": "email",
        "메일": "email",
        "등급": "grade",
        "포인트": "point",
        "적립": "point",
        "가입": "created_at",
        "등록일": "created_at",
    },
    "order": {
        "상태": "status",
        "고객": "customer_ref",
        "회원": "customer_ref",
        "합계": "total",
        "금액": "total",
        "총액": "total",
        "상품": "product_name",
        "상품명": "product_name",
        "운송장": "tracking_no",
        "송장": "tracking_no",
        "트래킹": "tracking_no",
        "주문일": "ordered_at",
        "일자": "ordered_at",
    },
    "inquiry": {
        "상태": "status",
        "고객": "customer_ref",
        "회원": "customer_ref",
        "제목": "title",
        "타이틀": "title",
        "내용": "body",
        "본문": "body",
        "답글": "answer",
        "답변": "answer",
        "회신": "answer",
        "채널": "channel",
        "문의일": "created_at",
        "일자": "created_at",
    },
}


def columns_hint_from_text(domain: str, text: str) -> list:
    """'이메일만', '상태와 금액만' 같은 문구에서 컬럼 힌트 추출.

    문의의 '답변이 필요한…'처럼 필터 문맥의 단어는 컬럼으로 좁히지 않는다.
    문의 도메인은 '만/컬럼/항목/필드'가 있을 때만 프로젝션한다.
    """
    t = text or ""
    if not t:
        return []
    aliases = COLUMN_ALIASES.get(domain) or {}
    hits = []
    for ko, col in aliases.items():
        if ko in t and col not in hits:
            hits.append(col)
    if not hits:
        return []
    explicit = any(k in t for k in ("만", "컬럼", "항목", "필드", "만 보여", "만 알려"))
    if explicit:
        return hits
    # 문의: '답변/상태'는 필터 단어로 자주 쓰이므로 기본 select 유지
    if domain == "inquiry":
        return []
    # 그 외: 단일 명확 요청만 — "회원 이메일 목록"
    if len(hits) == 1 and any(k in t for k in ("목록", "리스트", "보여", "알려", "가져와")):
        return hits
    return []


def resolve_columns(domain: str, slots: Optional[dict], text: str, normalize_fn, defaults) -> list:
    slots = slots or {}
    raw = slots.get("columns")
    if raw:
        return normalize_fn(raw)
    hinted = columns_hint_from_text(domain, text or "")
    if hinted:
        cols = list(hinted)
        if "id" in defaults and "id" not in cols:
            cols = ["id"] + cols
        return normalize_fn(cols)
    return normalize_fn(None)


def member_filters_from_slots(slots: Optional[dict] = None) -> dict:
    slots = slots or {}

    def _int(key):
        v = slots.get(key)
        if v in (None, "", 0, "0"):
            return 0
        try:
            return int(str(v).replace(",", ""))
        except (TypeError, ValueError):
            return 0

    return {
        "q": (slots.get("member_q") or slots.get("q") or "").strip(),
        "email": (slots.get("email") or "").strip(),
        "name_like": (slots.get("name_like") or "").strip(),
        "grade": (slots.get("grade") or "").strip(),
        "min_point": _int("min_point"),
        "max_point": _int("max_point"),
        "point_lt": _int("point_lt"),
        "point_gt": _int("point_gt"),
    }


def order_filters_from_slots(slots: Optional[dict] = None) -> dict:
    slots = slots or {}

    def _int(key):
        v = slots.get(key)
        if v in (None, "", 0, "0"):
            return 0
        try:
            return int(str(v).replace(",", ""))
        except (TypeError, ValueError):
            return 0

    return {
        "q": (slots.get("order_q") or slots.get("q") or "").strip(),
        "status": (slots.get("status") or "").strip(),
        "order_id": (slots.get("order_id") or "").strip(),
        "customer_ref": (slots.get("customer_ref") or "").strip(),
        "tracking_no": (slots.get("tracking_no") or "").strip(),
        "min_total": _int("min_total"),
        "max_total": _int("max_total"),
    }


def inquiry_filters_from_slots(slots: Optional[dict] = None) -> dict:
    slots = slots or {}
    out = {
        "q": (slots.get("inquiry_q") or slots.get("q") or "").strip(),
        "status": (slots.get("status") or "").strip(),
        "inquiry_id": (slots.get("inquiry_id") or "").strip(),
        "customer_ref": (slots.get("customer_ref") or "").strip(),
    }
    if "has_answer" in slots and slots.get("has_answer") is not None:
        out["has_answer"] = slots.get("has_answer")
    return out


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
        think.append(f"columns: {', '.join(cols)}")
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
    if filters.get("email"):
        filt_bits.append(f"이메일={filters['email']}")
    if filters.get("grade"):
        filt_bits.append(f"등급={filters['grade']}")
    if filters.get("min_point"):
        filt_bits.append(f"포인트≥{filters['min_point']}")
    if filters.get("max_point"):
        filt_bits.append(f"포인트≤{filters['max_point']}")
    if filters.get("point_lt"):
        filt_bits.append(f"포인트<{filters['point_lt']}")
    if filters.get("point_gt"):
        filt_bits.append(f"포인트>{filters['point_gt']}")
    if filters.get("min_total"):
        filt_bits.append(f"금액≥{filters['min_total']}")
    if filters.get("max_total"):
        filt_bits.append(f"금액≤{filters['max_total']}")
    if filters.get("tracking_no"):
        filt_bits.append(f"운송장={filters['tracking_no']}")
    if filters.get("customer_ref"):
        filt_bits.append(f"고객={filters['customer_ref']}")
    if "has_answer" in filters and filters.get("has_answer") is not None:
        filt_bits.append("답글있음" if filters.get("has_answer") else "답글없음")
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
