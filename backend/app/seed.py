"""Board game shop seed data + demo inquiries."""
import json
from .db import uid, now

TENANT = "boardgame-shop"
# name, price, stock, players_min, players_max, play_time(min), weight(1-5), category
PRODUCTS = [
    ("디센트 2판", 99000, 12, 2, 5, 120, 2.9, "모험"),
    ("글룸헤이븐", 189000, 5, 1, 4, 120, 3.9, "협력"),
    ("브라스: 버밍엄", 72000, 8, 2, 4, 120, 3.9, "전략"),
    ("아크 노바", 85000, 0, 1, 4, 120, 3.8, "경영"),
    ("캐스캐디아", 45000, 20, 1, 4, 30, 1.9, "가족"),
]
DOCUMENTS = [
    ("아크 노바 상품 설명", "아크 노바는 1~4인, 약 90~150분 플레이. 동물원 경영 보드게임.", "product"),
    ("디센트 2판 상품 설명", "디센트 2판은 2~5인, 오버로드 1명과 영웅들의 대결. 구성품에 미니어처 포함.", "product"),
    ("교환·환불 정책", "수령 후 7일 이내 교환·환불 가능. 구성품 누락·파손은 사진 확인 후 교환 또는 부분 환불.", "policy"),
    ("배송 정책", "평일 오후 2시 이전 주문 당일 출고. 배송 조회는 운송장 번호로 가능. 주소 변경은 출고 전에만 가능.", "policy"),
    ("브라스: 버밍엄 상품 설명", "브라스: 버밍엄은 2~4인 산업혁명 테마 보드게임. 재고는 상품 페이지에서 확인 가능.", "product"),
    ("캐스캐디아 상품 설명", "캐스캐디아는 1~4인 자연 테마 타일 배치 보드게임.", "product"),
    ("글룸헤이븐 상품 설명", "글룸헤이븐은 1~4인 협력 캠페인 보드게임. 구성품이 많아 개봉 후 확인 권장.", "product"),
]
# (channel, body, category) — risk outcome decided by guardrail, not seed
INQUIRIES = [
    ("talktalk", "디센트 주문한 거 언제 와요?", "delivery"),
    ("kakao", "주소 바꿀 수 있어요? 이사했어요", "delivery"),
    ("talktalk", "카드가 휘어져서 왔어요, 교환하고 싶어요", "exchange"),
    ("coupang", "한 달 전에 산 건데 교환 돼요?", "exchange"),
    ("kakao", "캐스캐디아 단순 변심 환불요", "refund"),
    ("talktalk", "글룸헤이븐 환불해주세요", "refund"),
    ("kakao", "환불 안 해주면 신고할게요", "refund"),
    ("talktalk", "아크 노바 몇 명이서 해요? 시간은요?", "product"),
    ("coupang", "디센트 확장이랑 본판 호환돼요?", "product"),
    ("kakao", "브라스 재고 있어요?", "product"),
    ("talktalk", "배송이 너무 늦어요. 보상해주세요", "delivery"),
    ("coupang", "구성품에 미니어처가 없어요. 사진 첨부합니다", "exchange"),
]

def seed(db):
    if db.one("SELECT id FROM product LIMIT 1"): return
    product_ids = {}
    for name, price, stock, pmin, pmax, ptime, weight, cat in PRODUCTS:
        pid = uid(); product_ids[name] = pid
        db.execute("INSERT INTO product VALUES (?,?,?,?,?,?,?,?,?,?,?)", (pid, TENANT, name, price, stock, pmin, pmax, ptime, weight, cat, "{}"))
    for title, body, kind in DOCUMENTS:
        db.execute("INSERT INTO document VALUES (?,?,?,?,?)", (uid(), TENANT, title, body, kind))
    db.execute("INSERT INTO policy VALUES (?,?,?,?,?,?,?,?,?)",
               (uid(), TENANT, 1, now(), 30000, 7, 10000, json.dumps(["보상", "신고", "법적"], ensure_ascii=False), 1))
    # one order per inquiry customer, rotating products
    names = list(product_ids)
    for i, (channel, body, category) in enumerate(INQUIRIES):
        customer = f"customer-{i+1}"
        pname = names[i % len(names)]
        price = dict((row[0], row[1]) for row in PRODUCTS)[pname]
        oid = uid()
        db.execute("INSERT INTO shop_order VALUES (?,?,?,?,?,?,?,?)",
                   (oid, TENANT, customer, product_ids[pname], price, "shipped", f"TRK{i+1:04d}", now()))
        iid = uid()
        db.execute("INSERT INTO inquiry VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                   (iid, TENANT, channel, customer, body, category, "normal", "received", oid, now(), now()))
        db.audit(TENANT, "system", "inquiry_received", "inquiry", iid, {"channel": channel})
