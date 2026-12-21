"""Agent-tab router for shop operations (not customer inquiry pipeline).

Domains: product, member, order, inquiry (shop APIs via adapter).

Branches:
  help  — how-to / capabilities: explain only, no plan, no execute offer
  read  — product/member/order/inquiry lookups: answer immediately
  write — product + inquiry answer / status updates: approval then adapter
  ask   — missing slots: clarify and wait for next turn
"""
import re
from typing import Iterator, List, Optional
from .. import adapter, help_playbook, service
from ..db import uid, now
from ..llm import chat_json, chat_text, iter_text_chunks
from ..seed import TENANT
from .domains import DOMAIN_READ_HANDLERS, DOMAIN_READ_INTENTS
from .domains import product as product_domain

READ_INTENTS = product_domain.READ_INTENTS + DOMAIN_READ_INTENTS
WRITE_INTENTS = product_domain.WRITE_INTENTS + (
    "answer_inquiry",
    "update_order_status",
    "update_inquiry_status",
)
PRODUCT_WRITE_INTENTS = product_domain.WRITE_INTENTS
ALL_INTENTS = READ_INTENTS + WRITE_INTENTS + ("unknown",)
HELP_TOPICS = help_playbook.HELP_TOPICS
HISTORY_MAX_TURNS = 12
HISTORY_MAX_CHARS = 6000

INTENT_SCHEMA = {
    "type": "object",
    "properties": {
        "mode": {"type": "string", "enum": ["act", "help"]},
        "intent": {"type": "string", "enum": list(ALL_INTENTS)},
        "topic": {"type": "string", "enum": list(HELP_TOPICS)},
        "name": {"type": "string"},
        "price": {"type": "integer"},
        "stock": {"type": "integer"},
        "delta": {"type": "integer"},
        "category": {"type": "string"},
        "description": {"type": "string"},
        "min_price": {"type": "integer"},
        "max_price": {"type": "integer"},
        "min_stock": {"type": "integer"},
        "max_stock": {"type": "integer"},
        "stock_lt": {"type": "integer"},
        "stock_gt": {"type": "integer"},
        # 1=공개, 0=비공개, -1=전체, 2=미지정(조회 필터 없음)
        "visible": {"type": "integer"},
        "order_id": {"type": "string"},
        "inquiry_id": {"type": "string"},
        "member_q": {"type": "string"},
        "grade": {"type": "string"},
        "min_point": {"type": "integer"},
        "max_point": {"type": "integer"},
        "point_lt": {"type": "integer"},
        "point_gt": {"type": "integer"},
        "order_q": {"type": "string"},
        "min_total": {"type": "integer"},
        "max_total": {"type": "integer"},
        "tracking_no": {"type": "string"},
        "inquiry_q": {"type": "string"},
        # 문의 답글 유무 필터: 1=있음, 0=없음, 2=미지정
        "has_answer": {"type": "integer"},
        "status": {"type": "string"},
        "answer": {"type": "string"},
    },
    "required": [
        "mode", "intent", "topic",
        "name", "price", "stock", "delta", "category", "description",
        "min_price", "max_price", "min_stock", "max_stock", "stock_lt", "stock_gt",
        "visible", "order_id", "inquiry_id", "member_q",
        "grade", "min_point", "max_point", "point_lt", "point_gt",
        "order_q", "min_total", "max_total", "tracking_no", "inquiry_q", "has_answer",
        "status", "answer",
    ],
    "additionalProperties": False,
}

SYSTEM = (
    "너는 쇼핑몰 운영 에이전트다. 고객 상담이 아니라 판매자 운영 요청만 다룬다.\n"
    "도메인: product(상품), member(회원), order(주문), inquiry(고객 문의).\n"
    "먼저 mode를 고른다.\n"
    "- help: 사용법·방법·어떻게·뭐 할 수 있어·어드민 절차·승인 의미 등 **설명만** 원할 때. "
    "실행(등록해줘/수정해/재고 알려줘)이 아니라 안내 질문.\n"
    "- act: 실제 조회·등록·수정·재고·비공개·삭제·회원/주문/문의 조회·답변을 **수행**하려는 요청.\n"
    "방법+실행이 한 문장에 있으면 mode=help만 선택한다(실행은 다음 턴).\n"
    "mode=help이면 topic을 고르고 intent는 unknown으로 둬도 된다.\n"
    "topic: register_product|update_product|adjust_stock|hide_product|delete_product|"
    "list_products|list_members|list_orders|list_inquiries|approval|shop_admin|capabilities|general\n"
    "mode=act이면 intent를 고른다.\n"
    "R(즉시 조회):\n"
    "- list_products / inventory / check_stock — 상품\n"
    "- list_members — 회원 목록\n"
    "- list_orders / get_order — 주문 목록·단건\n"
    "- list_inquiries / get_inquiry — 고객 문의 목록·단건\n"
    "C/U/D(승인 후):\n"
    "- register_product / update_product / adjust_stock / hide_product / delete_product\n"
    "- answer_inquiry — 문의 답변\n"
    "- update_order_status / update_inquiry_status — 상태 변경\n"
    "- unknown: 판단 불가\n"
    "대화 기록이 있으면 '그거/방금/그 주문' 등 지시어를 기록으로 해소한다.\n"
    "필드 규칙:\n"
    "- name: 실제 상품명만. 없으면 빈 문자열.\n"
    "- order_id / inquiry_id: 단건 조회·상태변경·답변에 쓰는 id. 없으면 빈 문자열.\n"
    "- member_q: 회원 검색어(이름·이메일). "
    "'문채원의 회원 정보' → member_q=문채원. "
    "'회원 정보/목록 가져와'처럼 대상이 없으면 빈 문자열. "
    "'정보','목록','현황'은 검색어가 아니다.\n"
    "- grade: 회원 등급 필터(VIP|골드|일반). 'VIP 회원' → grade=VIP.\n"
    "- min_point/max_point/point_lt/point_gt: 포인트 구간 필터. "
    "'포인트 2000 이상 회원' → min_point=2000.\n"
    "- order_q: 주문 검색어(고객명·운송장·상품명). '문채원의 주문' → order_q=문채원.\n"
    "- min_total/max_total: 주문 금액 구간. '5만원 이상 주문' → min_total=50000.\n"
    "- tracking_no: 운송장 번호. 없으면 빈 문자열.\n"
    "- inquiry_q: 문의 검색어(고객명·제목). '정도윤의 문의' → inquiry_q=정도윤. "
    "'답변이 필요한 문의'처럼 대상 고객이 없으면 빈 문자열. "
    "'글','필요','있어'는 검색어가 아니다.\n"
    "- status: 주문/문의 상태 필터 또는 변경 목표값. "
    "주문은 paid|shipped|delivered (결제완료·배송중·배송완료). "
    "문의는 open|answered (대기·미답변|답변완료). "
    "문의 답변 여부는 status와 answer(답글) 유무를 함께 본다. 없으면 빈 문자열.\n"
    "- has_answer: 문의 답글 유무 필터. 있음=1, 없음=0, 미지정=2.\n"
    "- answer: 문의에 남길 답변 본문(쓰기). 없으면 빈 문자열.\n"
    "- price/stock: 등록·수정 값만. 조회 필터에 쓰지 마라.\n"
    "- min_price/max_price/min_stock/max_stock/stock_lt/stock_gt/visible: 상품 목록 필터. "
    "visible: 공개=1, 비공개=0, 전체=-1, 미지정=2.\n"
    "- category / delta: 기존과 동일.\n"
    "'비공개 상품 보여줘'는 hide가 아니라 list_products+visible=0. "
    "'회원 목록'은 list_members, '주문 현황'은 list_orders, '문의 목록'은 list_inquiries."
)

HELP_SYSTEM = (
    "너는 쇼핑몰 운영을 돕는 비서다. 아래 안내만 근거로, 운영자가 편하게 들을 수 있는 말로 짧게 답한다.\n"
    "말투: ~요/~예요/~드릴게요처럼 자연스럽게. 시스템 안내문·명령조는 피한다.\n"
    "개발 용어는 쓰지 마라. 예: 어댑터, SQL, 슬롯, intent, API, DB, R, CRUD, 컬럼, 필터.\n"
    "질문이 필요한 정보를 물을 때만 필수·선택 목록을 답한다. 할 수 있는 일·방법을 물을 때는 그 목록을 억지로 붙이지 마라.\n"
    "형식(중요): 마크다운을 쓰지 마라. **, *, `, # 금지. "
    "목록은 반드시 줄바꿈 후 '- ' 로만 쓰고, 한 줄에 여러 '- '를 이어 붙이지 마라.\n"
    "금지: '안내에 없다', '명시되어 있지 않다', '안내할 수 없다'처럼 거절하기, "
    "등록/수정 실행, 승인 카드 생성, '지금 등록할까요?' 같은 실행 제안, "
    "안내에 없는 새 절차 창작, SQL 실행 주장.\n"
    "가능하면 안내에 있는 예시 문장 1개를 따옴표로 포함한다."
)

# R 전용: intent 확정 후 LLM이 filters/columns 스펙을 채움 (SQL은 참고용)
READ_SPEC_SCHEMA = {
    "type": "object",
    "properties": {
        "columns": {"type": "string"},
        "name_eq": {"type": "string"},
        "name_like": {"type": "string"},
        "min_price": {"type": "integer"},
        "max_price": {"type": "integer"},
        "min_stock": {"type": "integer"},
        "max_stock": {"type": "integer"},
        "stock_lt": {"type": "integer"},
        "stock_gt": {"type": "integer"},
        "category": {"type": "string"},
        "visible": {"type": "integer"},
        "sql_preview": {"type": "string"},
    },
    "required": [
        "columns", "name_eq", "name_like",
        "min_price", "max_price", "min_stock", "max_stock",
        "stock_lt", "stock_gt", "category", "visible", "sql_preview",
    ],
    "additionalProperties": False,
}

READ_SPEC_SYSTEM = (
    "너는 쇼핑몰 상품 조회 스펙 작성기다. SQL을 실행하지 말고 filters/columns만 채운다.\n"
    "이 스펙은 어댑터 GET /adapter/products 쿼리로 전달된다.\n"
    "columns: 보여줄 컬럼을 콤마로. 허용=id,name,price,stock,category,visible. "
    "사용자가 일부만 원하면 그것만(가능하면 id 포함). 전체 기본은 "
    "'id,name,price,stock,category,visible'.\n"
    "filters:\n"
    "- name_eq: 상품명 완전 일치 (예: '윙스팬이 상품명인')\n"
    "- name_like: 상품명 부분 일치\n"
    "- min_price/max_price, min_stock/max_stock, stock_lt/stock_gt, category\n"
    "- visible: 1=공개만, 0=비공개만, -1=전체, 2=미지정(기본 공개만)\n"
    "없으면 문자열은 '', 숫자는 0(visible만 미지정이면 2).\n"
    "sql_preview: 참고용 SELECT 한 줄(실행되지 않음). 스펙과 맞게 적어라.\n"
    "예: '재고와 상품명만' → columns='id,name,stock'\n"
    "예: '비공개 상품 보여줘' → visible=0\n"
    "예: '윙스팬이 상품명인 목록' → name_eq='윙스팬', columns 전체 또는 id,name,..."
)

ALLOWED_READ_COLS = ("id", "name", "price", "stock", "category", "visible")
DEFAULT_READ_COLS = ("id", "name", "price", "stock", "category", "visible")

NOISE_NAMES = {
    "새로운", "상품", "신규", "신상", "이거", "저거", "그거", "게임", "이름", "가격", "재고",
}

# 회원 검색어로 쓰면 안 되는 일반 명사·동사 조각
MEMBER_Q_STOP = {
    "목록", "리스트", "현황", "조회", "정보", "정보를", "정보가", "정보는",
    "데이터", "자료", "검색", "찾아", "찾아줘", "가져와", "가져와줘",
    "보여줘", "알려줘", "전부", "전체", "모든", "멤버", "고객", "회원",
    "등급", "포인트", "이름", "이메일", "메일",
}
ORDER_Q_STOP = {
    "목록", "리스트", "현황", "조회", "정보", "내역", "내역을", "검색",
    "찾아", "찾아줘", "가져와", "가져와줘", "보여줘", "알려줘",
    "전부", "전체", "모든", "주문", "오더", "상태", "금액", "합계",
}
INQUIRY_Q_STOP = {
    "목록", "리스트", "현황", "조회", "정보", "게시판", "게시글", "검색",
    "찾아", "찾아줘", "가져와", "가져와줘", "보여줘", "알려줘",
    "전부", "전체", "모든", "문의", "상담", "상태", "제목", "내용",
    "대기", "미답변", "답변", "답변완료", "답글", "글", "글이", "글은", "글에",
    "필요", "필요한", "있어", "있나요", "있을까", "있나", "있는지",
}
INQUIRY_STATUS_WORDS = (
    ("답변완료", "answered"),
    ("답글완료", "answered"),
    ("처리완료", "answered"),
    ("미답변", "open"),
    ("미처리", "open"),
    ("답글없", "open"),
    ("answered", "answered"),
    ("open", "open"),
    ("대기", "open"),
    ("신규", "open"),
)
# 주문 상태 한국어 → 샵 코드 (adapter.orders.STATUS_ALIASES 와 맞춤)
ORDER_STATUS_WORDS = (
    ("배송완료", "delivered"),
    ("배달완료", "delivered"),
    ("배송중", "shipped"),
    ("출고완료", "shipped"),
    ("발송완료", "shipped"),
    ("결제완료", "paid"),
    ("입금완료", "paid"),
    ("delivered", "delivered"),
    ("shipped", "shipped"),
    ("paid", "paid"),
    ("출고", "shipped"),
    ("발송", "shipped"),
    ("결제", "paid"),
)

HELP_HINT_RE = re.compile(
    r"(방법|어떻게|사용법|절차|뭐\s*할\s*수\s*있|할\s*수\s*있는\s*일|도와줘|"
    r"설명(?:해|해\s*줘)?|가이드|어드민|관리자|"
    r"어떤\s*정보|정보가\s*필요|필요하|알려면|하려고\s*하는데)"
)
ACT_HINT_RE = re.compile(
    r"(등록해|수정해|바꿔|올려|줄여|숨겨|비공개|삭제|지워|없애|가져와|보여줘|리스트|"
    r"재고\s*알려|원으로|개로\s*등록)"
)
HELP_REFUSAL_RE = re.compile(
    r"(명시되어\s*있지\s*않|플레이북에는.{0,24}없|안내에.{0,16}없|안내할\s*수\s*없|"
    r"근거에\s*따라.{0,20}없|구체적인\s*정보\s*목록.{0,12}없)"
)


def _normalize_history(history) -> List[dict]:
    """Keep last N user/assistant text turns within char budget."""
    if not history or not isinstance(history, list):
        return []
    out = []
    for item in history:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        content = (item.get("content") or "").strip()
        if role not in ("user", "assistant") or not content:
            continue
        out.append({"role": role, "content": content[:800]})
    out = out[-HISTORY_MAX_TURNS:]
    total = 0
    trimmed = []
    for turn in reversed(out):
        total += len(turn["content"])
        if total > HISTORY_MAX_CHARS and trimmed:
            break
        trimmed.append(turn)
    trimmed.reverse()
    return trimmed


def _history_block(history: List[dict]) -> str:
    if not history:
        return ""
    lines = []
    for t in history:
        label = "사용자" if t["role"] == "user" else "어시스턴트"
        lines.append(f"{label}: {t['content']}")
    return "최근 대화:\n" + "\n".join(lines) + "\n\n"


def _extract_user_message(text: str, history: List[dict]) -> str:
    block = _history_block(history)
    if not block:
        return text
    return block + f"현재 요청: {text}"


def _rule_help_topic(text: str) -> Optional[str]:
    """Keyword help fallback. Returns topic or None if not clearly help."""
    t = text.strip()
    if not t:
        return None
    # clear act verbs without how-to → not help
    if ACT_HINT_RE.search(t) and not HELP_HINT_RE.search(t):
        return None
    if not HELP_HINT_RE.search(t) and "뭐 할" not in t:
        return None
    if any(k in t for k in ("뭐 할 수", "할 수 있")) and not any(
        k in t for k in ("등록", "추가", "수정", "재고")
    ):
        return "capabilities"
    if any(k in t for k in ("어드민", "관리자", "어드민에서")):
        return "shop_admin"
    if any(k in t for k in ("승인", "처리안")):
        return "approval"
    if any(k in t for k in ("등록", "추가")):
        return "register_product"
    if any(k in t for k in ("수정", "변경", "바꿔")):
        return "update_product"
    if "재고" in t and any(k in t for k in ("방법", "어떻게", "조정")):
        return "adjust_stock"
    if any(k in t for k in ("삭제", "지워", "없애")):
        return "delete_product"
    if any(k in t for k in ("비공개", "숨김", "숨겨")):
        return "hide_product"
    if any(k in t for k in ("회원", "멤버")):
        return "list_members"
    if any(k in t for k in ("주문", "오더")):
        return "list_orders"
    if any(k in t for k in ("문의", "상담")):
        return "list_inquiries"
    if any(k in t for k in ("조회", "목록", "리스트", "필터")):
        return "list_products"
    return "general"


def _refine_help_topic(text: str, topic: str) -> str:
    """Prefer concrete CRUD topic over general/capabilities when keywords match."""
    hinted = _rule_help_topic(text)
    if hinted and hinted not in ("general", "capabilities"):
        return hinted
    if topic in ("general", "capabilities") and any(k in text for k in ("등록", "추가")):
        return "register_product"
    return topic if topic in HELP_TOPICS else "general"


def _catalog_from_adapter(filters=None):
    """Shop live catalog. Returns rows or raises. filters → adapter query/SQL."""
    rows, _meta = adapter.list_products(filters)
    out = []
    for p in rows:
        out.append({
            "id": p.get("id"),
            "name": p.get("name") or "",
            "price": int(p.get("price") or 0),
            "stock": int(p.get("stock") or 0),
            "category": p.get("category") or "",
        })
    out.sort(key=lambda r: len(r["name"]), reverse=True)
    return out


def _known_products(db):
    """Prefer 한판 즐겨봐 adapter catalog; fall back to local seed DB."""
    try:
        rows = _catalog_from_adapter()
        if rows:
            return rows
    except adapter.AdapterError:
        pass
    return db.all("SELECT id, name, price, stock, category FROM product ORDER BY length(name) DESC")


def _catalog_source(db, filters=None):
    """Load catalog. With filters, prefer adapter query; else full catalog for name match."""
    try:
        if filters:
            rows, meta = adapter.list_products(filters)
            mapped = [{
                "id": p.get("id"),
                "name": p.get("name") or "",
                "price": int(p.get("price") or 0),
                "stock": int(p.get("stock") or 0),
                "category": p.get("category") or "",
            } for p in rows]
            return mapped, "adapter", meta
        rows = _catalog_from_adapter()
        if rows:
            return rows, "adapter", {
                "http": f"GET {adapter.product_list_path()}",
                "sql": adapter.product_list_sql(),
                "filters": {},
            }
    except adapter.AdapterError:
        pass
    sql = adapter.local_product_sql(filters)
    return db.all(sql), "db", {
        "http": "(local db)",
        "sql": sql,
        "filters": adapter.normalize_filters(filters),
    }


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
    # 도메인 조회 (상품보다 구체 키워드 우선)
    if any(k in t for k in ("회원", "멤버", "고객 목록", "가입자")) and any(
        k in t
        for k in (
            "목록", "리스트", "보여", "알려", "조회", "가져와", "검색",
            "찾아", "정보", "등급", "포인트", "VIP", "골드", "일반",
        )
    ):
        return "list_members"
    if re.search(r"주문\s*(번호|id|ID)?\s*[:#]?\s*([A-Za-z0-9\-_]{4,})", t) or (
        "주문" in t and any(k in t for k in ("상세", "단건", "찾아", "조회해")) and re.search(r"[A-Za-z0-9\-_]{6,}", t)
    ):
        return "get_order"
    if any(k in t for k in ("주문", "오더")) and (
        any(
            k in t
            for k in (
                "목록", "리스트", "현황", "내역", "보여", "알려", "조회", "가져와",
                "배송", "결제", "출고", "발송",
            )
        )
        or re.search(r"[가-힣A-Za-z0-9]{2,}\s*의\s*.{0,16}주문", t)
    ):
        return "list_orders"
    # 답글/답변 쓰기 — 목록 조회보다 먼저 (「답글」만으로 list에 빨려가지 않게)
    if ("문의" in t or "상담" in t) and any(
        k in t
        for k in (
            "답변해", "답장해", "회신해", "답글 달", "답글달", "답변 남",
            "라고 답", "이라고 답", "답변을 달", "답글을 달",
        )
    ) and not any(k in t for k in ("방법", "어떻게", "답변완료", "미답변", "답변이 필요", "답글이 필요")):
        return "answer_inquiry"
    if (
        ("문의" in t or "상담" in t)
        and any(k in t for k in ("답변", "답장", "회신", "답글"))
        and re.search(r"(답변|답장|회신|답글).{0,8}(해|달|남겨|작성)", t)
        and not any(
            k in t
            for k in (
                "방법", "어떻게", "답변완료", "미답변", "답변이 필요",
                "목록", "리스트", "현황", "보여", "알려", "조회", "가져와",
            )
        )
    ):
        return "answer_inquiry"
    if ("문의" in t or "상담" in t or "게시판" in t) and (
        any(
            k in t
            for k in (
                "목록", "리스트", "현황", "보여", "알려", "조회", "가져와",
                "대기", "미답변", "답변완료", "게시", "필요", "있어",
            )
        )
        or re.search(r"[가-힣A-Za-z0-9]{2,}\s*의\s*.{0,16}문의", t)
        or re.search(r"답변(?:이|을|가)?\s*필요|답글(?:이|을|가)?\s*필요", t)
        or re.search(r"답글\s*(?:있|없)", t)
    ):
        return "list_inquiries"
    # 가격 필터 조회: "50000원 보다 비싼 상품만 보여줘"
    if re.search(r"\d[\d,]*\s*원", t) and any(
        k in t for k in ("이상", "이하", "보다 비", "보다 싼", "초과", "미만", "비싼", "싼 ")
    ) and any(k in t for k in ("보여", "상품", "리스트", "목록", "조회", "필터", "알려")):
        return "list_products"
    # 재고 조건 조회: "재고가 10개 미만인 상품의 이름만 알려줘"
    if re.search(r"재고.{0,12}\d+", t) and any(
        k in t for k in ("미만", "이하", "이상", "초과", "보다 적", "보다 많", "부족한")
    ) and any(k in t for k in ("상품", "목록", "리스트", "보여", "알려", "이름", "조회", "필터")):
        return "list_products"
    # 공개/비공개 목록 조회 — hide_product(쓰기)보다 먼저
    if re.search(
        r"(비공개|숨긴|숨김|공개)\s*(상품|목록|리스트|만)|"
        r"(공개|비공개).{0,6}(모두|전체)|전체\s*상품",
        t,
    ) and any(
        k in t for k in ("보여", "알려", "목록", "리스트", "조회", "가져와", "뭐", "어떤", "상품")
    ) and not re.search(r"(비공개|숨김)\s*(로|으로)|숨겨\s*줘|숨겨줘", t):
        return "list_products"
    if any(k in t for k in ("리스트", "목록", "전체 상품", "상품 보여", "상품 가져와", "상품 현황", "만 보여", "이름만")):
        return "list_products"
    if any(k in t for k in ("재고 현황", "재고 리스트", "인벤토리", "재고 알려", "재고 보여")):
        return "inventory"
    if "품절" in t and not _match_product_name(t, products):
        return "inventory"
    if any(k in t for k in ("삭제", "지워", "없애줘", "없애")):
        return "delete_product"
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
    "order_id": "어떤 주문인지",
    "inquiry_id": "어떤 문의인지",
    "status": "상태",
    "answer": "답변 내용",
}


def _clean_product_name(name: str) -> str:
    name = (name or "").strip()
    name = re.sub(r"^(은|는|이|가)\s+", "", name)
    name = re.sub(r"(?:이야|예요|에요|입니다|인데요|인데|임|야)$", "", name).strip()
    name = re.sub(r"^(상품\s*)+", "", name).strip()
    if name in NOISE_NAMES:
        return ""
    return name


def _sanitize_member_q(q: str) -> str:
    token = (q or "").strip()
    if not token:
        return ""
    bare = re.sub(r"[은는이가을를의만]$", "", token)
    if token in MEMBER_Q_STOP or bare in MEMBER_Q_STOP:
        return ""
    if len(token) < 2:
        return ""
    return token


def _sanitize_inquiry_q(q: str) -> str:
    token = (q or "").strip()
    if not token:
        return ""
    bare = re.sub(r"[은는이가을를의만]$", "", token)
    if token in INQUIRY_Q_STOP or bare in INQUIRY_Q_STOP:
        return ""
    if len(token) < 2:
        return ""
    if any(alias in token for alias, _ in INQUIRY_STATUS_WORDS):
        return ""
    return token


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
    if intent in ("hide_product", "delete_product"):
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
    if intent == "get_order":
        if not (args.get("order_id") or "").strip():
            missing.append("order_id")
        return missing
    if intent == "get_inquiry":
        if not (args.get("inquiry_id") or "").strip():
            missing.append("inquiry_id")
        return missing
    if intent == "answer_inquiry":
        if not (args.get("inquiry_id") or "").strip():
            missing.append("inquiry_id")
        if not (args.get("answer") or "").strip():
            missing.append("answer")
        return missing
    if intent == "update_order_status":
        if not (args.get("order_id") or "").strip():
            missing.append("order_id")
        if not (args.get("status") or "").strip():
            missing.append("status")
        return missing
    if intent == "update_inquiry_status":
        if not (args.get("inquiry_id") or "").strip():
            missing.append("inquiry_id")
        if not (args.get("status") or "").strip():
            missing.append("status")
        return missing
    return missing


def _draft_fields(intent: str) -> list:
    """UI field schema for the right-hand write draft card."""
    if intent == "register_product":
        return [
            {"key": "name", "label": "상품명", "type": "text", "required": True,
             "placeholder": "예: 윙스팬"},
            {"key": "price", "label": "가격 (원)", "type": "number", "required": True,
             "placeholder": "예: 55000"},
            {"key": "stock", "label": "재고", "type": "number", "required": True,
             "placeholder": "예: 10"},
            {"key": "category", "label": "카테고리", "type": "text", "required": False,
             "placeholder": "예: 가족"},
        ]
    if intent == "update_product":
        return [
            {"key": "product_name", "label": "대상 상품명", "type": "text", "required": True,
             "placeholder": "예: 윙스팬"},
            {"key": "price", "label": "새 가격 (원)", "type": "number", "required": False,
             "placeholder": "바꿀 가격"},
            {"key": "new_name", "label": "새 상품명", "type": "text", "required": False,
             "placeholder": "이름 변경 시"},
            {"key": "description", "label": "설명", "type": "text", "required": False,
             "placeholder": "설명 변경 시"},
        ]
    if intent == "adjust_stock":
        return [
            {"key": "name", "label": "상품명", "type": "text", "required": True,
             "placeholder": "예: 캐스캐디아"},
            {"key": "delta", "label": "재고 증감", "type": "number", "required": True,
             "placeholder": "예: +5 또는 -3"},
        ]
    if intent == "hide_product":
        return [
            {"key": "name", "label": "상품명", "type": "text", "required": True,
             "placeholder": "비공개할 상품"},
        ]
    if intent == "delete_product":
        return [
            {"key": "name", "label": "상품명", "type": "text", "required": True,
             "placeholder": "삭제할 상품"},
        ]
    if intent == "answer_inquiry":
        return [
            {"key": "inquiry_id", "label": "문의 ID", "type": "text", "required": True,
             "placeholder": "문의 식별자 (고객명으로도 찾을 수 있음)"},
            {"key": "answer", "label": "답글", "type": "textarea", "required": True,
             "placeholder": "고객에게 보낼 답글"},
        ]
    if intent == "update_order_status":
        return [
            {"key": "order_id", "label": "주문 ID", "type": "text", "required": True,
             "placeholder": "주문 식별자"},
            {"key": "status", "label": "상태", "type": "text", "required": True,
             "placeholder": "예: paid, shipped, cancelled"},
        ]
    if intent == "update_inquiry_status":
        return [
            {"key": "inquiry_id", "label": "문의 ID", "type": "text", "required": True,
             "placeholder": "문의 식별자"},
            {"key": "status", "label": "상태", "type": "text", "required": True,
             "placeholder": "예: open, answered, closed"},
        ]
    return []


def _draft_slot_values(intent: str, args: dict, slots: Optional[dict] = None) -> dict:
    """Flatten known values for the draft card (only non-empty)."""
    src = {}
    src.update(slots or {})
    src.update(args or {})
    out = {}
    for f in _draft_fields(intent):
        key = f["key"]
        if key == "product_name":
            v = src.get("product_name") or src.get("name")
        elif key == "new_name":
            v = src.get("new_name")
            if not v and src.get("name") and src.get("product_name") and src["name"] != src["product_name"]:
                v = src.get("name")
        elif key == "name":
            v = src.get("name") or src.get("product_name")
        else:
            v = src.get(key)
        if v in ("", None):
            continue
        if key in ("price", "stock", "delta") and v == 0 and key != "stock":
            # 0 delta/price usually means unset; stock 0 can be intentional once set
            if key != "stock":
                continue
        out[key] = v
    return out


def _inquiry_draft_context(inquiry_row: Optional[dict] = None,
                           inquiry_id: Optional[str] = None) -> Optional[dict]:
    """Right-panel 문의 카드용 요약(제목·이름·시간·본문)."""
    row = inquiry_row
    iid = (inquiry_id or (row or {}).get("id") or "").strip()
    if not row and iid:
        try:
            row, _meta = adapter.get_inquiry(iid)
        except adapter.AdapterError:
            row = None
    if not row:
        return None
    return {
        "id": row.get("id") or iid,
        "title": row.get("title") or "",
        "customer_ref": row.get("customer_ref") or "",
        "created_at": row.get("created_at") or "",
        "body": row.get("body") or "",
        "status": row.get("status") or "",
        "answer": row.get("answer") or "",
    }


def _build_draft(intent: str, args: dict, slots: Optional[dict] = None,
                 missing: Optional[list] = None,
                 inquiry_row: Optional[dict] = None) -> dict:
    miss = missing if missing is not None else _missing_slot_keys(intent, args)
    draft = {
        "intent": intent,
        "slots": _draft_slot_values(intent, args, slots),
        "missing": miss,
        "fields": _draft_fields(intent),
    }
    if intent == "answer_inquiry":
        ctx = _inquiry_draft_context(
            inquiry_row,
            (args or {}).get("inquiry_id") or (slots or {}).get("inquiry_id"),
        )
        if ctx:
            draft["inquiry"] = ctx
    return draft


def _draft_ask_message(intent: str, args: dict, missing: list) -> str:
    """Short ask pointing at the right-hand draft card."""
    labels = {
        "register_product": "상품 등록",
        "update_product": "상품 수정",
        "adjust_stock": "재고 조정",
        "hide_product": "상품 비공개",
        "delete_product": "상품 삭제",
        "answer_inquiry": "문의 답글",
        "update_order_status": "주문 상태",
        "update_inquiry_status": "문의 상태",
    }
    title = labels.get(intent, "요청")
    known = []
    slots = _draft_slot_values(intent, args)
    if slots.get("name") or slots.get("product_name"):
        known.append(f"상품 '{slots.get('name') or slots.get('product_name')}'")
    if slots.get("price"):
        known.append(f"가격 {int(slots['price']):,}원")
    if "stock" in slots and slots.get("stock") is not None:
        known.append(f"재고 {slots['stock']}개")
    if slots.get("delta"):
        known.append(f"증감 {slots['delta']}")
    if slots.get("answer"):
        known.append("답글 본문")
    head = f"{', '.join(known)}까지 반영했어요. " if known else ""
    if intent == "answer_inquiry":
        if missing:
            miss_labels = [_SLOT_LABELS.get(m, m) for m in missing]
            return (
                f"{head}문의 답글 초안을 오른쪽 카드에 열어 두었어요. "
                f"아직 {', '.join(miss_labels)}를 알려 주시면 돼요. "
                "카드에서 확인하신 뒤 답변달기를 눌러 주세요."
            )
        return (
            f"{head}문의 답글 초안을 오른쪽 카드에 열어 두었어요. "
            "내용을 확인하신 뒤 답변달기를 누르면 승인 카드를 올려 드릴게요."
        )
    if missing:
        miss_labels = [_SLOT_LABELS.get(m, m) for m in missing]
        return (
            f"{head}{title} 초안을 오른쪽 카드에 열어 두었어요. "
            f"아직 {', '.join(miss_labels)}를 알려 주시면 돼요. "
            "카드에서 채워 주신 뒤 생성해 주세요."
        )
    return (
        f"{head}{title} 초안을 오른쪽 카드에 열어 두었어요. "
        "내용을 확인하신 뒤 생성해 주세요."
    )


def _example_for_missing(intent: str, missing: list) -> str:
    """예시는 아직 비어 있는 슬롯만 — 이미 확인된 값은 넣지 않음."""
    miss = set(missing or [])
    if intent == "register_product":
        parts = []
        if "name" in miss:
            parts.append("윙스팬")
        if "price" in miss:
            parts.append("42000원")
        if "stock" in miss:
            parts.append("재고 10개")
        return f"예: {' '.join(parts)}" if parts else "이어서 말씀해 주세요."
    if intent == "adjust_stock":
        parts = []
        if "name" in miss:
            parts.append("캐스캐디아")
        if "delta" in miss:
            parts.append("재고 +5")
        return f"예: {' '.join(parts)}" if parts else "이어서 말씀해 주세요."
    if intent == "update_product":
        parts = []
        if "name" in miss:
            parts.append("아크 노바")
        if "update_fields" in miss:
            parts.append("가격 79000원으로")
        return f"예: {' '.join(parts)}" if parts else "이어서 말씀해 주세요."
    if intent == "hide_product":
        return "예: 아크 노바 비공개로 해줘" if "name" in miss else "이어서 말씀해 주세요."
    if intent == "delete_product":
        return "예: 아크 노바 삭제해줘" if "name" in miss else "이어서 말씀해 주세요."
    if intent == "check_stock":
        return "예: 브라스 재고 있어?" if "name" in miss else "이어서 말씀해 주세요."
    return "이어서 말씀해 주세요."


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
        need = ", ".join(miss_labels)
        return (
            f"{head}아직 {need}를 알려 주시면 돼요. "
            f"{_example_for_missing(intent, missing)}"
        )

    if len(text.strip()) <= 4:
        return "무엇을 도와드릴까요? 상품 목록, 재고, 등록, 재고 조정처럼 편하게 말씀해 주세요."
    return (
        "운영 요청으로 들었어요. 예를 들면 '상품 목록 보여줘', "
        "'윙스팬 55000원 재고 10개로 등록해줘', '캐스캐디아 재고 +5'처럼 말씀해 주시면 바로 도와드릴게요."
    )


def _list_filters_from_slots(slots: Optional[dict] = None) -> dict:
    """Slots → adapter/SQL filter dict. 0 means unset except max_stock=0 (품절)."""
    slots = slots or {}
    f = {}
    for k in ("min_price", "max_price", "min_stock", "stock_gt"):
        v = slots.get(k)
        if v in (None, "", 0, "0"):
            continue
        try:
            f[k] = int(v)
        except (TypeError, ValueError):
            continue
    v = slots.get("max_stock")
    if v is not None and v != "":
        try:
            f["max_stock"] = int(v)
        except (TypeError, ValueError):
            pass
    v = slots.get("stock_lt")
    if v not in (None, "", 0, "0"):
        try:
            f["stock_lt"] = int(v)
        except (TypeError, ValueError):
            pass
    cat = (slots.get("category") or "").strip()
    if cat:
        f["category"] = cat
    vis = slots.get("visible")
    if vis is not None and vis != "" and vis != 2:
        try:
            n = int(vis)
            if n in (0, 1, -1):
                f["visible"] = n
        except (TypeError, ValueError):
            pass
    return f


def _filter_summary(filters: Optional[dict] = None) -> str:
    f = adapter.normalize_filters(filters) if filters else {}
    # also accept slot-shaped dicts
    if not f and filters:
        f = _list_filters_from_slots(filters)
        f = {**f, **adapter.normalize_filters({
            k: filters.get(k) for k in ("name_eq", "name_like") if filters.get(k)
        })}
    parts = []
    if f.get("name_eq"):
        parts.append(f"상품명={f['name_eq']}")
    if f.get("name_like"):
        parts.append(f"상품명~{f['name_like']}")
    if f.get("visible") == 0:
        parts.append("비공개")
    elif f.get("visible") == 1:
        parts.append("공개")
    elif f.get("visible") == -1:
        parts.append("전체(공개+비공개)")
    if "min_price" in f:
        parts.append(f"{f['min_price']:,}원 이상")
    if "max_price" in f:
        parts.append(f"{f['max_price']:,}원 이하")
    if "min_stock" in f:
        parts.append(f"재고 {f['min_stock']}개 이상")
    if "max_stock" in f:
        parts.append(f"재고 {f['max_stock']}개 이하")
    if "stock_lt" in f:
        parts.append(f"재고 {f['stock_lt']}개 미만")
    if "stock_gt" in f:
        parts.append(f"재고 {f['stock_gt']}개 초과")
    if "category" in f:
        parts.append(f"카테고리 {f['category']}")
    return " · ".join(parts)


_PRODUCT_COL_LABELS = {
    "name": "상품명",
    "price": "가격",
    "stock": "재고",
    "category": "카테고리",
    "visible": "공개 여부",
}


def _filter_summary_human(filters: Optional[dict] = None) -> str:
    f = adapter.normalize_filters(filters) if filters else {}
    if not f and filters:
        f = _list_filters_from_slots(filters)
        f = {**f, **adapter.normalize_filters({
            k: filters.get(k) for k in ("name_eq", "name_like") if filters.get(k)
        })}
    parts = []
    if f.get("name_eq"):
        parts.append(f"'{f['name_eq']}'")
    if f.get("name_like"):
        parts.append(f"이름에 '{f['name_like']}'가 들어간")
    if f.get("visible") == 0:
        parts.append("비공개")
    elif f.get("visible") == 1:
        parts.append("공개")
    elif f.get("visible") == -1:
        parts.append("전체")
    if "min_price" in f:
        parts.append(f"{f['min_price']:,}원 이상")
    # LLM이 미지정을 아주 큰 상한으로 채우는 경우가 있어, 실제 조건만 말한다
    if "max_price" in f and int(f["max_price"]) < 100_000_000:
        parts.append(f"{f['max_price']:,}원 이하")
    if "min_stock" in f:
        parts.append(f"재고 {f['min_stock']}개 이상")
    if "max_stock" in f and int(f["max_stock"]) < 100_000:
        parts.append(f"재고 {f['max_stock']}개 이하")
    if "stock_lt" in f:
        parts.append(f"재고 {f['stock_lt']}개 미만")
    if "stock_gt" in f:
        parts.append(f"재고 {f['stock_gt']}개 초과")
    if "category" in f:
        parts.append(f"{f['category']} 카테고리")
    return " ".join(parts)


def _normalize_read_spec(out: Optional[dict], intent: str, slots: Optional[dict], name: str = "") -> dict:
    """LLM 스펙 → 검증된 filters/columns (+ 참고 SQL)."""
    slots = slots or {}
    slot_filters = _list_filters_from_slots(slots) if intent in ("list_products", "inventory", "check_stock") else {}
    filters = dict(slot_filters)

    if out:
        for k in ("min_price", "max_price", "min_stock", "max_stock", "stock_lt", "stock_gt"):
            v = out.get(k)
            if v in (None, "", 0, "0"):
                continue
            try:
                filters[k] = int(v)
            except (TypeError, ValueError):
                continue
        for k in ("name_eq", "name_like", "category"):
            s = str(out.get(k) or "").strip()
            if s:
                filters[k] = s
        vis = out.get("visible")
        if vis is not None and vis != "" and vis != 2:
            try:
                n = int(vis)
                if n in (0, 1, -1):
                    filters["visible"] = n
            except (TypeError, ValueError):
                pass
        columns = adapter.normalize_columns(out.get("columns") or "")
        sql_preview = str(out.get("sql_preview") or "").strip()
    else:
        columns = list(DEFAULT_READ_COLS)
        sql_preview = ""

    # check_stock은 상품명 힌트를 name_eq로 보완
    hint = (name or slots.get("name") or "").strip()
    if intent == "check_stock" and hint and "name_eq" not in filters and "name_like" not in filters:
        filters["name_eq"] = hint

    filters = adapter.normalize_filters(filters)
    columns = adapter.normalize_columns(columns)
    if "visible" in filters and "visible" not in columns:
        columns = list(columns) + ["visible"]
    ref_sql = adapter.product_list_sql(filters, columns)
    return {
        "filters": filters,
        "columns": columns,
        "sql_preview": sql_preview or ref_sql,
        "sql_ref": ref_sql,
    }


def _llm_read_spec(text: str, intent: str, slots: Optional[dict], name: str = "") -> Optional[dict]:
    """LLM이 R용 filters/columns(+참고 SQL) 작성."""
    slot_bits = _slot_summary(slots or {})
    user = (
        f"intent: {intent}\n"
        f"상품명 힌트: {name or '(없음)'}\n"
        f"슬롯: {slot_bits}\n"
        f"사용자 요청: {text}"
    )
    return chat_json(READ_SPEC_SYSTEM, user, READ_SPEC_SCHEMA)


def _project_rows(rows: list, columns: list) -> list:
    """Keep id for UI keys even if not requested; expose only requested cols (+id)."""
    show = list(columns)
    if "id" not in show:
        show = ["id"] + show
    out = []
    for r in rows:
        item = {}
        for c in show:
            if c in r:
                item[c] = r[c]
            elif c == "id":
                item["id"] = r.get("id") or r.get("name") or ""
        if "price" in item and item["price"] is not None:
            item["price"] = int(item["price"])
        if "stock" in item and item["stock"] is not None:
            item["stock"] = int(item["stock"])
        out.append(item)
    return out


def _do_read(
    db,
    intent: str,
    name: str = "",
    slots: Optional[dict] = None,
    think: Optional[list] = None,
    text: str = "",
):
    # 1) LLM이 filters/columns 채움 (SQL은 참고)
    raw_spec = _llm_read_spec(text or name, intent, slots, name=name)
    if raw_spec:
        if think is not None:
            think.append("LLM 조회 스펙(filters/columns) 수신")
    else:
        if think is not None:
            think.append("LLM 조회 스펙 실패 → 슬롯/기본값으로 진행")

    # check_stock / 목록에서 이름 힌트를 name_eq로 쓰기 쉽게
    spec = _normalize_read_spec(raw_spec, intent, slots, name=name)
    # 목록인데 사용자 문구에 상품명 완전일치 뉘앙스
    req = text or ""
    if intent == "list_products" and name and "name_like" not in spec["filters"]:
        if any(k in req for k in ("상품명인", "이름이", "이란 상품", "라는 상품")):
            spec["filters"]["name_eq"] = name
            spec["filters"] = adapter.normalize_filters(spec["filters"])
            spec["sql_ref"] = adapter.product_list_sql(spec["filters"], spec["columns"])
            if not raw_spec or not str(raw_spec.get("sql_preview") or "").strip():
                spec["sql_preview"] = spec["sql_ref"]

    filters = spec["filters"]
    columns = spec["columns"]

    if think is not None:
        think.append(f"filters: {filters or '{}'}")
        think.append(f"columns: {', '.join(columns)}")
        think.append(f"참고 SQL: {spec['sql_preview']}")
        if spec["sql_preview"] != spec["sql_ref"]:
            think.append(f"어댑터 기준 SQL: {spec['sql_ref']}")

    # 2) 어댑터로 검증된 스펙 전달 (샵이 SQL 조립). 무시 시 클라이언트 보정.
    rows, src, meta = [], "db", None
    try:
        a_rows, a_meta = adapter.list_products(filters or None, columns)
        rows = []
        for p in a_rows:
            try:
                vis = int(p.get("visible") if p.get("visible") is not None else 1)
            except (TypeError, ValueError):
                vis = 1
            rows.append({
                "id": p.get("id"),
                "name": p.get("name") or "",
                "price": int(p.get("price") or 0),
                "stock": int(p.get("stock") or 0),
                "category": p.get("category") or "",
                "visible": vis,
            })
        src = "adapter"
        meta = {
            **(a_meta or {}),
            "sql_preview": spec["sql_preview"],
            "sql": spec["sql_ref"],
            "columns": columns,
            "filters": filters,
        }
        if think is not None:
            think.append(f"어댑터 요청: {meta.get('http')}")
            if a_meta and a_meta.get("raw_count") is not None and a_meta.get("raw_count") != a_meta.get("count"):
                think.append(
                    f"어댑터 원본 {a_meta['raw_count']}건 → 스펙 보정 후 {a_meta['count']}건"
                )
    except adapter.AdapterError:
        sql = adapter.local_product_sql(filters, columns)
        try:
            rows = db.all(sql)
            src = "db"
            meta = {
                "http": "(local db)",
                "sql": sql,
                "sql_preview": spec["sql_preview"],
                "columns": columns,
                "filters": filters,
            }
            if think is not None:
                think.append(f"어댑터 불가 → 로컬 SQL: {sql}")
        except Exception as e:
            if think is not None:
                think.append(f"로컬 조회 실패: {e}")
            rows, src, meta = _catalog_source(db, filters=filters or None)
            if meta is not None:
                meta = {**meta, "columns": columns, "sql_preview": spec["sql_preview"]}

    # 로컬 DB에는 visible 컬럼이 없음 → 기본 공개(1)로 채움
    for r in rows or []:
        if "visible" not in r or r.get("visible") is None:
            r["visible"] = 1

    if rows and rows[0].get("name") is not None:
        rows = sorted(rows, key=lambda r: r.get("name") or "")

    display_cols = list(columns)
    if think is not None:
        think.append(f"표시 컬럼: {', '.join(display_cols)}")

    if intent == "check_stock":
        products = _project_rows(rows, display_cols)
        hit = next((p for p in products if p.get("name") == name), None)
        if not hit and name:
            raw_hit = next((p for p in rows if p.get("name") == name), None)
            if raw_hit:
                hit = _project_rows([raw_hit], display_cols)[0]
        if not hit and products and filters.get("name_eq"):
            hit = products[0] if len(products) == 1 else None
        if not hit:
            return {
                "ok": False,
                "mode": "ask",
                "intent": intent,
                "message": f"'{name}' 상품은 찾지 못했어요. 상품명을 한 번만 다시 알려 주시겠어요?",
                "trace": {"branch": "agent-ask", "intent": intent, "source": src},
            }
        stock = hit.get("stock")
        price = hit.get("price")
        msg = f"{hit.get('name', name)} 재고는 {stock}개예요."
        if price is not None:
            msg += f" 가격은 {int(price):,}원이에요."
        return {
            "ok": True,
            "mode": "read",
            "intent": intent,
            "message": msg,
            "products": [hit],
            "columns": display_cols,
            "filters": filters,
            "catalog_source": src,
            "query": meta,
            "trace": {"branch": "agent-read", "intent": intent, "source": src},
        }

    products = _project_rows(rows, display_cols)

    if intent == "inventory":
        low = [p for p in products if int(p.get("stock") or 0) <= 5] if any("stock" in p for p in products) else []
        out = [p for p in products if int(p.get("stock") or 0) == 0] if any("stock" in p for p in products) else []
        msg = (
            f"재고 현황 확인했어요. 전체 {len(products)}개 중에 "
            f"부족한 상품이 {len(low)}개, 품절이 {len(out)}개예요."
        )
        return {
            "ok": True,
            "mode": "read",
            "intent": intent,
            "message": msg,
            "products": products,
            "columns": display_cols,
            "filters": filters,
            "low_stock": low,
            "out_of_stock": out,
            "catalog_source": src,
            "query": meta,
            "trace": {"branch": "agent-read", "intent": intent, "source": src},
        }

    filt = _filter_summary_human(filters)
    shown = [
        _PRODUCT_COL_LABELS[c]
        for c in display_cols
        if c in _PRODUCT_COL_LABELS
    ]
    if filt:
        msg = f"{filt} 상품 {len(products)}개 확인했어요."
    else:
        msg = f"상품 {len(products)}개 확인했어요."
    default_view = {"name", "price", "stock", "category", "visible"}
    if shown and set(display_cols) - {"id"} != default_view:
        msg += f" {', '.join(shown)}만 보여 드릴게요."
    return {
        "ok": True,
        "mode": "read",
        "intent": intent,
        "domain": "product",
        "message": msg,
        "products": products,
        "rows": products,
        "columns": display_cols,
        "filters": filters or {},
        "query": meta,
        "catalog_source": src,
        "trace": {"branch": "agent-read", "intent": intent, "source": src},
    }


def _do_domain_read(
    intent: str,
    slots: Optional[dict] = None,
    think: Optional[list] = None,
    text: str = "",
):
    """회원·주문·문의 조회 — domains/* 핸들러로 위임 (도메인별 filter/columns)."""
    handler = DOMAIN_READ_HANDLERS.get(intent)
    if not handler:
        return {
            "ok": False,
            "mode": "ask",
            "intent": intent,
            "message": "그 조회는 제가 바로 도와드리기 어려워요. 상품·회원·주문·문의 중에서 다시 말씀해 주세요.",
        }
    return handler(intent, slots=slots, think=think, text=text)


def _find_product(db, name: str):
    products = _known_products(db)
    hit_name = _match_product_name(name, products) or name
    return next((p for p in products if p["name"] == hit_name), None)


def _levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            ins, delete, sub = cur[j - 1] + 1, prev[j] + 1, prev[j - 1] + (ca != cb)
            cur.append(min(ins, delete, sub))
        prev = cur
    return prev[-1]


def _similar_product_names(query: str, products, limit: int = 3) -> list:
    """Rank catalog names by edit distance + prefix/contain boost. Drop weak matches."""
    q = (query or "").strip()
    if not q or not products:
        return []
    scored = []
    for p in products:
        name = (p.get("name") if isinstance(p, dict) else p) or ""
        if not name:
            continue
        dist = _levenshtein(q, name)
        # Normalize: allow roughly 1 edit per 4 chars, min threshold 3
        max_dist = max(3, (len(q) + 2) // 3)
        if dist > max_dist and q not in name and name[:2] != q[:2]:
            continue
        score = dist
        if name.startswith(q) or q.startswith(name[: max(2, len(q) - 1)]):
            score -= 1.5
        if q in name or name in q:
            score -= 1.0
        # Shared prefix length bonus
        pref = 0
        for ca, cb in zip(q, name):
            if ca != cb:
                break
            pref += 1
        score -= pref * 0.25
        scored.append((score, dist, name))
    scored.sort(key=lambda x: (x[0], x[1], len(x[2])))
    out, seen = [], set()
    for _s, dist, name in scored:
        if name in seen:
            continue
        if dist > max(3, (len(q) + 2) // 3) and q not in name:
            continue
        seen.add(name)
        out.append(name)
        if len(out) >= limit:
            break
    return out


def _suggest_message(lookup: str, candidates: list) -> str:
    if not candidates:
        return (
            f"'{lookup}' 상품은 찾지 못해서 변경안을 만들지 못했어요. "
            "상품명을 확인해서 다시 말씀해 주시겠어요?"
        )
    if len(candidates) == 1:
        return (
            f"'{lookup}' 상품은 찾지 못했어요. "
            f"혹시 '{candidates[0]}' 말씀이실까요?"
        )
    lines = "\n".join(f"- {i}. {n}" for i, n in enumerate(candidates, 1))
    return (
        f"'{lookup}' 상품은 찾지 못했어요. 아래 중에 어떤 상품일까요?\n"
        f"{lines}\n"
        "번호나 상품명으로 말씀해 주세요."
    )


_YES_RE = re.compile(r"^(맞|응|네|예|ㅇㅇ|좋아|그래|확인|진행)(아|아요|요|습니다)?[!?.]*$")
_NO_RE = re.compile(r"^(아니|아니요|아뇨|ㄴㄴ|틀렸|다른)(요|다|습니다)?[!?.]*$")


def _resolve_name_suggest(text: str, suggest: dict) -> Optional[str]:
    """Return chosen catalog name, 'reject', or None if unclear."""
    candidates = list((suggest or {}).get("candidates") or [])
    if not candidates:
        return None
    t = (text or "").strip()
    if not t:
        return None
    if _NO_RE.match(t) or t in ("아니", "아니요", "아뇨"):
        return "reject"
    # numeric pick
    m = re.match(r"^(\d+)\s*[번.]?$", t)
    if m:
        idx = int(m.group(1)) - 1
        if 0 <= idx < len(candidates):
            return candidates[idx]
    # exact / contained candidate name
    for name in sorted(candidates, key=len, reverse=True):
        if name == t or name in t or t in name:
            return name
    if _YES_RE.match(t) or any(k in t for k in ("맞아", "맞아요", "네 ", "예 ", "응")):
        if len(candidates) == 1:
            return candidates[0]
        return None
    return None


def _build_changes(db, intent: str, args: dict):
    """Only the fields the request actually touches — before → after."""
    changes = []

    def add(field, label, before, after):
        changes.append({"field": field, "label": label, "before": before, "after": after})

    # --- 문의/주문 쓰기: 상품 카탈로그를 보지 않음 ---
    if intent == "answer_inquiry":
        # inquiry_id는 대상 식별자일 뿐 — 변경 행에 넣지 않음 (헤더 subject로만 표시)
        iid = (args.get("inquiry_id") or "").strip()
        answer = (args.get("answer") or "").strip()
        before_ans = None
        subject = iid or "문의"
        if iid:
            try:
                row, _meta = adapter.get_inquiry(iid)
                before_ans = (row or {}).get("answer")
                who = (row or {}).get("customer_ref") or ""
                title = (row or {}).get("title") or ""
                if who or title:
                    subject = f"{who} · {title}".strip(" ·")
            except adapter.AdapterError:
                pass
        # 기존 답글이 없으면 before를 비워 승인 카드가 '내용'만 보이게 함
        before = (before_ans or "").strip() or None
        add("answer", "답글", before, answer or None)
        return {"product": subject, "action": "문의 답글", "changes": changes}

    if intent == "update_order_status":
        # 주문 ID는 헤더에만 — 변경 행은 상태만
        add("status", "상태", None, args.get("status"))
        return {
            "product": args.get("order_id") or "주문",
            "action": "주문 상태 변경",
            "changes": changes,
        }

    if intent == "update_inquiry_status":
        add("status", "상태", None, args.get("status"))
        iid = (args.get("inquiry_id") or "").strip()
        subject = "문의"
        if iid:
            try:
                row, _meta = adapter.get_inquiry(iid)
                who = (row or {}).get("customer_ref") or ""
                title = (row or {}).get("title") or ""
                if who or title:
                    subject = f"{who} · {title}".strip(" ·")
            except adapter.AdapterError:
                pass
        return {
            "product": subject,
            "action": "문의 상태 변경",
            "changes": changes,
        }

    # --- 상품 쓰기 ---
    lookup = args.get("product_name") or args.get("name") or ""
    current = _find_product(db, lookup)

    if intent == "register_product":
        # 신규 등록: before 없음 → 카드에서 항목·내용만 표시
        add("name", "상품명", None, args.get("name"))
        add("price", "가격", None, args.get("price"))
        add("stock", "재고", None, args.get("stock"))
        if args.get("category"):
            add("category", "카테고리", None, args.get("category"))
        if args.get("description"):
            add("description", "설명", None, args.get("description"))
        return {"product": args.get("name"), "action": "신규 등록", "changes": changes}

    if not current:
        return {
            "product": lookup,
            "action": intent,
            "changes": [],
            "warning": f"'{lookup}' 상품은 목록에서 찾지 못했어요.",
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

    if intent == "delete_product":
        add("existence", "상품", current["name"], "삭제")
        return {"product": current["name"], "action": "상품 삭제", "changes": changes}

    return {"product": lookup or intent, "action": intent, "changes": changes}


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
        "min_stock": 0,
        "max_stock": None,
        "stock_lt": 0,
        "stock_gt": 0,
        "visible": None,
        "order_id": "",
        "inquiry_id": "",
        "member_q": "",
        "grade": "",
        "min_point": 0,
        "max_point": 0,
        "point_lt": 0,
        "point_gt": 0,
        "order_q": "",
        "min_total": 0,
        "max_total": 0,
        "tracking_no": "",
        "inquiry_q": "",
        "has_answer": None,
        "status": "",
        "answer": "",
    }

    known = _match_product_name(text, products)
    if known:
        out["name"] = known

    oid = re.search(
        r"주문\s*(?:번호|id|ID)?\s*[:#]?\s*([A-Za-z0-9\-_]{4,})",
        text,
    ) or re.search(r"\border[_-]?id\s*[=:]?\s*([A-Za-z0-9\-_]{4,})", text, re.I)
    if oid:
        out["order_id"] = oid.group(1)
    iid = re.search(
        r"문의\s*(?:번호|id|ID)?\s*[:#]?\s*([A-Za-z0-9\-_]{4,})",
        text,
    ) or re.search(r"\binquiry[_-]?id\s*[=:]?\s*([A-Za-z0-9\-_]{4,})", text, re.I)
    if iid:
        out["inquiry_id"] = iid.group(1)
    if "문의" in text or "상담" in text or "게시판" in text:
        compact = text.replace(" ", "")
        for alias, canon in INQUIRY_STATUS_WORDS:
            if alias.replace(" ", "") in compact:
                out["status"] = canon
                # 상태 별칭이 곧 답글 유무를 의미하면 has_answer도 맞춤
                if canon == "answered":
                    out["has_answer"] = True
                elif canon == "open":
                    out["has_answer"] = False
                break
        # "답변이 필요한 문의" → 대기(답글 없음). 쓰기 answer 슬롯이 아님.
        if re.search(r"답변(?:이|을|가)?\s*필요|답글(?:이|을|가)?\s*필요", text):
            out["has_answer"] = False
            out["status"] = "open"
            out["answer"] = ""
            out["inquiry_q"] = ""
        # 답글 유무 명시 문구가 있으면 덮어씀
        elif re.search(r"답글\s*있|답변\s*있|회신\s*있", text):
            out["has_answer"] = True
            out["status"] = out.get("status") or "answered"
        elif re.search(r"답글\s*없|답변\s*없|회신\s*없|미답변", text):
            out["has_answer"] = False
            out["status"] = out.get("status") or "open"
        # 고객명 검색: 'X의 문의' 또는 '문의 검색/찾아 X' 만 (문의 글이 오탐 방지)
        iq = re.search(
            r"([가-힣A-Za-z0-9@._\-]{2,})\s*의\s*(?:.{0,12}?\s*)?문의",
            text,
        ) or re.search(
            r"문의\s*(?:검색|찾아(?:서|줘)?|조회)\s*"
            r"([가-힣A-Za-z0-9@._\-]{2,})",
            text,
        )
        if iq and not out.get("inquiry_q"):
            token = _sanitize_inquiry_q(iq.group(1))
            if token:
                out["inquiry_q"] = token
        elif out.get("inquiry_q"):
            out["inquiry_q"] = _sanitize_inquiry_q(out["inquiry_q"])
    if "회원" in text or "멤버" in text:
        # "문채원의 회원 정보" / "회원 홍길동 찾아" — '정보' 등은 검색어 아님
        mq = (
            re.search(
                r"([가-힣A-Za-z0-9@._\-]{2,})\s*의\s*(?:회원|멤버|고객)",
                text,
            )
            or re.search(
                r"(?:회원|멤버|고객)\s*(?:검색|찾아(?:서|줘)?|조회)?\s*"
                r"([가-힣A-Za-z0-9@._\-]{2,})",
                text,
            )
            or re.search(
                r"(?:회원|멤버|고객)\s*(?:중|에서)?\s*"
                r"([가-힣A-Za-z0-9@._\-]{2,})\s*(?:검색|찾아|조회|보여|알려)",
                text,
            )
        )
        if mq:
            token = _sanitize_member_q(mq.group(1))
            if token:
                out["member_q"] = token
        # 등급: VIP 회원 / 골드 등급만 / 일반 회원
        grade_m = re.search(
            r"(VIP|vip|골드|일반)\s*(?:등급|회원|멤버)?",
            text,
        ) or re.search(
            r"(?:등급|회원\s*등급)\s*(?:이|가|은|는)?\s*(VIP|vip|골드|일반)",
            text,
        )
        if grade_m:
            g = grade_m.group(1)
            out["grade"] = "VIP" if g.lower() == "vip" else g
            if out.get("member_q") and out["member_q"].lower() in ("vip", "골드", "일반"):
                out["member_q"] = ""
        # 포인트: 2000 이상 / 500 미만 / 1000~3000
        p_min = re.search(
            r"포인트(?:가|는|을|를)?\s*(\d[\d,]*)\s*(?:점|P|p)?\s*(?:이상|부터|초과)",
            text,
        ) or re.search(
            r"(\d[\d,]*)\s*(?:포인트|점|P|p)\s*(?:이상|부터|초과)",
            text,
        )
        p_max = re.search(
            r"포인트(?:가|는|을|를)?\s*(\d[\d,]*)\s*(?:점|P|p)?\s*(?:이하|까지)",
            text,
        ) or re.search(
            r"(\d[\d,]*)\s*(?:포인트|점|P|p)\s*(?:이하|까지)",
            text,
        )
        p_lt = re.search(
            r"포인트(?:가|는|을|를)?\s*(\d[\d,]*)\s*(?:점|P|p)?\s*미만",
            text,
        ) or re.search(
            r"(\d[\d,]*)\s*(?:포인트|점|P|p)\s*미만",
            text,
        )
        p_gt = re.search(
            r"포인트(?:가|는|을|를)?\s*(\d[\d,]*)\s*(?:점|P|p)?\s*(?:보다\s*많|초과)",
            text,
        )
        if p_min:
            out["min_point"] = int(p_min.group(1).replace(",", ""))
        if p_max:
            out["max_point"] = int(p_max.group(1).replace(",", ""))
        if p_lt:
            out["point_lt"] = int(p_lt.group(1).replace(",", ""))
        if p_gt:
            out["point_gt"] = int(p_gt.group(1).replace(",", ""))
    if "주문" in text or "오더" in text:
        # 상태: 배송중 주문 / 결제완료 주문
        compact = text.replace(" ", "")
        for alias, canon in ORDER_STATUS_WORDS:
            if alias.replace(" ", "") in compact:
                out["status"] = canon
                break
        # 문채원의 주문 / 문채원의 배송중 주문 / 주문 문채원
        oq = (
            re.search(
                r"([가-힣A-Za-z0-9@._\-]{2,})\s*의\s*(?:.{0,12}?\s*)?주문",
                text,
            )
            or re.search(
                r"주문\s*(?:검색|찾아(?:서|줘)?|조회)?\s*"
                r"([가-힣A-Za-z0-9@._\-]{2,})",
                text,
            )
        )
        if oq:
            token = oq.group(1).strip()
            bare = re.sub(r"[은는이가을를의만]$", "", token)
            if token not in ORDER_Q_STOP and bare not in ORDER_Q_STOP:
                if not any(alias in token for alias, _ in ORDER_STATUS_WORDS):
                    out["order_q"] = token
        # 금액: 50000원 이상 / 5만원 이상 주문
        t_min = re.search(
            r"(\d[\d,]*)\s*만\s*원\s*(?:이상|부터|초과)",
            text,
        ) or re.search(
            r"(\d[\d,]*)\s*원\s*(?:이상|부터|초과)",
            text,
        )
        t_max = re.search(
            r"(\d[\d,]*)\s*만\s*원\s*(?:이하|까지)",
            text,
        ) or re.search(
            r"(\d[\d,]*)\s*원\s*(?:이하|까지)",
            text,
        )
        if t_min and any(k in text for k in ("주문", "오더")):
            n = int(t_min.group(1).replace(",", ""))
            if "만" in t_min.group(0):
                n *= 10000
            out["min_total"] = n
        if t_max and any(k in text for k in ("주문", "오더")):
            n = int(t_max.group(1).replace(",", ""))
            if "만" in t_max.group(0):
                n *= 10000
            out["max_total"] = n
        tr = re.search(
            r"(?:운송장|송장|트래킹)\s*(?:번호)?\s*[:#]?\s*([A-Za-z0-9\-_]{4,})",
            text,
        )
        if tr:
            out["tracking_no"] = tr.group(1)
    st = re.search(
        r"상태\s*(?:를|을|는|가)?\s*([A-Za-z가-힣0-9_\-]+)",
        text,
    )
    if st and not out.get("status"):
        out["status"] = st.group(1)
    # 쓰기용 답글 본문 — '답변이 필요/답변완료/목록' 조회 문장은 제외
    if (
        any(k in text for k in ("답변", "답장", "회신", "답글"))
        and not any(
            k in text
            for k in (
                "답변완료", "미답변", "목록", "리스트", "보여줘", "현황",
                "답변이 필요", "답변 필요", "답글이 필요", "답글 필요",
            )
        )
        and not re.search(r"답변(?:이|을|가)?\s*필요|답글(?:이|을|가)?\s*필요", text)
    ):
        ans = (
            re.search(
                r"[「\"'](.+?)[」\"']\s*(?:라고|이라고)\s*(?:답변|답장|회신|답글)",
                text,
            )
            or re.search(
                r"(.+?)\s*(?:라고|이라고)\s*(?:답변|답장|회신|답글)",
                text,
            )
            or re.search(
                r"(?:답변|답장|회신|답글)\s*(?:은|는|을|를|:)\s*[「\"']?(.+?)[」\"']?\s*$",
                text,
            )
        )
        if ans:
            body = ans.group(1).strip()
            # "정도윤 문의에 … 라고 답변" → 앞쪽 대상 구문 제거
            body = re.sub(
                r"^.*?(?:문의|상담)(?:에|을|를|한)?\s*",
                "",
                body,
            ).strip()
            if len(body) >= 2 and body not in INQUIRY_Q_STOP:
                out["answer"] = body
        # 답글 대상 고객명: "정도윤 문의에 … 답변"
        who = re.search(
            r"([가-힣A-Za-z0-9@._\-]{2,})\s*(?:님)?\s*(?:의\s*)?(?:문의|상담)",
            text,
        )
        if who:
            token = _sanitize_inquiry_q(who.group(1))
            if token:
                out["inquiry_q"] = token


    # 공개/비공개 목록 필터 (쓰기 '비공개로'와 구분)
    if re.search(r"(비공개|숨긴|숨김)\s*(상품|목록|리스트|만)|비공개\s*만|숨긴\s*것만", text):
        if not re.search(r"(비공개|숨김)\s*(로|으로)|숨겨\s*줘|숨겨줘", text):
            out["visible"] = 0
    elif re.search(r"공개\s*(상품|목록|리스트|만)|공개\s*만", text) and "비공개" not in text:
        out["visible"] = 1
    elif re.search(r"전체\s*상품|(공개|비공개).{0,6}(모두|전체)|(공개|비공개).{0,4}(공개|비공개)", text):
        out["visible"] = -1

    # 목록 필터: 50000원 이상 / 보다 비싼 / 이하 / 보다 싼
    min_m = re.search(
        r"(\d[\d,]*)\s*원\s*(?:이상|초과|보다\s*비싸|보다\s*비싼|부터)",
        text,
    ) or re.search(r"(\d[\d,]*)\s*원\s*보다\s*비", text)
    max_m = re.search(
        r"(\d[\d,]*)\s*원\s*(?:이하|보다\s*싸|보다\s*싼|까지)",
        text,
    ) or re.search(r"(\d[\d,]*)\s*원\s*보다\s*싸", text)
    # 원 미만은 max_price 포함 경계로 두지 않고 — 가격도 미만이면 일단 max_price=N-1
    max_ex = re.search(r"(\d[\d,]*)\s*원\s*미만", text)
    if min_m:
        out["min_price"] = int(min_m.group(1).replace(",", ""))
    if max_m:
        out["max_price"] = int(max_m.group(1).replace(",", ""))
    if max_ex:
        n = int(max_ex.group(1).replace(",", ""))
        out["max_price"] = max(0, n - 1)

    # 재고 필터: 재고가 10개 미만 / 재고 5개 이하 / 재고 3개 이상
    stock_lt = re.search(r"재고(?:가|는|을|를)?\s*(\d+)\s*개?\s*(?:미만|보다\s*적)", text)
    stock_lte = re.search(r"재고(?:가|는|을|를)?\s*(\d+)\s*개?\s*(?:이하|까지)", text)
    stock_gte = re.search(r"재고(?:가|는|을|를)?\s*(\d+)\s*개?\s*(?:이상|부터)", text)
    stock_gt = re.search(r"재고(?:가|는|을|를)?\s*(\d+)\s*개?\s*(?:초과|보다\s*많)", text)
    if stock_lt:
        out["stock_lt"] = int(stock_lt.group(1))
    elif stock_lte:
        out["max_stock"] = int(stock_lte.group(1))
    if stock_gte:
        out["min_stock"] = int(stock_gte.group(1))
    if stock_gt:
        out["stock_gt"] = int(stock_gt.group(1))

    # "비싼 상품만" without explicit bound — ignore; need a number
    list_filter = bool(
        out["min_price"] or out["max_price"] or out["min_stock"] or out["stock_lt"] or out["stock_gt"]
        or out["max_stock"] is not None
    ) or any(
        k in text
        for k in (
            "리스트", "목록", "보여줘", "보여 줘", "만 보여", "알려줘", "이름만",
            "가져와", "가져 와", "조회",
        )
    ) or any(k in text for k in ("회원", "멤버", "주문", "문의", "상담"))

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

    # stock absolute (등록/수정): 재고 10개 / 재고는 10개야 — 목록 필터 있으면 절대재고로 쓰지 않음
    stock = re.search(r"재고(?:는|가|을|를)?\s*(\d+)\s*개?", text)
    # delta: 재고 +5 / 5개 더 / 2개 늘려 / 3개 줄여·빼
    # (더|늘|올 단독 검색은 '스플렌더' 같은 상품명에 오탐하므로 숫자+조사 패턴만 씀)
    delta_m = re.search(r"재고\s*([+-]\d+)", text)
    more = re.search(r"(\d+)\s*개?\s*(?:더|늘려|늘|올려)", text)
    less = re.search(r"(\d+)\s*개?\s*(?:빼|줄여|줄|내려)", text)
    stock_filter_set = bool(
        out["stock_lt"] or out["stock_gt"] or out["min_stock"] or out["max_stock"] is not None
    )
    if delta_m:
        out["delta"] = int(delta_m.group(1))
    elif more:
        out["delta"] = int(more.group(1))
    elif less:
        out["delta"] = -int(less.group(1))
    elif stock and not stock_filter_set:
        out["stock"] = int(stock.group(1))

    # 가격/재고만 말하는 후속 문장·필터 조회에서 앞단어를 상품명으로 오인하지 않음
    if (
        not out["name"]
        and not list_filter
        and not re.match(r"^\s*(가격|재고|증감|\d)", text)
    ):
        # `\s*원`은 '회원' 안의 '원'에 오탐 → 통화(숫자+원)만 구분
        name_m = re.match(
            r"^\s*(.+?)(?:\s+\d|\s+\d[\d,]*\s*원|(?<![가-힣A-Za-z])원|\s*가격|\s*재고|"
            r"\s*등록|\s*비공개|\s*삭제|\s*지워|\s*없애|\s*숨겨|\s*로\s)",
            text,
        )
        if name_m:
            name = _clean_product_name(name_m.group(1))
            name = re.sub(
                r"(가격|재고|등록|수정|비공개|삭제|지워|없애|숨겨)$", "", name
            ).strip()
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
    elif intent == "answer_inquiry":
        args = {
            "inquiry_id": (out.get("inquiry_id") or "").strip(),
            "answer": (out.get("answer") or "").strip(),
        }
    elif intent == "update_order_status":
        args = {
            "order_id": (out.get("order_id") or "").strip(),
            "status": (out.get("status") or "").strip(),
        }
    elif intent == "update_inquiry_status":
        args = {
            "inquiry_id": (out.get("inquiry_id") or "").strip(),
            "status": (out.get("status") or "").strip(),
        }
    return args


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


def _should_continue_pending(pending_intent: str, new_intent: str, out: dict,
                             pending: Optional[dict] = None) -> bool:
    """슬롯만 채우는 후속 발화는 이전 write 인텐트를 유지."""
    if new_intent in (
        "list_products",
        "inventory",
        "list_members",
        "list_orders",
        "get_order",
        "list_inquiries",
        "get_inquiry",
    ):
        return False
    # Open write-draft: keep intent unless user clearly starts a different write with a name
    if isinstance(pending, dict) and pending.get("draft") and pending_intent in WRITE_INTENTS:
        if new_intent in (pending_intent, "unknown"):
            return True
        if new_intent in WRITE_INTENTS and new_intent != pending_intent:
            # Slot-like fills misclassified as another write → stay on draft
            if not (out.get("name") or "").strip() or out.get("price") or out.get("stock") or out.get("delta"):
                return True
            return False
        if new_intent == "check_stock":
            return False
        return True
    # Name-suggest confirm turns are often unknown / short yes
    if isinstance(pending, dict) and pending.get("suggest"):
        if new_intent in (pending_intent, "unknown", "update_product", "check_stock"):
            return True
        if new_intent in WRITE_INTENTS:
            return True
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
    if slots.get("min_stock"):
        parts.append(f"min_stock={slots['min_stock']}")
    if slots.get("max_stock") is not None and slots.get("max_stock") != "":
        parts.append(f"max_stock={slots['max_stock']}")
    if slots.get("stock_lt"):
        parts.append(f"stock_lt={slots['stock_lt']}")
    if slots.get("stock_gt"):
        parts.append(f"stock_gt={slots['stock_gt']}")
    if slots.get("visible") is not None and slots.get("visible") != 2:
        parts.append(f"visible={slots['visible']}")
    if slots.get("order_id"):
        parts.append(f"order_id={slots['order_id']}")
    if slots.get("inquiry_id"):
        parts.append(f"inquiry_id={slots['inquiry_id']}")
    if slots.get("member_q"):
        parts.append(f"member_q={slots['member_q']}")
    if slots.get("grade"):
        parts.append(f"grade={slots['grade']}")
    if slots.get("min_point"):
        parts.append(f"min_point={slots['min_point']}")
    if slots.get("max_point"):
        parts.append(f"max_point={slots['max_point']}")
    if slots.get("point_lt"):
        parts.append(f"point_lt={slots['point_lt']}")
    if slots.get("point_gt"):
        parts.append(f"point_gt={slots['point_gt']}")
    if slots.get("order_q"):
        parts.append(f"order_q={slots['order_q']}")
    if slots.get("min_total"):
        parts.append(f"min_total={slots['min_total']}")
    if slots.get("max_total"):
        parts.append(f"max_total={slots['max_total']}")
    if slots.get("tracking_no"):
        parts.append(f"tracking_no={slots['tracking_no']}")
    if slots.get("inquiry_q"):
        parts.append(f"inquiry_q={slots['inquiry_q']}")
    if slots.get("has_answer") is True:
        parts.append("has_answer=있음")
    elif slots.get("has_answer") is False:
        parts.append("has_answer=없음")
    if slots.get("status"):
        parts.append(f"status={slots['status']}")
    if slots.get("answer"):
        parts.append(f"answer={str(slots['answer'])[:40]}")
    if slots.get("stock"):
        parts.append(f"stock={slots['stock']}")
    if slots.get("delta"):
        parts.append(f"delta={slots['delta']}")
    if slots.get("category"):
        parts.append(f"category={slots['category']}")
    return ", ".join(parts) if parts else "(비어 있음)"


def _empty_slots():
    return {
        "name": "",
        "new_name": "",
        "price": 0,
        "stock": 0,
        "delta": 0,
        "category": "",
        "description": "",
        "min_price": 0,
        "max_price": 0,
        "min_stock": 0,
        "max_stock": None,
        "stock_lt": 0,
        "stock_gt": 0,
        "visible": None,
        "order_id": "",
        "inquiry_id": "",
        "member_q": "",
        "grade": "",
        "min_point": 0,
        "max_point": 0,
        "point_lt": 0,
        "point_gt": 0,
        "order_q": "",
        "min_total": 0,
        "max_total": 0,
        "tracking_no": "",
        "inquiry_q": "",
        "has_answer": None,
        "status": "",
        "answer": "",
    }


def _merge_llm_slots(text: str, products, out: dict, rule_slots: dict, think: list) -> dict:
    """LLM 슬롯을 우선하고, 비어 있는 숫자·이름·rename만 규칙 슬롯으로 보완."""
    merged = {**_empty_slots(), **{k: v for k, v in (rule_slots or {}).items() if v not in ("", None)}}
    # LLM overrides / fills
    for k, v in (out or {}).items():
        if k == "intent":
            continue
        if k == "visible":
            try:
                n = int(v)
            except (TypeError, ValueError):
                continue
            if n in (0, 1, -1):
                merged["visible"] = n
            continue
        if k == "has_answer":
            try:
                n = int(v)
            except (TypeError, ValueError):
                if isinstance(v, bool):
                    merged["has_answer"] = v
                continue
            if n == 1:
                merged["has_answer"] = True
            elif n == 0:
                merged["has_answer"] = False
            # 2 = 미지정
            continue
        if v in ("", 0, None):
            continue
        if k == "name":
            cleaned = _clean_product_name(str(v))
            if not cleaned or cleaned.isdigit() or len(cleaned) > 40:
                think.append(f"LLM name 폐기(상품명 아님): {v}")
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
        if k == "price" and (
            merged.get("min_price") or merged.get("max_price")
            or out.get("min_price") or out.get("max_price")
        ):
            # 조회 필터가 있으면 등록용 price로 쓰지 않음 — LLM min/max를 아래에서 반영
            if not (out.get("min_price") or out.get("max_price")):
                think.append("LLM price 무시(목록 필터 구간 사용)")
                continue
        if k == "stock" and (
            merged.get("stock_lt") or merged.get("stock_gt")
            or merged.get("min_stock") or merged.get("max_stock") is not None
            or out.get("stock_lt") or out.get("stock_gt")
            or out.get("min_stock") or out.get("max_stock")
        ):
            if not (
                out.get("stock_lt") or out.get("stock_gt")
                or out.get("min_stock") or out.get("max_stock")
            ):
                think.append("LLM stock 무시(목록 재고 필터 사용)")
                continue
        merged[k] = v

    # 규칙 슬롯으로 빈 구멍만 채움 (intent는 절대 규칙으로 덮지 않음)
    for k, v in (rule_slots or {}).items():
        if v in ("", 0, None):
            continue
        if k == "max_stock" and merged.get("max_stock") is None:
            merged["max_stock"] = v
            continue
        if not merged.get(k):
            merged[k] = v

    if merged.get("name"):
        if str(merged["name"]).isdigit():
            merged["name"] = ""
        else:
            hit = _match_product_name(merged["name"], products) or _match_product_name(text, products)
            if hit and hit != merged.get("name"):
                think.append(f"상품명 카탈로그 매칭: {merged.get('name')} → {hit}")
                merged["name"] = hit
            elif hit:
                merged["name"] = hit
    elif rule_slots.get("name"):
        merged["name"] = rule_slots["name"]

    if rule_slots.get("new_name") and not merged.get("new_name"):
        merged["new_name"] = rule_slots["new_name"]

    if merged.get("member_q"):
        cleaned_q = _sanitize_member_q(str(merged["member_q"]))
        if cleaned_q != merged["member_q"]:
            think.append(f"member_q 폐기(일반어): {merged['member_q']}")
        merged["member_q"] = cleaned_q
    if merged.get("inquiry_q"):
        cleaned_iq = _sanitize_inquiry_q(str(merged["inquiry_q"]))
        if cleaned_iq != merged["inquiry_q"]:
            think.append(f"inquiry_q 폐기(일반어): {merged['inquiry_q']}")
        merged["inquiry_q"] = cleaned_iq
    return merged


def _scrub_domain_read_slots(intent: str, slots: dict, think: Optional[list] = None) -> dict:
    """회원/주문/문의 조회에 상품 슬롯(name·price·visible 등)이 섞이지 않게 정리."""
    out = dict(slots or {})
    if intent not in DOMAIN_READ_INTENTS:
        return out
    drop_keys = (
        "name", "new_name", "price", "stock", "delta", "category", "description",
        "min_price", "max_price", "min_stock", "max_stock", "stock_lt", "stock_gt",
        "visible",
    )
    cleared = []
    for k in drop_keys:
        if out.get(k) not in ("", 0, None):
            cleared.append(f"{k}={out.get(k)}")
        if k == "visible":
            out[k] = None
        elif k in ("max_stock",):
            out[k] = None
        elif isinstance(out.get(k), int):
            out[k] = 0
        else:
            out[k] = ""
    if intent == "list_members":
        out["member_q"] = _sanitize_member_q(str(out.get("member_q") or ""))
        out["order_id"] = ""
        out["inquiry_id"] = ""
        out["answer"] = ""
    elif intent in ("list_orders", "get_order"):
        out["member_q"] = ""
        out["inquiry_id"] = ""
        out["answer"] = ""
        # 상태 별칭 정규화
        if out.get("status"):
            from ..adapter import orders as order_adapter
            out["status"] = order_adapter.normalize_status(out["status"])
        oq = (out.get("order_q") or "").strip()
        if oq:
            bare = re.sub(r"[은는이가을를의만]$", "", oq)
            if oq in ORDER_Q_STOP or bare in ORDER_Q_STOP:
                out["order_q"] = ""
    elif intent in ("list_inquiries", "get_inquiry"):
        out["member_q"] = ""
        out["order_q"] = ""
        out["order_id"] = ""
        # 조회에는 쓰기용 answer 본문이 섞이면 안 됨
        if out.get("answer"):
            if think is not None:
                think.append(f"inquiry 조회용으로 answer 슬롯 제거: {str(out.get('answer'))[:40]}")
            out["answer"] = ""
        if out.get("status"):
            from ..adapter import inquiries as inquiry_adapter
            out["status"] = inquiry_adapter.normalize_status(out["status"])
        out["inquiry_q"] = _sanitize_inquiry_q(str(out.get("inquiry_q") or ""))
    if cleared and think is not None:
        think.append(f"도메인 조회용으로 상품 슬롯 제거: {', '.join(cleared)}")
    return out


def _extract(db, text: str, history: Optional[List[dict]] = None):
    """Returns mode, intent, topic, slots, source, think steps.

    LLM-first: mode (act|help) + CRUD/intent. Rule fallback on LLM failure.
    Clear member/order/inquiry list phrases skip product catalog + product LLM tools.
    """
    history = _normalize_history(history)
    think = [f"입력: {text}"]
    if history:
        think.append(f"대화 기록 {len(history)}턴 주입")

    # 회원·주문·문의 조회는 상품 카탈로그/상품 intent 도구를 타지 않음
    # (사용법 질문 help는 제외)
    domain_ruled = _rule_intent(text, [])
    if (
        domain_ruled in DOMAIN_READ_INTENTS
        and not (HELP_HINT_RE.search(text) and not ACT_HINT_RE.search(text))
    ):
        rule_slots = _scrub_domain_read_slots(domain_ruled, _rule_slots(text, []), think)
        think.append(
            f"도메인 조회 규칙 확정: {domain_ruled} · 슬롯 {_slot_summary(rule_slots)} "
            "(상품 분류 LLM·카탈로그 생략)"
        )
        think.append("R(조회) → 승인 없이 즉시 실행")
        return "act", domain_ruled, "general", rule_slots, "rule", think

    products, catalog_src, _meta = _catalog_source(db)
    think.append(
        f"{'어댑터' if catalog_src == 'adapter' else '로컬 DB'} 상품 {len(products)}개 로드"
    )

    rule_slots = _rule_slots(text, products)  # 숫자·rename 보완용 (intent 결정에는 미사용)
    think.append(f"LLM 우선 분류 (mode+CRUD) · 규칙 슬롯 보조 {_slot_summary(rule_slots)}")

    user_msg = _extract_user_message(text, history)
    out = chat_json(SYSTEM, user_msg, INTENT_SCHEMA)
    if out and out.get("intent") in ALL_INTENTS:
        mode = out.get("mode") if out.get("mode") in ("act", "help") else "act"
        intent = out["intent"]
        topic = out.get("topic") if out.get("topic") in HELP_TOPICS else "general"
        # Mixed how-to + act in one utterance → help only
        if mode == "act" and _rule_help_topic(text) and HELP_HINT_RE.search(text) and ACT_HINT_RE.search(text):
            mode = "help"
            topic = _rule_help_topic(text) or topic
            think.append("혼합 문장 → mode=help만 (실행은 다음 턴)")
        if mode == "help":
            # Clear act request mislabeled as help (e.g. "가격 올려줘")
            if (
                ACT_HINT_RE.search(text)
                and not HELP_HINT_RE.search(text)
                and intent in ALL_INTENTS
                and intent != "unknown"
            ):
                think.append("LLM help였으나 실행 동사 → mode=act로 교정")
                mode = "act"
            else:
                topic = _refine_help_topic(text, topic)
                think.append(f"LLM mode=help · topic={topic}")
                return "help", "help", topic, rule_slots, "llm", think
        crud = (
            "R" if intent in READ_INTENTS
            else "C" if intent == "register_product"
            else "D" if intent in ("hide_product", "delete_product")
            else "U" if intent in ("update_product", "adjust_stock")
            else "?"
        )
        think.append(
            f"LLM mode=act · CRUD={crud} · intent={intent} · "
            f"name={out.get('name') or '-'} · price={out.get('price') or 0} · "
            f"min_price={out.get('min_price') or 0} · max_price={out.get('max_price') or 0} · "
            f"min_stock={out.get('min_stock') or 0} · max_stock={out.get('max_stock') or 0} · "
            f"stock_lt={out.get('stock_lt') or 0} · stock_gt={out.get('stock_gt') or 0} · "
            f"stock={out.get('stock') or 0} · delta={out.get('delta') or 0}"
        )
        merged = _merge_llm_slots(text, products, out, rule_slots, think)
        # LLM이 상품 intent로 빗나가도 도메인 규칙이 있으면 교정
        ruled = _rule_intent(text, products)
        if (
            ruled in DOMAIN_READ_INTENTS
            and intent in ("list_products", "inventory", "check_stock", "unknown")
        ):
            think.append(f"도메인 규칙으로 intent 교정: {intent} → {ruled}")
            intent = ruled
        if intent in DOMAIN_READ_INTENTS:
            merged = _scrub_domain_read_slots(intent, merged, think)
        think.append(f"병합 슬롯: {_slot_summary(merged)}")
        if intent in READ_INTENTS:
            think.append("R(조회) → 승인 없이 즉시 실행")
        elif intent in WRITE_INTENTS:
            think.append("C/U/D → 처리안 생성 후 사용자 승인 필요")
        return "act", intent, topic, merged, "llm", think

    think.append("LLM 응답 없음/실패 → 규칙 폴백")
    help_topic = _rule_help_topic(text)
    if help_topic:
        think.append(f"규칙 폴백 help · topic={help_topic}")
        return "help", "help", help_topic, rule_slots, "rule-fallback", think
    ruled = _rule_intent(text, products)
    if ruled:
        slots = (
            _scrub_domain_read_slots(ruled, rule_slots, think)
            if ruled in DOMAIN_READ_INTENTS
            else rule_slots
        )
        think.append(f"규칙 폴백 인텐트: {ruled} · 슬롯 {_slot_summary(slots)}")
        return "act", ruled, "general", slots, "rule-fallback", think
    think.append("unknown으로 분류")
    return "act", "unknown", "general", rule_slots, "fallback", think


def _help_fallback_message(topic: str) -> str:
    """Deterministic short answer from playbook when LLM text fails."""
    if topic == "register_product":
        return (
            "새 상품을 등록하실 때 필요한 정보는 이렇습니다.\n"
            "- 필수: 상품명, 가격, 재고\n"
            "- 선택: 카테고리(가족·전략·협력·모험·경영), 설명, 사진\n"
            "예: \"윙스팬 55000원 재고 10개로 등록해줘\". "
            "빠진 값이 있으면 제가 다시 여쭤보고, 충분하면 승인 카드를 올려 드려요. "
            "승인해 주셔야 쇼핑몰에 반영돼요."
        )
    body = help_playbook.section_for(topic)
    lines = []
    for line in body.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        lines.append(s)
        if len(" ".join(lines)) > 280:
            break
    msg = " ".join(lines)[:400]
    return msg or "운영을 도와드릴게요. 등록·수정·조회 방법을 물어보시면 안내해 드릴게요."


def _plain_help_text(text: str) -> str:
    """Drop markdown markers; keep newlines and '- ' lists for the UI."""
    t = (text or "").replace("\r\n", "\n")
    t = re.sub(r"\*\*([^*]+)\*\*", r"\1", t)
    t = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"\1", t)
    t = re.sub(r"`([^`]+)`", r"\1", t)
    t = t.replace("**", "").replace("## ", "").replace("# ", "")
    # Expand jammed inline bullets
    t = re.sub(r"\s+-\s+(?=\S)", "\n- ", t)
    return t.strip()


def _compose_help_message(text: str, topic: str, history: List[dict], think: list) -> str:
    topic = _refine_help_topic(text, topic)
    playbook = help_playbook.section_for(topic)
    think.append(f"플레이북 섹션: {topic} ({len(playbook)}자)")
    user = (
        _history_block(history)
        + f"질문: {text}\n\n"
        + "안내 근거:\n"
        + playbook
        + "\n\n위 근거를 비서처럼 편하게 답하세요. 필요한 정보를 묻는 질문이면 필수·선택을 빠짐없이 적으세요. "
        "개발 용어는 쓰지 마세요. "
        "'없다/안내 불가'라고 거절하지 마세요. 마크다운 금지. 실행 제안 금지."
    )
    reply = chat_text(HELP_SYSTEM, user)
    if reply and reply.strip():
        cleaned = _plain_help_text(reply)
        for ban in ("지금 등록할까요", "등록해 드릴까요", "진행할까요?", "승인할까요"):
            if ban in cleaned:
                think.append(f"실행 제안 문구 감지 → 플레이북 폴백 ({ban})")
                return _help_fallback_message(topic)
        if HELP_REFUSAL_RE.search(cleaned):
            think.append("도움 거절 문구 감지 → 플레이북 폴백")
            return _help_fallback_message(topic)
        # One-line keyword dump → prefer structured fallback
        if cleaned.count("- ") >= 3 and "\n" not in cleaned:
            think.append("한 줄 목록 덤프 → 플레이북 폴백")
            return _help_fallback_message(topic)
        return cleaned
    think.append("도움 LLM 실패 → 플레이북 요약 폴백")
    return _help_fallback_message(topic)


def _do_help(text: str, topic: str, source: str, think: list, history: Optional[List[dict]] = None,
             pending=None):
    history = _normalize_history(history)
    message = _compose_help_message(text, topic, history, think)
    result = {
        "ok": True,
        "mode": "help",
        "intent": "help",
        "topic": topic,
        "message": message,
        # Keep prior slot-fill pending when user asked a side how-to
        "pending": pending if isinstance(pending, dict) else None,
    }
    return _with_meta(
        result,
        source,
        think,
        "agent-help",
        "help",
        "사용법만 안내해 드렸어요. 실행은 하지 않았어요.",
    )


def iter_help_tokens(text: str, topic: str, history: Optional[List[dict]] = None,
                     think: Optional[list] = None) -> Iterator[str]:
    """Yield message chunks for SSE after composing full help text."""
    think = think if think is not None else []
    history = _normalize_history(history)
    message = _compose_help_message(text, topic, history, think)
    yield from iter_text_chunks(message, size=2)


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
    diff = _build_changes(db, intent, args)
    think.append(
        "변경 미리보기: "
        + (", ".join(
            f"{c['label']} {c['before']}→{c['after']}" for c in diff.get("changes", [])
        ) or "(없음)")
    )
    # Missing product / nothing to change → suggest similar names; no approval card yet
    if intent in PRODUCT_WRITE_INTENTS and intent != "register_product" and (
        diff.get("warning") or not (diff.get("changes") or [])
    ):
        lookup = args.get("product_name") or args.get("name") or ""
        products = _known_products(db)
        candidates = _similar_product_names(lookup, products, limit=3)
        think.append(
            f"상품 미발견 → 승인 카드 생략 · 후보={candidates or '(없음)'} ({lookup})"
        )
        msg = _suggest_message(lookup, candidates)
        if not candidates:
            sample = ", ".join(p["name"] for p in products[:6])
            if sample:
                msg += f" 등록된 예: {sample}"
        slots = {k: v for k, v in (args or {}).items() if v not in ("", None)}
        draft = _build_draft(intent, args, slots)
        pending = {
            "intent": intent,
            "slots": slots,
            "draft": True,
            "suggest": {"query": lookup, "candidates": candidates},
        }
        return _with_meta(
            {
                "ok": False,
                "mode": "ask",
                "intent": intent,
                "message": msg,
                "args": args,
                "diff": diff,
                "candidates": candidates,
                "draft": draft,
                "pending": pending,
            },
            source,
            think,
            "agent-ask",
            intent,
            "상품을 찾지 못해서 비슷한 이름을 여쭤봤어요.",
        )

    iid = uid()
    db.execute(
        "INSERT INTO inquiry VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (iid, TENANT, "operator", "operator", text, "ops", None,
         "received", None, now(), now()),
    )
    doc = db.one("SELECT id FROM document LIMIT 1")
    subject = (
        args.get("name")
        or args.get("order_id")
        or args.get("inquiry_id")
        or intent
    )
    plan = service.create_plan(
        db,
        iid,
        f"{subject} {intent} 처리안을 만들었습니다.",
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
            "message": "변경 내용을 정리해 두었어요. 승인해 주시면 쇼핑몰에 반영하고, 반려하시면 그대로 둘게요.",
            "diff": diff,
        },
        source,
        think,
        "agent-write",
        intent,
        "변경 내용을 올려 두었어요. 승인해 주시면 반영할게요.",
    )


def _ask_payload(intent: str, text: str, args: dict, slots: dict, missing: list):
    draft = None
    pending = {"intent": intent, "slots": slots}
    if intent in WRITE_INTENTS:
        draft = _build_draft(intent, args, slots, missing)
        pending["draft"] = True
        message = _draft_ask_message(intent, args, missing)
    else:
        message = _clarify(intent, text, args)
    return {
        "ok": False,
        "mode": "ask",
        "intent": intent,
        "message": message,
        "args": args,
        "missing_slots": missing,
        "draft": draft,
        "pending": pending,
    }


def create_write_plan(db, intent: str, args: dict, text: str = ""):
    """Mint an approval plan from structured draft args (no chat extract)."""
    if intent not in WRITE_INTENTS:
        raise ValueError(f"unsupported intent: {intent}")
    args = dict(args or {})
    if intent in PRODUCT_WRITE_INTENTS:
        name = (args.get("name") or args.get("product_name") or "").strip()
        if not name:
            raise ValueError("name required")
        args.setdefault("name", name)
        if intent != "register_product":
            args.setdefault("product_name", args.get("product_name") or name)
        if intent == "register_product":
            args.setdefault("price", int(args.get("price") or 0))
            args.setdefault("stock", int(args.get("stock") or 0))
            args.setdefault("category", args.get("category") or "가족")
            args.setdefault("description", args.get("description") or "")
            args.setdefault("image_url", args.get("image_url") or "")
        if intent == "update_product" and args.get("new_name"):
            args["product_name"] = args.get("product_name") or name
            args["name"] = args["new_name"]
        label = text or f"{name} {intent}"
    else:
        label = text or intent
    missing = _missing_slot_keys(intent, args)
    if missing:
        raise ValueError(f"missing slots: {', '.join(missing)}")
    think = [f"구조화 초안 제출: {intent}", f"쓰기 인자: {_slot_summary(args)}"]
    return _do_write(db, label, intent, args, "write-draft", think)


def _dispatch_act(db, text, image_url, pending, intent, out, source, think):
    """Act/ask/write/read routing after extract decided mode=act."""
    active_draft = False
    # Resolve similar-name confirmation before normal pending merge
    if pending and isinstance(pending, dict) and pending.get("suggest"):
        p_intent = pending.get("intent")
        p_slots = dict(pending.get("slots") or {})
        choice = _resolve_name_suggest(text, pending.get("suggest") or {})
        if choice == "reject":
            think.append("이름 후보 거부 → 재입력 요청")
            pending_keep = {
                "intent": p_intent,
                "slots": p_slots,
                "draft": True,
                "suggest": {"query": (pending.get("suggest") or {}).get("query") or "", "candidates": []},
            }
            draft = _build_draft(p_intent, _write_args(p_intent, p_slots, image_url), p_slots)
            return _with_meta(
                {
                    "ok": False,
                    "mode": "ask",
                    "intent": p_intent,
                    "message": "알겠어요. 정확한 상품명을 다시 말씀해 주세요.",
                    "draft": draft,
                    "pending": pending_keep,
                },
                source,
                think,
                "agent-ask",
                p_intent or "unknown",
                "상품명을 다시 여쭤봤어요.",
            )
        if choice:
            think.append(f"이름 후보 확정: {choice} → 초안 카드 유지")
            p_slots["name"] = choice
            p_slots["product_name"] = choice
            args = _write_args(p_intent, p_slots, image_url)
            args["name"] = choice
            if p_intent != "register_product":
                args["product_name"] = choice
            missing = _missing_slot_keys(p_intent, args)
            return _with_meta(
                _ask_payload(p_intent, text, args, {**p_slots, **args}, missing),
                f"suggest+{source}",
                think,
                "agent-ask",
                p_intent or "unknown",
                "상품명을 확인했고, 초안 카드를 맞춰 두었어요.",
            )
        # Unclear reply with open candidates → re-prompt, keep pending
        cands = (pending.get("suggest") or {}).get("candidates") or []
        if cands and (
            intent == "unknown"
            or _YES_RE.match((text or "").strip())
            or len((text or "").strip()) <= 4
        ):
            think.append("이름 후보 확인 모호 → 재질문")
            draft = _build_draft(p_intent, _write_args(p_intent, p_slots, image_url), p_slots)
            return _with_meta(
                {
                    "ok": False,
                    "mode": "ask",
                    "intent": p_intent,
                    "message": _suggest_message(
                        (pending.get("suggest") or {}).get("query") or "",
                        cands,
                    ),
                    "candidates": cands,
                    "draft": draft,
                    "pending": pending,
                },
                source,
                think,
                "agent-ask",
                p_intent or "unknown",
                "어떤 상품인지 한 번 더 여쭤봤어요.",
            )

    if pending and isinstance(pending, dict) and pending.get("intent"):
        p_intent = pending.get("intent")
        p_slots = pending.get("slots") or {}
        if p_intent in WRITE_INTENTS or p_intent == "check_stock":
            if _should_continue_pending(p_intent, intent, out, pending=pending):
                think.append(
                    f"이전 요청 이어받기: {p_intent} · 기존 슬롯 {_slot_summary(p_slots)}"
                )
                intent = p_intent
                out = _merge_slots(p_slots, out)
                source = f"pending+{source}"
                if pending.get("draft") and p_intent in WRITE_INTENTS:
                    active_draft = True
            elif intent in READ_INTENTS:
                think.append("조회 요청 → 이전 pending 폐기")
            elif intent in WRITE_INTENTS and intent != p_intent:
                think.append(f"새 쓰기 인텐트 {intent} → pending 교체")

    if intent in READ_INTENTS:
        if intent in DOMAIN_READ_INTENTS:
            result = _do_domain_read(intent, slots=out, think=think, text=text)
            if result.get("mode") == "ask":
                return _with_meta(
                    result,
                    source,
                    think,
                    "agent-ask",
                    intent,
                    "조회에 필요한 내용을 다시 여쭤봤어요.",
                )
            result["pending"] = None
            return _with_meta(
                result,
                source if source != "fallback" else "rule",
                think,
                "agent-read",
                intent,
                "조회해서 바로 알려 드렸어요.",
            )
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
                    "재고를 보려면 상품명이 필요해서 여쭤봤어요.",
                )
            result = _do_read(db, intent, name, think=think, text=text)
            cat = result.get("catalog_source") or "db"
            result["pending"] = None
            return _with_meta(
                result,
                source,
                think,
                result.get("trace", {}).get("branch", "agent-read"),
                intent,
                (
                    "재고를 확인해서 바로 알려 드렸어요."
                    if result.get("ok")
                    else "그 상품을 찾지 못해서 다시 여쭤봤어요."
                ),
            )
        filt = _filter_summary(out)
        if intent == "list_products" and filt:
            think.append(f"목록 필터: {filt}")
        result = _do_read(db, intent, slots=out, think=think, text=text)
        result["pending"] = None
        cat = result.get("catalog_source") or "db"
        return _with_meta(
            result,
            source if source != "fallback" else "rule",
            think,
            "agent-read",
            intent,
            "조회해서 바로 알려 드렸어요.",
        )

    if intent in WRITE_INTENTS:
        inquiry_hit = None
        if intent == "answer_inquiry":
            from .domains import inquiry as inquiry_domain
            resolved_id, cand_rows, inquiry_hit = inquiry_domain.resolve_for_answer(
                out, think
            )
            if resolved_id:
                out["inquiry_id"] = resolved_id
                think.append(f"답글 대상 문의 확정: {resolved_id}")
            elif cand_rows:
                think.append(f"답글 대상 후보 {len(cand_rows)}건 → 선택 요청")
                lines = []
                for r in cand_rows[:5]:
                    lines.append(
                        f"- {r.get('customer_ref') or '고객'} · "
                        f"{r.get('title') or '(제목 없음)'}"
                    )
                miss = ["inquiry_id"] + (
                    ["answer"] if not (out.get("answer") or "").strip() else []
                )
                draft = _build_draft(
                    intent,
                    _write_args(intent, out, image_url),
                    out,
                    miss,
                )
                return _with_meta(
                    {
                        "ok": False,
                        "mode": "ask",
                        "intent": intent,
                        "message": (
                            "같은 조건의 미답변 문의가 여러 건 있어요. "
                            "목록에서 답변 달기를 누르시거나 문의 번호를 알려 주세요.\n"
                            + "\n".join(lines)
                        ),
                        "rows": cand_rows,
                        "columns": list(adapter.INQUIRY_COLUMNS),
                        "domain": "inquiry",
                        "draft": draft,
                        "pending": {"intent": intent, "slots": out, "draft": True},
                    },
                    source,
                    think,
                    "agent-ask",
                    intent,
                    "답할 문의를 골라 달라고 여쭤봤어요.",
                )
            # 채팅으로는 승인안을 바로 만들지 않고, 오른쪽 문의 카드 → 답변달기만 허용
            args = _write_args(intent, out, image_url)
            missing = _missing_slot_keys(intent, args)
            think.append(f"쓰기 인자: {_slot_summary(args)}")
            if missing:
                think.append(f"부족한 슬롯: {', '.join(missing)}")
            else:
                think.append("문의 답글 초안 카드 오픈 (승인안은 답변달기 후)")
            payload = _ask_payload(intent, text, args, out, missing)
            payload["draft"] = _build_draft(
                intent, args, out, missing, inquiry_row=inquiry_hit
            )
            return _with_meta(
                payload,
                source,
                think,
                "agent-ask",
                intent,
                (
                    "문의 답글에 필요한 내용을 여쭤봤어요."
                    if missing
                    else "문의 답글 초안을 오른쪽 카드에 열어 두었어요."
                ),
            )
        args = _write_args(intent, out, image_url)
        think.append(f"쓰기 인자: {_slot_summary(args)}")
        missing = _missing_slot_keys(intent, args)
        # Open draft session: sync card from chat, never mint plan until structured submit
        if active_draft or missing:
            if missing:
                think.append(f"부족한 슬롯: {', '.join(missing)}")
            else:
                think.append("초안 세션 유지 → 카드 동기화 (채팅으로 승인안 미생성)")
            return _with_meta(
                _ask_payload(intent, text, args, out, missing),
                source,
                think,
                "agent-ask",
                intent,
                (
                    "필요한 내용을 여쭤보고 초안 카드를 열어 두었어요."
                    if missing
                    else "말씀하신 내용을 오른쪽 초안 카드에 반영해 두었어요."
                ),
            )
        if intent == "register_product" and "stock" not in args:
            args["stock"] = int(out.get("stock") or 10)
        result = _do_write(db, text, intent, args, source, think)
        # Keep suggest/slot pending from ask; clear only after a real write plan
        if result.get("mode") == "write":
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
        "무엇을 도와드릴지 다시 여쭤봤어요.",
    )


def handle(db, text: str, image_url: str = "", pending: Optional[dict] = None,
           history: Optional[list] = None):
    """Route one agent utterance. Never enters customer classify/RAG pipeline.

    pending: 이전 ask에서 받은 {intent, slots} — 슬롯 이어채우기에 사용.
    history: 최근 대화 [{role, content}] — 지시어·후속 질문용.
    """
    # Name-suggest confirmation wins over help misclassification ("맞아")
    if pending and isinstance(pending, dict) and pending.get("suggest"):
        choice = _resolve_name_suggest(text, pending.get("suggest") or {})
        if choice is not None:
            think = [f"입력: {text}", "이름 후보 pending 우선 처리"]
            return _dispatch_act(db, text, image_url, pending, "unknown", {}, "pending", think)

    mode, intent, topic, out, source, think = _extract(db, text, history=history)

    if mode == "help":
        return _do_help(text, topic, source, think, history=history, pending=pending)

    return _dispatch_act(db, text, image_url, pending, intent, out, source, think)


def stream_events(db, text: str, image_url: str = "", pending: Optional[dict] = None,
                  history: Optional[list] = None) -> Iterator[dict]:
    """Yield SSE-shaped dicts: meta | token | result | done.

    help: meta → token* → done(full help payload)
    act/ask/write/read: meta → result(full JSON) → done
    """
    if pending and isinstance(pending, dict) and pending.get("suggest"):
        if _resolve_name_suggest(text, pending.get("suggest") or {}) is not None:
            result = handle(db, text, image_url=image_url, pending=pending, history=history)
            yield {
                "event": "meta",
                "mode": result.get("mode") or "ask",
                "intent": result.get("intent") or "unknown",
                "topic": "general",
                "think": list(result.get("think") or []),
            }
            yield {"event": "result", "result": result}
            yield {"event": "done", "result": result}
            return

    mode, intent, topic, out, source, think = _extract(db, text, history=history)
    yield {
        "event": "meta",
        "mode": mode,
        "intent": intent if mode == "act" else "help",
        "topic": topic,
        "think": list(think),
    }
    if mode == "help":
        message = _compose_help_message(text, topic, _normalize_history(history), think)
        for chunk in iter_text_chunks(message, size=2):
            yield {"event": "token", "text": chunk}
        result = _with_meta(
            {
                "ok": True,
                "mode": "help",
                "intent": "help",
                "topic": topic,
                "message": message,
                "pending": pending if isinstance(pending, dict) else None,
            },
            source,
            think,
            "agent-help",
            "help",
            "사용법만 안내해 드렸어요. 실행은 하지 않았어요.",
        )
        yield {"event": "done", "result": result}
        return

    result = _dispatch_act(db, text, image_url, pending, intent, out, source, think)
    yield {"event": "result", "result": result}
    yield {"event": "done", "result": result}
