"""Fixed help playbooks for operator agent (no RAG).

Topics map to short Korean sections. LLM answers must stay inside these texts.
"""

HELP_TOPICS = (
    "register_product",
    "update_product",
    "adjust_stock",
    "hide_product",
    "delete_product",
    "list_products",
    "list_members",
    "list_orders",
    "list_inquiries",
    "approval",
    "shop_admin",
    "capabilities",
    "general",
)

# Stamp Desk agent how-to
DESK = {
    "capabilities": """
## Stamp Desk 에이전트가 할 수 있는 일
- 조회(R): 상품·회원·주문·고객 문의. 승인 없이 바로 답함.
- 상품 쓰기: 등록·수정·재고·비공개·삭제. 승인 후 샵 반영.
- 문의/주문 쓰기: 문의 답변, 주문·문의 상태 변경. 승인 후 반영.
- 도우미: 사용법·어드민 절차 설명만. 실행 제안 없음.
예시: "상품 리스트", "회원 목록", "주문 현황", "문의 목록", "윙스팬 재고 알려줘".
""",
    "register_product": """
## Stamp Desk에서 상품 등록하는 방법
새 상품(보드게임 등)을 추가·등록할 때 필요한 정보:
- 필수: 상품명(이름), 가격, 재고
- 선택: 카테고리(가족·전략·협력·모험·경영), 설명, 이미지(사진)
채팅에 자연어로 말합니다. 예: "윙스팬 55000원 재고 10개로 등록해줘".
필수값이 빠지면 에이전트가 되묻습니다. 충분하면 승인 카드가 뜹니다.
승인해야 샵 DB에 등록되고, 거절하면 반영되지 않습니다.
조회용 SQL이나 raw SQL을 샵에 보내지 않습니다.
""",
    "update_product": """
## Stamp Desk에서 상품 수정하는 방법
기존 상품명과 바꿀 값을 말합니다. 예: "윙스팬 가격 52000원으로 바꿔줘", "윙스팬 설명을 …로 수정".
이름 변경은 "A를 B로 바꿔줘" 형태. 승인 카드 확인 후 승인해야 반영됩니다.
""",
    "adjust_stock": """
## Stamp Desk에서 재고 조정하는 방법
예: "윙스팬 재고 3개 늘려줘", "윙스팬 재고 2개 줄여줘".
승인 후 샵 재고가 바뀝니다. 단순 확인만이면 "윙스팬 재고 알려줘"(조회).
""",
    "hide_product": """
## Stamp Desk에서 상품 비공개하는 방법
예: "윙스팬 비공개로 해줘", "윙스팬 숨겨줘".
승인 후 비공개 처리됩니다. 영구 삭제가 아니라 숨김입니다. 삭제하려면 "삭제해줘"라고 말하세요.
""",
    "delete_product": """
## Stamp Desk에서 상품 삭제하는 방법
예: "윙스팬 삭제할래", "테스트 상품 지워줘".
승인 후 샵에서 영구 삭제됩니다. 비공개(숨김)와 다르며 되돌리기 어렵습니다.
""",
    "list_products": """
## Stamp Desk에서 상품·재고 조회하는 방법
예: "상품 리스트 가져와", "50000원보다 비싼 상품만", "재고 10개 미만인 상품 이름만",
"비공개 상품 보여줘", "공개 상품만", "전체 상품(공개·비공개)".
필터(가격·재고·이름·카테고리·공개/비공개)와 보여줄 컬럼을 에이전트가 정한 뒤 어댑터로 조회합니다.
비공개·전체 목록은 샵 어댑터가 숨김 행을 안 줄 때 관리자 목록 API로 보정합니다.
승인 없이 바로 표로 답합니다. Desk가 샵에 raw SQL을 보내지 않습니다.
""",
    "list_members": """
## 회원 조회
예: "회원 목록 보여줘", "문채원의 회원 정보", "VIP 회원 보여줘", "포인트 2000 이상 회원".
이름·이메일 검색, 등급(VIP·골드·일반), 포인트 구간 필터를 지원합니다.
샵 관리자 회원 API로 조회하며 승인 없이 바로 답합니다.
""",
    "list_orders": """
## 주문 조회
예: "주문 현황", "문채원의 주문", "배송중 주문 보여줘", "5만원 이상 주문".
고객명·상태(결제완료·배송중·배송완료)·금액·운송장으로 필터할 수 있습니다.
목록은 관리자 주문 API, 단건은 어댑터 주문 조회로 가져옵니다.
상태 변경은 승인 카드 후 반영됩니다.
""",
    "list_inquiries": """
## 고객 문의 조회·답변
예: "문의 목록", "대기 문의 보여줘", "답글 있는 문의", "정도윤의 문의".
대기/답변 여부는 status와 답글(answer) 유무를 함께 봅니다.
답글 달기 예: "정도윤 문의에 내일 입고 예정입니다 라고 답변해줘".
오른쪽 초안 카드에서 문의 ID·답글을 확인한 뒤 생성 → 승인하면 샵에 반영됩니다.
Desk 내부 승인 인박스와는 별개의 샵 고객 문의입니다.
""",
    "approval": """
## 승인 카드가 뜨는 이유
등록·수정·재고 증감·비공개·삭제처럼 샵 데이터를 바꾸는 요청은 처리안을 만든 뒤 사람이 승인해야 합니다.
조회는 승인 없이 바로 답합니다. 승인 전 샵 DB는 바뀌지 않습니다.
""",
    "general": """
## 일반 안내
이 탭은 쇼핑몰 운영 에이전트입니다. 고객 상담 문의와는 별도입니다.
할 수 있는 일·예시 문장·승인 의미가 궁금하면 "뭐 할 수 있어?" 또는 "상품 등록 방법"처럼 물어보세요.
""",
}

# Shop admin / ops procedures (fixed copy — do not invent beyond this)
SHOP = {
    "shop_admin": """
## 한판 즐겨봐 어드민에서 하는 방법 (요약)
관리자: https://admin.hyeheaglab.com/admin · 상점: https://shop.hyeheaglab.com
- 상품 추가: 어드민 상품 메뉴에서 신규 등록 → 이름·가격·재고·카테고리·이미지 입력 후 저장.
- 상품 수정: 상품 목록에서 해당 상품 선택 → 가격·설명·재고 등 수정 후 저장.
- 재고: 상품 상세/재고 항목에서 수량 변경.
- 비공개/숨김: 상품 공개 여부를 끄거나 숨김 처리.
- 삭제: 상품을 목록에서 영구 제거(어드민 삭제).
Stamp Desk 채팅으로도 같은 종류의 작업을 요청할 수 있으며, 변경은 승인 후 어댑터 API로 반영됩니다.
""",
    "register_product": """
## 어드민에서 상품 등록
필수 입력: 이름, 가격, 재고. 선택: 카테고리, 이미지.
어드민 상품 등록 화면에서 입력해 저장합니다.
Stamp Desk에서는 채팅으로 같은 정보를 말하면 승인 후 어댑터로 등록됩니다.
""",
    "update_product": """
## 어드민에서 상품 수정
상품 목록에서 선택해 가격·설명·이름 등을 고친 뒤 저장합니다.
""",
    "adjust_stock": """
## 어드민에서 재고 변경
상품 상세의 재고 수량을 직접 수정하거나 재고 조정 기능을 사용합니다.
""",
    "hide_product": """
## 어드민에서 비공개
상품의 공개/표시 설정을 끄거나 숨김 처리합니다.
""",
    "delete_product": """
## 어드민에서 삭제
상품 목록에서 해당 상품을 삭제합니다. 숨김이 아니라 영구 제거입니다.
""",
}


def section_for(topic: str) -> str:
    """Merge Desk + shop snippets for a topic."""
    topic = topic if topic in HELP_TOPICS else "general"
    parts = []
    if topic in DESK:
        parts.append(DESK[topic].strip())
    if topic in SHOP:
        parts.append(SHOP[topic].strip())
    if topic == "shop_admin":
        parts = [SHOP["shop_admin"].strip(), DESK["capabilities"].strip()]
    if topic == "capabilities":
        parts = [DESK["capabilities"].strip(), SHOP["shop_admin"].strip()]
    if not parts:
        parts = [DESK["general"].strip()]
    return "\n\n".join(parts)
