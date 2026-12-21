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
## 제가 도와드릴 수 있는 일
- 조회: 상품·회원·주문·고객 문의를 바로 확인해 드려요.
- 상품 변경: 등록·수정·재고·비공개·삭제. 승인해 주셔야 쇼핑몰에 반영돼요.
- 문의·주문 변경: 문의 답변, 주문·문의 상태 변경. 역시 승인 후에 반영돼요.
- 사용법: 방법만 물어보시면 설명만 드려요. 바로 실행하지는 않아요.
예시: "상품 목록", "회원 목록", "주문 현황", "문의 목록", "윙스팬 재고 알려줘".
""",
    "register_product": """
## 상품 등록하는 방법
새 상품을 등록하실 때 필요한 정보예요.
- 필수: 상품명, 가격, 재고
- 선택: 카테고리(가족·전략·협력·모험·경영), 설명, 사진
채팅으로 편하게 말씀하시면 돼요. 예: "윙스팬 55000원 재고 10개로 등록해줘".
빠진 값이 있으면 제가 다시 여쭤보고, 충분하면 승인 카드를 올려 드려요.
승인해 주셔야 쇼핑몰에 등록되고, 반려하시면 반영되지 않아요.
""",
    "update_product": """
## 상품 수정하는 방법
기존 상품명과 바꿀 내용을 말씀해 주세요. 예: "윙스팬 가격 52000원으로 바꿔줘", "윙스팬 설명을 …로 수정".
이름 변경은 "A를 B로 바꿔줘"처럼 말씀하시면 돼요. 승인 카드를 확인하신 뒤 승인해 주셔야 반영돼요.
""",
    "adjust_stock": """
## 재고 조정하는 방법
예: "윙스팬 재고 3개 늘려줘", "윙스팬 재고 2개 줄여줘".
승인해 주셔야 쇼핑몰 재고가 바뀌어요. 확인만 하시면 "윙스팬 재고 알려줘"라고 말씀해 주세요.
""",
    "hide_product": """
## 상품을 비공개하는 방법
예: "윙스팬 비공개로 해줘", "윙스팬 숨겨줘".
승인해 주셔야 비공개 처리돼요. 지우는 게 아니라 숨기는 거예요. 삭제하시려면 "삭제해줘"라고 말씀해 주세요.
""",
    "delete_product": """
## 상품을 삭제하는 방법
예: "윙스팬 삭제할래", "테스트 상품 지워줘".
승인해 주셔야 쇼핑몰에서 완전히 삭제돼요. 비공개와는 다르고, 되돌리기 어려워요.
""",
    "list_products": """
## 상품·재고를 조회하는 방법
예: "상품 목록 보여줘", "50000원보다 비싼 상품만", "재고 10개 미만인 상품 이름만",
"비공개 상품 보여줘", "공개 상품만", "전체 상품(공개·비공개)".
가격·재고·이름·카테고리·공개 여부로 골라서 보여 드릴 수 있어요.
승인 없이 바로 표로 알려 드려요.
""",
    "list_members": """
## 회원 조회
예: "회원 목록 보여줘", "문채원의 회원 정보", "VIP 회원 보여줘", "포인트 2000 이상 회원".
이름·이메일로 찾거나, 등급(VIP·골드·일반), 포인트 구간으로 골라 볼 수 있어요.
승인 없이 바로 알려 드려요.
""",
    "list_orders": """
## 주문 조회
예: "주문 현황", "문채원의 주문", "배송중 주문 보여줘", "5만원 이상 주문".
고객명·상태(결제완료·배송중·배송완료)·금액·운송장으로 골라 볼 수 있어요.
상태 변경은 승인 카드를 확인하신 뒤에 반영돼요.
""",
    "list_inquiries": """
## 고객 문의 조회·답변
예: "문의 목록", "대기 문의 보여줘", "답글 있는 문의", "정도윤의 문의".
대기인지 답변이 끝났는지는 상태와 답글 유무를 함께 봐요.
답글 예: "정도윤 문의에 내일 입고 예정입니다 라고 답변해줘".
오른쪽 초안 카드에서 문의와 답글을 확인하신 뒤 생성하면, 승인해 주셔야 쇼핑몰에 반영돼요.
여기는 쇼핑몰 고객 문의를 다루는 곳이에요.
""",
    "approval": """
## 승인 카드가 뜨는 이유
등록·수정·재고·비공개·삭제처럼 쇼핑몰 내용을 바꾸는 요청은, 제가 변경안을 올려 드린 뒤 직접 승인해 주셔야 해요.
조회는 승인 없이 바로 알려 드려요. 승인하시기 전에는 쇼핑몰이 바뀌지 않아요.
""",
    "general": """
## 일반 안내
여기는 쇼핑몰 운영을 돕는 자리예요. 고객 상담과는 별개예요.
할 수 있는 일이나 승인 의미가 궁금하시면 "뭐 할 수 있어?" 또는 "상품 등록 방법"처럼 물어봐 주세요.
""",
}

# Shop admin / ops procedures (fixed copy — do not invent beyond this)
SHOP = {
    "shop_admin": """
## 한판 즐겨봐 관리 화면에서 하는 방법
관리 화면: https://admin.hyeheaglab.com/admin · 상점: https://shop.hyeheaglab.com
- 상품 추가: 상품 메뉴에서 새로 등록하고, 이름·가격·재고·카테고리·이미지를 넣은 뒤 저장해요.
- 상품 수정: 상품 목록에서 해당 상품을 고른 뒤 가격·설명·재고 등을 바꾸고 저장해요.
- 재고: 상품 상세의 재고에서 수량을 바꿔요.
- 비공개: 상품 공개를 끄거나 숨김 처리해요.
- 삭제: 목록에서 상품을 완전히 지워요.
여기 채팅으로도 같은 일을 부탁하실 수 있고, 변경은 승인해 주셔야 반영돼요.
""",
    "register_product": """
## 관리 화면에서 상품 등록
필수: 이름, 가격, 재고. 선택: 카테고리, 이미지.
상품 등록 화면에서 입력하고 저장하시면 돼요.
여기에서는 채팅으로 같은 정보를 말씀하시면, 승인 후에 등록돼요.
""",
    "update_product": """
## 관리 화면에서 상품 수정
상품 목록에서 고른 뒤 가격·설명·이름 등을 바꾸고 저장하시면 돼요.
""",
    "adjust_stock": """
## 관리 화면에서 재고 변경
상품 상세의 재고 수량을 직접 바꾸시면 돼요.
""",
    "hide_product": """
## 관리 화면에서 비공개
상품의 공개 설정을 끄거나 숨김 처리하시면 돼요.
""",
    "delete_product": """
## 관리 화면에서 삭제
상품 목록에서 해당 상품을 삭제하시면 돼요. 숨김이 아니라 완전히 지우는 거예요.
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
