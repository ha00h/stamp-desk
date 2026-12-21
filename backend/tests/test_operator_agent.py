import sys, unittest
from unittest.mock import patch
sys.path.insert(0, "backend")
from app.adapter import AdapterError
from app.db import DB
from app.seed import seed
from app import operator_agent

def _llm_from_rules(db):
    """Deterministic LLM stand-in: rules for intent; filters/columns for R spec."""
    def fake(system, user, schema, timeout=None):
        props = (schema or {}).get("properties") or {}
        # R filters/columns writer
        if "columns" in props and "sql_preview" in props:
            req = user
            if "사용자 요청:" in user:
                req = user.split("사용자 요청:", 1)[1].strip()
            products = operator_agent._known_products(db)
            slots = operator_agent._rule_slots(req, products)
            name_eq = ""
            name_like = ""
            if "상품명인" in req or "이름이" in req:
                name_eq = slots.get("name") or ""
                if not name_eq:
                    for p in products:
                        if p["name"] in req:
                            name_eq = p["name"]
                            break
            stock_lt = int(slots.get("stock_lt") or 0)
            min_price = int(slots.get("min_price") or 0)
            visible = slots.get("visible")
            try:
                visible_n = int(visible) if visible is not None else 2
            except (TypeError, ValueError):
                visible_n = 2
            columns = "id,name,price,stock,category,visible"
            if stock_lt or ("재고" in req and "상품명" in req and "만" in req):
                columns = "id,name,stock"
            elif "이름만" in req and "재고" not in req:
                columns = "id,name"
            if visible_n in (0, 1, -1) and "visible" not in columns:
                columns = columns + ",visible"
            filters = {}
            if name_eq:
                filters["name_eq"] = name_eq
            if stock_lt:
                filters["stock_lt"] = stock_lt
            if min_price:
                filters["min_price"] = min_price
            if visible_n in (0, 1, -1):
                filters["visible"] = visible_n
            from app import adapter as ad
            sql = ad.product_list_sql(filters, columns)
            return {
                "columns": columns,
                "name_eq": name_eq,
                "name_like": name_like,
                "min_price": min_price,
                "max_price": 0,
                "min_stock": 0,
                "max_stock": 0,
                "stock_lt": stock_lt,
                "stock_gt": 0,
                "category": "",
                "visible": visible_n,
                "sql_preview": sql,
            }

        products = operator_agent._known_products(db)
        text = user
        if "현재 요청:" in user:
            text = user.split("현재 요청:", 1)[1].strip()
        elif "최근 대화:" in user:
            # history-prefixed extract message — last line-ish
            text = user.strip().splitlines()[-1]
            if text.startswith("현재 요청:"):
                text = text.split(":", 1)[1].strip()
        help_topic = operator_agent._rule_help_topic(text)
        ruled = operator_agent._rule_intent(text, products)
        slots = operator_agent._rule_slots(text, products)
        empty = {
            "name": "",
            "price": 0,
            "stock": 0,
            "delta": 0,
            "category": "",
            "description": "",
            "min_price": 0,
            "max_price": 0,
            "min_stock": 0,
            "max_stock": 0,
            "stock_lt": 0,
            "stock_gt": 0,
            "visible": 2,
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
            "has_answer": 2,
            "status": "",
            "answer": "",
        }
        if help_topic and operator_agent.HELP_HINT_RE.search(text):
            # Mixed: how-to + act verb → help only
            return {
                "mode": "help",
                "intent": "unknown",
                "topic": help_topic,
                **empty,
            }
        if not ruled:
            if help_topic:
                return {
                    "mode": "help",
                    "intent": "unknown",
                    "topic": help_topic,
                    **empty,
                }
            return None
        max_stock = slots.get("max_stock")
        vis = slots.get("visible")
        try:
            visible = int(vis) if vis is not None else 2
        except (TypeError, ValueError):
            visible = 2
        return {
            "mode": "act",
            "intent": ruled,
            "topic": "general",
            "name": slots.get("name") or "",
            "price": int(slots.get("price") or 0),
            "stock": int(slots.get("stock") or 0),
            "delta": int(slots.get("delta") or 0),
            "category": slots.get("category") or "",
            "description": slots.get("description") or "",
            "min_price": int(slots.get("min_price") or 0),
            "max_price": int(slots.get("max_price") or 0),
            "min_stock": int(slots.get("min_stock") or 0),
            "max_stock": int(max_stock) if max_stock is not None else 0,
            "stock_lt": int(slots.get("stock_lt") or 0),
            "stock_gt": int(slots.get("stock_gt") or 0),
            "visible": visible,
            "order_id": slots.get("order_id") or "",
            "inquiry_id": slots.get("inquiry_id") or "",
            "member_q": slots.get("member_q") or "",
            "grade": slots.get("grade") or "",
            "min_point": int(slots.get("min_point") or 0),
            "max_point": int(slots.get("max_point") or 0),
            "point_lt": int(slots.get("point_lt") or 0),
            "point_gt": int(slots.get("point_gt") or 0),
            "order_q": slots.get("order_q") or "",
            "min_total": int(slots.get("min_total") or 0),
            "max_total": int(slots.get("max_total") or 0),
            "tracking_no": slots.get("tracking_no") or "",
            "inquiry_q": slots.get("inquiry_q") or "",
            "has_answer": (
                1 if slots.get("has_answer") is True
                else 0 if slots.get("has_answer") is False
                else 2
            ),
            "status": slots.get("status") or "",
            "answer": slots.get("answer") or "",
        }
    return fake


class OperatorAgentTest(unittest.TestCase):
    def setUp(self):
        self.db = DB(); seed(self.db)
        # Patch the implementation module (package __getattr__ does not intercept setattr)
        self._llm_patch = patch.object(
            operator_agent.agent, "chat_json", side_effect=_llm_from_rules(self.db)
        )
        self._llm_patch.start()
        self.addCleanup(self._llm_patch.stop)
        self._text_patch = patch.object(operator_agent.agent, "chat_text", return_value=None)
        self._text_patch.start()
        self.addCleanup(self._text_patch.stop)

    def _offline(self):
        """Force local DB path (shop adapter unavailable)."""
        return patch.object(
            operator_agent.agent.adapter, "list_products", side_effect=AdapterError("offline")
        )

    def test_list_products_is_read_branch(self):
        with self._offline():
            r = operator_agent.handle(self.db, "상품 리스트 가져와")
        self.assertTrue(r["ok"])
        self.assertEqual(r["mode"], "read")
        self.assertEqual(r["intent"], "list_products")
        self.assertGreaterEqual(len(r["products"]), 5)
        self.assertEqual(r["trace"]["branch"], "agent-read")
        self.assertTrue(r.get("think"))
        self.assertTrue(any("LLM 우선 분류" in s for s in r["think"]))
        self.assertEqual(r["trace"]["source"], "llm")

    def test_list_products_min_price_filter(self):
        with self._offline():
            r = operator_agent.handle(self.db, "50000원 보다 비싼 상품만 보여줘")
        self.assertTrue(r["ok"])
        self.assertEqual(r["mode"], "read")
        self.assertEqual(r["intent"], "list_products")
        self.assertTrue(r["products"])
        self.assertTrue(all(p["price"] >= 50000 for p in r["products"]))
        self.assertNotIn("캐스캐디아", [p["name"] for p in r["products"]])
        self.assertIn("50,000원 이상", r["message"])
        self.assertTrue(any("참고 SQL:" in s or "어댑터 요청:" in s for s in r["think"]))
        self.assertTrue(any("price >=" in s for s in r["think"]))
        self.assertEqual(r["filters"].get("min_price"), 50000)

    def test_list_products_stock_lt_filter(self):
        with self._offline():
            r = operator_agent.handle(self.db, "재고가 10개 미만인 상품의 이름만 알려줘")
        self.assertTrue(r["ok"])
        self.assertEqual(r["mode"], "read")
        self.assertEqual(r["intent"], "list_products")
        self.assertTrue(r["products"])
        self.assertTrue(all(int(p.get("stock") or 0) < 10 for p in r["products"]))
        self.assertEqual(r["filters"].get("stock_lt"), 10)
        self.assertTrue(any("filters:" in s for s in r["think"]))
        self.assertTrue(any("참고 SQL:" in s for s in r["think"]))
        self.assertIn("name", r.get("columns") or [])
        self.assertIn("stock", r.get("columns") or [])

    def test_list_products_name_stock_columns(self):
        with self._offline():
            r = operator_agent.handle(self.db, "재고와 상품명만 보여줘")
        self.assertTrue(r["ok"])
        self.assertEqual(r["intent"], "list_products")
        self.assertTrue(any("columns:" in s for s in r["think"]))
        cols = [c for c in (r.get("columns") or []) if c != "id"]
        self.assertEqual(set(cols), {"name", "stock"})
        for p in r["products"]:
            self.assertIn("name", p)
            self.assertIn("stock", p)
            self.assertNotIn("price", p)
            self.assertNotIn("category", p)

    def test_list_products_name_eq_filter(self):
        with self._offline():
            r = operator_agent.handle(self.db, "캐스캐디아가 상품명인 목록을 가져와줘")
        self.assertTrue(r["ok"])
        self.assertEqual(r["intent"], "list_products")
        self.assertEqual(r["filters"].get("name_eq"), "캐스캐디아")
        self.assertTrue(r["products"])
        self.assertTrue(all(p.get("name") == "캐스캐디아" for p in r["products"]))
        self.assertTrue(any("name_eq" in s or "상품명=캐스캐디아" in s for s in r["think"]))

    def test_list_products_hidden_visible_filter(self):
        catalog = [
            {"id": "p1", "name": "공개게임", "price": 10000, "stock": 3, "category": "가족", "visible": 1},
            {"id": "p2", "name": "숨긴게임", "price": 20000, "stock": 1, "category": "전략", "visible": 0},
        ]
        with patch.object(operator_agent.agent.adapter, "list_products", side_effect=lambda f=None, c=None: (
            [p for p in catalog if (f or {}).get("visible", 1) == -1
             or int(p.get("visible", 1)) == int((f or {}).get("visible", 1))],
            {"http": "mock", "sql": "", "filters": f or {}, "columns": c or [], "raw_count": 2, "count": 1},
        )):
            r = operator_agent.handle(self.db, "비공개 상품 보여줘")
        self.assertTrue(r["ok"])
        self.assertEqual(r["mode"], "read")
        self.assertEqual(r["intent"], "list_products")
        self.assertEqual(r["filters"].get("visible"), 0)
        self.assertTrue(r["products"])
        self.assertTrue(all(int(p.get("visible", 1)) == 0 for p in r["products"]))
        self.assertIn("비공개", r["message"])

    def test_hide_still_write_when_action(self):
        with self._offline():
            r = operator_agent.handle(self.db, "아크 노바 비공개로 해줘")
        self.assertEqual(r["intent"], "hide_product")
        self.assertIn(r["mode"], ("write", "ask"))

    def test_list_members_domain_read(self):
        sample = [
            {"id": "m1", "email": "a@x.com", "name": "홍길동", "grade": "일반", "point": 100},
            {"id": "m2", "email": "b@x.com", "name": "김철수", "grade": "VIP", "point": 500},
        ]
        with self._offline(), patch.object(
            operator_agent.agent.adapter, "list_members", return_value=(sample, {"http": "mock"})
        ):
            r = operator_agent.handle(self.db, "회원 목록 보여줘")
        self.assertTrue(r["ok"])
        self.assertEqual(r["mode"], "read")
        self.assertEqual(r["intent"], "list_members")
        self.assertEqual(r.get("domain"), "member")
        self.assertEqual(len(r.get("rows") or []), 2)

    def test_list_members_info_phrase_no_q_filter(self):
        """'회원 정보를 가져와줘'에서 '정보를'을 검색어로 쓰지 않는다."""
        sample = [
            {"id": "m1", "email": "a@x.com", "name": "홍길동", "grade": "일반", "point": 100},
            {"id": "m2", "email": "b@x.com", "name": "김철수", "grade": "VIP", "point": 500},
        ]
        with self._offline(), patch.object(
            operator_agent.agent.adapter,
            "list_members",
            return_value=(sample, {"http": "mock"}),
        ) as mock_list:
            r = operator_agent.handle(self.db, "회원 정보를 가져와줘")
        self.assertTrue(r["ok"])
        self.assertEqual(r["intent"], "list_members")
        self.assertEqual(len(r.get("rows") or []), 2)
        self.assertFalse((r.get("filters") or {}).get("q"))
        call_filters = mock_list.call_args.args[0] if mock_list.call_args.args else {}
        self.assertFalse((call_filters or {}).get("q"))
        self.assertNotIn("정보를", r.get("message", ""))

    def test_list_members_search_keeps_real_q(self):
        sample = [
            {"id": "m1", "email": "a@x.com", "name": "홍길동", "grade": "일반", "point": 100},
        ]
        with self._offline(), patch.object(
            operator_agent.agent.adapter,
            "list_members",
            return_value=(sample, {"http": "mock"}),
        ) as mock_list:
            r = operator_agent.handle(self.db, "회원 홍길동 찾아줘")
        self.assertTrue(r["ok"])
        self.assertEqual(r["intent"], "list_members")
        call_filters = mock_list.call_args.args[0] if mock_list.call_args.args else {}
        self.assertEqual((call_filters or {}).get("q"), "홍길동")

    def test_list_members_possessive_name_q(self):
        """'문채원의 회원 정보' → member_q=문채원, 기본 컬럼 name/email/grade/point."""
        sample = [
            {"id": "m1", "name": "문채원", "email": "c@x.com", "grade": "일반", "point": 10},
        ]
        with self._offline(), patch.object(
            operator_agent.agent.adapter,
            "list_members",
            return_value=(sample, {"http": "mock"}),
        ) as mock_list:
            r = operator_agent.handle(self.db, "문채원의 회원 정보를 보여줘")
        self.assertTrue(r["ok"])
        call_filters = mock_list.call_args.args[0] if mock_list.call_args.args else {}
        self.assertEqual((call_filters or {}).get("q"), "문채원")
        self.assertEqual(r.get("columns"), ["id", "name", "email", "grade", "point"])

    def test_list_members_email_only_columns(self):
        sample = [
            {"id": "m1", "email": "a@x.com", "name": "홍길동", "grade": "일반", "point": 0},
        ]
        with self._offline(), patch.object(
            operator_agent.agent.adapter,
            "list_members",
            return_value=(sample, {"http": "mock"}),
        ) as mock_list:
            r = operator_agent.handle(self.db, "회원 이메일만 보여줘")
        self.assertTrue(r["ok"])
        self.assertEqual(r["intent"], "list_members")
        cols = mock_list.call_args.args[1] if len(mock_list.call_args.args) > 1 else []
        self.assertEqual(cols, ["id", "name", "email"])
        self.assertEqual(r.get("columns"), ["id", "name", "email"])

    def test_list_members_grade_filter(self):
        sample = [
            {"id": "m1", "name": "A", "email": "a@x.com", "grade": "VIP", "point": 100},
            {"id": "m2", "name": "B", "email": "b@x.com", "grade": "일반", "point": 50},
        ]
        with self._offline(), patch.object(
            operator_agent.agent.adapter,
            "list_members",
            side_effect=lambda f=None, c=None: (
                [r for r in sample if not (f or {}).get("grade") or r["grade"] == (f or {}).get("grade")],
                {"http": "mock", "filters": f or {}},
            ),
        ) as mock_list:
            r = operator_agent.handle(self.db, "VIP 회원 보여줘")
        self.assertTrue(r["ok"])
        self.assertEqual(r["intent"], "list_members")
        call_filters = mock_list.call_args.args[0] if mock_list.call_args.args else {}
        self.assertEqual((call_filters or {}).get("grade"), "VIP")
        self.assertIn("VIP 등급", r.get("message", ""))

    def test_list_members_min_point_filter(self):
        sample = [
            {"id": "m1", "name": "A", "email": "a@x.com", "grade": "VIP", "point": 3000},
        ]
        with self._offline(), patch.object(
            operator_agent.agent.adapter,
            "list_members",
            return_value=(sample, {"http": "mock"}),
        ) as mock_list:
            r = operator_agent.handle(self.db, "포인트 2000 이상 회원 보여줘")
        self.assertTrue(r["ok"])
        call_filters = mock_list.call_args.args[0] if mock_list.call_args.args else {}
        self.assertEqual((call_filters or {}).get("min_point"), 2000)
        self.assertIn("name", r.get("columns") or [])
        self.assertEqual(
            r.get("columns"),
            ["id", "name", "email", "grade", "point"],
        )

    def test_domain_filter_column_whitelists(self):
        from app.adapter import members, orders, inquiries, products

        self.assertEqual(
            members.normalize_filters({"q": "홍", "min_price": 1000, "visible": 1}),
            {"q": "홍"},
        )
        self.assertEqual(
            members.normalize_filters({"grade": "vip", "min_point": 2000}),
            {"grade": "VIP", "min_point": 2000},
        )
        self.assertEqual(
            orders.normalize_filters({"status": "배송중", "stock_lt": 5, "q": ""}),
            {"status": "shipped"},
        )
        self.assertEqual(
            orders.normalize_filters({"min_total": 50000, "status": "paid"}),
            {"status": "paid", "min_total": 50000},
        )
        self.assertEqual(
            inquiries.normalize_filters({"status": "대기", "name_like": "x"}),
            {"status": "open"},
        )
        self.assertEqual(
            inquiries.normalize_filters({"status": "답변완료", "q": "정도윤"}),
            {"status": "answered", "q": "정도윤"},
        )
        self.assertIn("visible", products.normalize_columns(["id", "name", "visible"]))
        self.assertEqual(members.normalize_columns(["email", "hack"]), ["email"])
        self.assertEqual(orders.normalize_columns(["status", "total"]), ["status", "total"])

    def test_list_orders_domain_read(self):
        sample = [
            {
                "id": "o1",
                "status": "paid",
                "customer_ref": "김민준",
                "total": 1000,
                "tracking_no": "KR1",
                "ordered_at": "2026-01-01",
                "product_name": "윙스팬",
            },
        ]
        with self._offline(), patch.object(
            operator_agent.agent.adapter, "list_orders", return_value=(sample, {"http": "mock"})
        ):
            r = operator_agent.handle(self.db, "주문 현황 보여줘")
        self.assertTrue(r["ok"])
        self.assertEqual(r["intent"], "list_orders")
        self.assertEqual(r.get("domain"), "order")
        self.assertEqual(len(r.get("rows") or []), 1)
        self.assertEqual(
            r.get("columns"),
            ["id", "customer_ref", "status", "total", "tracking_no", "ordered_at", "product_name"],
        )

    def test_list_orders_status_and_customer_filters(self):
        sample = [
            {
                "id": "o1",
                "status": "shipped",
                "customer_ref": "문채원",
                "total": 90000,
                "tracking_no": "KR200014",
                "ordered_at": "2026-12-18",
                "product_name": "캐스캐디아",
            },
        ]
        with self._offline(), patch.object(
            operator_agent.agent.adapter,
            "list_orders",
            return_value=(sample, {"http": "mock"}),
        ) as mock_list:
            r = operator_agent.handle(self.db, "문채원의 배송중 주문 보여줘")
        self.assertTrue(r["ok"])
        self.assertEqual(r["intent"], "list_orders")
        call_filters = mock_list.call_args.args[0] if mock_list.call_args.args else {}
        self.assertEqual((call_filters or {}).get("status"), "shipped")
        self.assertEqual((call_filters or {}).get("q"), "문채원")

    def test_list_inquiries_domain_read(self):
        sample = [
            {
                "id": "i1",
                "status": "open",
                "customer_ref": "정도윤",
                "title": "신작 입고",
                "body": "다음 달 신작 일정 알려주세요.",
                "answer": None,
                "created_at": "2026-01-01",
            },
        ]
        with self._offline(), patch.object(
            operator_agent.agent.adapter, "list_inquiries", return_value=(sample, {"http": "mock"})
        ):
            r = operator_agent.handle(self.db, "문의 목록 보여줘")
        self.assertTrue(r["ok"])
        self.assertEqual(r["intent"], "list_inquiries")
        self.assertEqual(r.get("domain"), "inquiry")
        self.assertEqual(len(r.get("rows") or []), 1)
        self.assertNotIn("i1", r.get("message") or "")
        self.assertEqual(
            r.get("columns"),
            ["id", "customer_ref", "title", "status", "body", "answer", "created_at"],
        )

    def test_list_inquiries_status_and_customer_filters(self):
        sample = [
            {
                "id": "i1",
                "status": "open",
                "customer_ref": "정도윤",
                "title": "신작 입고",
                "body": "일정요",
                "answer": None,
                "created_at": "2026-01-01",
            },
        ]
        with self._offline(), patch.object(
            operator_agent.agent.adapter,
            "list_inquiries",
            return_value=(sample, {"http": "mock"}),
        ) as mock_list:
            r = operator_agent.handle(self.db, "정도윤의 대기 문의 보여줘")
        self.assertTrue(r["ok"])
        self.assertEqual(r["intent"], "list_inquiries")
        call_filters = mock_list.call_args.args[0] if mock_list.call_args.args else {}
        self.assertEqual((call_filters or {}).get("status"), "open")
        self.assertEqual((call_filters or {}).get("q"), "정도윤")
        self.assertEqual((call_filters or {}).get("has_answer"), False)

    def test_inquiry_open_answered_uses_answer_field(self):
        from app.adapter import inquiries

        open_row = {"status": "open", "answer": None}
        weird = {"status": "open", "answer": "이미 답함"}
        answered = {"status": "answered", "answer": "안내드렸습니다"}
        empty_answered = {"status": "answered", "answer": ""}
        self.assertTrue(inquiries.is_open(open_row))
        self.assertFalse(inquiries.is_answered(open_row))
        self.assertTrue(inquiries.is_answered(weird))
        self.assertTrue(inquiries.is_answered(answered))
        self.assertFalse(inquiries.is_open(empty_answered))  # status=answered 우선
        self.assertTrue(inquiries.is_answered(empty_answered))

    def test_answer_inquiry_opens_draft_with_resolved_id(self):
        """고객명+답글 본문 → inquiry_id 해석 후 답글 초안 카드."""
        open_row = {
            "id": "inq-open-1",
            "status": "open",
            "customer_ref": "정도윤",
            "title": "신작 입고",
            "body": "일정요",
            "answer": None,
            "created_at": "2026-01-01",
        }
        with self._offline(), patch.object(
            operator_agent.agent.adapter,
            "list_inquiries",
            return_value=([open_row], {"http": "mock"}),
        ):
            r = operator_agent.handle(
                self.db,
                "정도윤 문의에 내일 입고 예정입니다 라고 답변해줘",
            )
        self.assertEqual(r["intent"], "answer_inquiry")
        self.assertEqual(r["mode"], "ask")
        self.assertTrue(r.get("draft"))
        self.assertEqual(r["draft"]["intent"], "answer_inquiry")
        self.assertEqual(r["draft"]["slots"].get("inquiry_id"), "inq-open-1")
        self.assertEqual(r["draft"]["slots"].get("answer"), "내일 입고 예정입니다")
        inq = r["draft"].get("inquiry") or {}
        self.assertEqual(inq.get("title"), "신작 입고")
        self.assertEqual(inq.get("customer_ref"), "정도윤")
        self.assertNotIn("inq-open-1", r.get("message") or "")
        self.assertNotIn("문의 ID", r.get("message") or "")

    def test_inquiry_board_after_answer_draft_lists_without_id(self):
        """답글 초안이 열려 있어도 게시판 조회는 목록으로 답하고 ID를 말하지 않는다."""
        open_row = {
            "id": "4a43c2da-board",
            "status": "open",
            "customer_ref": "정도윤",
            "title": "신작 입고",
            "body": "일정요",
            "answer": None,
            "created_at": "2026-01-01",
        }
        with self._offline(), patch.object(
            operator_agent.agent.adapter,
            "list_inquiries",
            return_value=([open_row], {"http": "mock"}),
        ):
            r1 = operator_agent.handle(
                self.db,
                "정도윤 문의에 내일 입고 예정입니다 라고 답변해줘",
            )
            self.assertEqual(r1["mode"], "ask")
            r2 = operator_agent.handle(
                self.db,
                "문의 게시판 보여줘",
                pending=r1["pending"],
            )
        self.assertEqual(r2["mode"], "read")
        self.assertEqual(r2["intent"], "list_inquiries")
        self.assertNotIn("4a43c2da", r2.get("message") or "")
        self.assertNotIn("초안", r2.get("message") or "")

    def test_answer_inquiry_diff_is_not_product_warning(self):
        """문의 답글 승인 카드에 상품 미발견 경고가 뜨지 않는다."""
        open_row = {
            "id": "inq-open-1",
            "status": "open",
            "customer_ref": "정도윤",
            "title": "신작 입고",
            "body": "일정요",
            "answer": None,
            "created_at": "2026-01-01",
        }
        with self._offline(), patch.object(
            operator_agent.agent.adapter,
            "list_inquiries",
            return_value=([open_row], {"http": "mock"}),
        ), patch.object(
            operator_agent.agent.adapter,
            "get_inquiry",
            return_value=(open_row, {"http": "mock"}),
        ):
            r = operator_agent.handle(
                self.db,
                "정도윤 문의에 내일 입고 예정입니다 라고 답변해줘",
            )
            if r["mode"] == "ask" and r.get("draft"):
                r = operator_agent.create_write_plan(
                    self.db,
                    "answer_inquiry",
                    {
                        "inquiry_id": "inq-open-1",
                        "answer": "내일 입고 예정입니다",
                    },
                )
        self.assertEqual(r["mode"], "write")
        self.assertEqual(r["intent"], "answer_inquiry")
        diff = r.get("diff") or {}
        self.assertFalse(diff.get("warning"))
        labels = [c.get("label") for c in (diff.get("changes") or [])]
        fields = [c.get("field") for c in (diff.get("changes") or [])]
        self.assertIn("답글", labels)
        self.assertNotIn("문의", labels)  # ID는 변경 항목이 아님 (헤더에만)
        self.assertNotIn("inquiry_id", fields)
        self.assertNotIn("상품", (diff.get("warning") or ""))
        ans = next(c for c in (diff.get("changes") or []) if c.get("field") == "answer")
        self.assertTrue(ans.get("before") in (None, ""))  # 빈 현재 → UI는 내용만
        self.assertEqual(ans.get("after"), "내일 입고 예정입니다")

    def test_list_inquiries_needs_reply_no_q_or_answer_slot(self):
        """'답변이 필요한 문의 글이 있어?' → open/has_answer만, inquiry_q·answer 없음."""
        sample = [
            {
                "id": "i1",
                "status": "open",
                "customer_ref": "정도윤",
                "title": "신작",
                "body": "일정요",
                "answer": None,
                "created_at": "2026-01-01",
            },
        ]
        with self._offline(), patch.object(
            operator_agent.agent.adapter,
            "list_inquiries",
            return_value=(sample, {"http": "mock"}),
        ) as mock_list:
            r = operator_agent.handle(self.db, "답변이 필요한 문의 글이 있어?")
        self.assertTrue(r["ok"])
        self.assertEqual(r["intent"], "list_inquiries")
        call_filters = mock_list.call_args.args[0] if mock_list.call_args.args else {}
        self.assertEqual((call_filters or {}).get("status"), "open")
        self.assertEqual((call_filters or {}).get("has_answer"), False)
        self.assertFalse((call_filters or {}).get("q"))
        self.assertNotIn("글이", r.get("message", ""))
        # 쓰기 answer 슬롯이 조회에 안 섞였는지
        self.assertFalse(any("answer 슬롯" in str(x) for x in (r.get("think") or [])))
        slots_line = next((x for x in (r.get("think") or []) if "슬롯" in str(x) and "도메인 조회" in str(x)), "")
        self.assertNotIn("inquiry_q=", slots_line)
        self.assertNotIn("answer=", slots_line.replace("has_answer=", ""))

    def test_list_inquiries_needs_reply_uses_default_columns(self):
        """'답변이 필요한 문의 보여줘' → answer만 고르지 않고 기본 컬럼."""
        sample = [
            {
                "id": "i1",
                "status": "open",
                "customer_ref": "정도윤",
                "title": "신작",
                "body": "일정요",
                "answer": None,
                "created_at": "2026-01-01",
            },
        ]
        with self._offline(), patch.object(
            operator_agent.agent.adapter,
            "list_inquiries",
            return_value=(sample, {"http": "mock"}),
        ) as mock_list:
            r = operator_agent.handle(self.db, "답변이 필요한 문의 보여줘")
        self.assertTrue(r["ok"])
        self.assertEqual(r["intent"], "list_inquiries")
        cols = list(mock_list.call_args.args[1]) if len(mock_list.call_args.args) > 1 else []
        # '답변'이 컬럼 힌트로 잡히면 id,answer만 나옴 — 기본 select여야 함
        self.assertIn("title", cols)
        self.assertIn("customer_ref", cols)
        self.assertIn("status", cols)
        self.assertNotEqual(cols, ["id", "answer"])
        self.assertNotIn("answer", cols)  # open·답글없음이면 답글 컬럼 제외
        self.assertIn("title", r.get("columns") or [])
        self.assertNotIn("answer", r.get("columns") or [])

    def test_inventory_is_read_branch(self):
        with self._offline():
            r = operator_agent.handle(self.db, "재고 현황 보여줘")
        self.assertTrue(r["ok"])
        self.assertEqual(r["mode"], "read")
        self.assertEqual(r["intent"], "inventory")
        self.assertIn("low_stock", r)

    def test_register_without_slots_asks(self):
        with self._offline():
            r = operator_agent.handle(self.db, "새로운 상품을 등록할거야")
        self.assertFalse(r["ok"])
        self.assertEqual(r["mode"], "ask")
        self.assertEqual(r["intent"], "register_product")
        self.assertIn("상품명", r["message"])
        self.assertTrue(r.get("pending"))

    def test_register_name_only_asks_price_stock(self):
        with self._offline():
            r = operator_agent.handle(self.db, "상품을 추가하자 이름은 카르카손이야")
        self.assertFalse(r["ok"])
        self.assertEqual(r["mode"], "ask")
        self.assertEqual(r["intent"], "register_product")
        self.assertEqual(r["args"]["name"], "카르카손")
        self.assertIn("price", r["missing_slots"])
        self.assertIn("stock", r["missing_slots"])
        self.assertIn("가격", r["message"])
        self.assertIn("재고", r["message"])

    def test_register_pending_fills_price_then_stock(self):
        with self._offline():
            r1 = operator_agent.handle(self.db, "상품을 추가하자 이름은 카르카손이야")
            self.assertEqual(r1["mode"], "ask")
            self.assertTrue(r1.get("draft"))
            self.assertTrue(r1["pending"].get("draft"))
            r2 = operator_agent.handle(
                self.db, "가격은 42000원이야", pending=r1["pending"]
            )
            self.assertEqual(r2["mode"], "ask")
            self.assertEqual(r2["intent"], "register_product")
            self.assertEqual(r2["args"]["name"], "카르카손")
            self.assertEqual(r2["args"]["price"], 42000)
            self.assertEqual(r2["missing_slots"], ["stock"])
            self.assertIn("재고", r2["message"])
            self.assertIn("오른쪽 카드", r2["message"])
            self.assertEqual(r2["draft"]["slots"].get("price"), 42000)
            r3 = operator_agent.handle(
                self.db, "재고 8개", pending=r2["pending"]
            )
            # Draft session stays on ask — plan comes from structured submit
            self.assertEqual(r3["mode"], "ask")
            self.assertEqual(r3["draft"]["slots"].get("stock"), 8)
            r4 = operator_agent.create_write_plan(
                self.db,
                "register_product",
                {"name": "카르카손", "price": 42000, "stock": 8, "category": "가족"},
            )
        self.assertTrue(r4["ok"])
        self.assertEqual(r4["mode"], "write")
        self.assertEqual(r4["args"]["name"], "카르카손")
        self.assertEqual(r4["args"]["stock"], 8)

    def test_register_with_slots_is_write(self):
        with self._offline():
            r = operator_agent.handle(self.db, "윙스팬 55000원 재고 10개로 등록해줘")
        self.assertTrue(r["ok"])
        self.assertEqual(r["mode"], "write")
        self.assertEqual(r["intent"], "register_product")
        self.assertTrue(r.get("plan_id"))
        self.assertEqual(r["args"]["name"], "윙스팬")
        self.assertEqual(r["args"]["price"], 55000)
        self.assertEqual(r["args"]["stock"], 10)
        self.assertIn("승인", r["message"])

    def test_adjust_stock_natural_delta(self):
        with self._offline():
            r = operator_agent.handle(self.db, "캐스캐디아 재고 5개 더 넣어줘")
        self.assertTrue(r["ok"])
        self.assertEqual(r["mode"], "write")
        self.assertEqual(r["intent"], "adjust_stock")
        self.assertEqual(r["args"]["name"], "캐스캐디아")
        self.assertEqual(r["args"]["delta"], 5)
        self.assertIn("diff", r)
        stock_change = next(c for c in r["diff"]["changes"] if c["field"] == "stock")
        self.assertEqual(stock_change["after"], stock_change["before"] + 5)

    def test_adjust_stock_neullida(self):
        with self._offline():
            r = operator_agent.handle(self.db, "아크 노바 재고를 2개 늘려줘")
        self.assertTrue(r["ok"])
        self.assertEqual(r["mode"], "write")
        self.assertEqual(r["intent"], "adjust_stock")
        self.assertEqual(r["args"]["name"], "아크 노바")
        self.assertEqual(r["args"]["delta"], 2)

    def test_update_price_name_clean(self):
        with self._offline():
            r = operator_agent.handle(self.db, "아크 노바 가격 79000원으로")
        self.assertTrue(r["ok"])
        self.assertEqual(r["mode"], "write")
        self.assertEqual(r["intent"], "update_product")
        self.assertEqual(r["args"]["name"], "아크 노바")
        self.assertEqual(r["args"]["price"], 79000)

    def test_update_unknown_product_suggests_similar(self):
        with self._offline():
            r = operator_agent.handle(
                self.db, "글룸헤이브의 가격을 52000원으로 변경할래"
            )
        self.assertEqual(r["mode"], "ask")
        self.assertFalse(r.get("ok"))
        self.assertIsNone(r.get("plan_id"))
        self.assertIn("찾지 못", r["message"])
        self.assertIn("글룸헤이븐", r.get("candidates") or [])
        self.assertTrue(r.get("pending", {}).get("suggest", {}).get("candidates"))
        self.assertNotEqual(r["trace"]["branch"], "agent-write")

    def test_suggest_confirm_opens_draft_then_plan(self):
        with self._offline():
            r1 = operator_agent.handle(
                self.db, "글룸헤이브의 가격을 52000원으로 변경할래"
            )
            self.assertEqual(r1["mode"], "ask")
            r2 = operator_agent.handle(
                self.db, "맞아", pending=r1["pending"]
            )
            self.assertEqual(r2["mode"], "ask")
            self.assertTrue(r2.get("draft"))
            self.assertEqual(r2["args"]["name"], "글룸헤이븐")
            self.assertEqual(r2["args"]["price"], 52000)
            r3 = operator_agent.create_write_plan(
                self.db,
                "update_product",
                {"name": "글룸헤이븐", "product_name": "글룸헤이븐", "price": 52000},
            )
        self.assertTrue(r3["ok"])
        self.assertEqual(r3["mode"], "write")
        self.assertTrue(r3.get("plan_id"))

    def test_suggest_pick_by_name_opens_draft(self):
        with self._offline():
            r1 = operator_agent.handle(
                self.db, "글룸헤이브의 가격을 52000원으로 변경할래"
            )
            r2 = operator_agent.handle(
                self.db, "글룸헤이븐", pending=r1["pending"]
            )
        self.assertEqual(r2["mode"], "ask")
        self.assertEqual(r2["args"]["name"], "글룸헤이븐")
        self.assertTrue(r2.get("draft"))

    def test_unknown_name_no_weak_candidates(self):
        with self._offline():
            r = operator_agent.handle(
                self.db, "ㅋㅋㅋㅋ존재하지않는상품XYZ의 가격을 1000원으로 변경할래"
            )
        self.assertEqual(r["mode"], "ask")
        self.assertIsNone(r.get("plan_id"))
        self.assertEqual(r.get("candidates") or [], [])

    def test_update_price_does_not_rename(self):
        with self._offline():
            r = operator_agent.handle(self.db, "글룸헤이븐의 가격을 20000원으로 변경할래")
        self.assertTrue(r["ok"])
        self.assertEqual(r["mode"], "write")
        self.assertEqual(r["intent"], "update_product")
        self.assertEqual(r["args"]["product_name"], "글룸헤이븐")
        self.assertEqual(r["args"]["name"], "글룸헤이븐")
        self.assertEqual(r["args"]["price"], 20000)
        fields = [c["field"] for c in r["diff"]["changes"]]
        self.assertIn("price", fields)
        self.assertNotIn("name", fields)

    def test_rename_product(self):
        with self._offline():
            r = operator_agent.handle(self.db, "캐스캐디아 상품의 이름을 캐스캐디아 디럭스로 고쳐줘")
        self.assertTrue(r["ok"])
        self.assertEqual(r["mode"], "write")
        self.assertEqual(r["intent"], "update_product")
        self.assertEqual(r["args"]["product_name"], "캐스캐디아")
        self.assertEqual(r["args"]["name"], "캐스캐디아 디럭스")
        name_change = next(c for c in r["diff"]["changes"] if c["field"] == "name")
        self.assertEqual(name_change["before"], "캐스캐디아")
        self.assertEqual(name_change["after"], "캐스캐디아 디럭스")

    def test_rename_with_josa_phrase(self):
        with self._offline():
            r = operator_agent.handle(self.db, "상품명이 잘못됐어 캐스캐디아를 캐스캐디아 디럭스로 고쳐줘")
        self.assertTrue(r["ok"])
        self.assertEqual(r["mode"], "write")
        self.assertEqual(r["intent"], "update_product")
        self.assertEqual(r["args"]["product_name"], "캐스캐디아")
        self.assertEqual(r["args"]["name"], "캐스캐디아 디럭스")
        self.assertFalse(r["diff"].get("warning"))

    def test_hide_product(self):
        with self._offline():
            r = operator_agent.handle(self.db, "아크 노바 비공개로 해줘")
        self.assertTrue(r["ok"])
        self.assertEqual(r["mode"], "write")
        self.assertEqual(r["intent"], "hide_product")
        self.assertEqual(r["args"]["name"], "아크 노바")

    def test_delete_product(self):
        with self._offline():
            r = operator_agent.handle(self.db, "아크 노바 삭제할래")
        self.assertTrue(r["ok"])
        self.assertEqual(r["mode"], "write")
        self.assertEqual(r["intent"], "delete_product")
        self.assertEqual(r["args"]["name"], "아크 노바")
        self.assertEqual(r["diff"]["action"], "상품 삭제")
        self.assertTrue(r.get("plan_id"))

    def test_delete_typo_suggests_then_confirm(self):
        with self._offline():
            r1 = operator_agent.handle(self.db, "글룸헤이브 삭제해줘")
            self.assertEqual(r1["mode"], "ask")
            self.assertIn("글룸헤이븐", r1.get("candidates") or [])
            r2 = operator_agent.handle(self.db, "맞아", pending=r1["pending"])
            self.assertEqual(r2["mode"], "ask")
            self.assertEqual(r2["intent"], "delete_product")
            self.assertEqual(r2["args"]["name"], "글룸헤이븐")
            self.assertTrue(r2.get("draft"))
            r3 = operator_agent.create_write_plan(
                self.db,
                "delete_product",
                {"name": "글룸헤이븐", "product_name": "글룸헤이븐"},
            )
        self.assertEqual(r3["mode"], "write")
        self.assertEqual(r3["intent"], "delete_product")

    def test_draft_chat_patch_keeps_register_intent(self):
        """Misclassified adjust_stock utterance still patches open register draft."""
        with self._offline():
            r1 = operator_agent.handle(
                self.db, "테스트라는 보드게임을 등록해줘 10000원이야"
            )
            self.assertEqual(r1["mode"], "ask")
            self.assertEqual(r1["intent"], "register_product")
            r2 = operator_agent.handle(
                self.db, "재고는 10개야", pending=r1["pending"]
            )
        self.assertEqual(r2["mode"], "ask")
        self.assertEqual(r2["intent"], "register_product")
        self.assertEqual(r2["draft"]["slots"].get("stock"), 10)
        self.assertEqual(r2["draft"]["slots"].get("price"), 10000)

    def test_check_stock_read(self):
        with self._offline():
            r = operator_agent.handle(self.db, "브라스 재고 있어요?")
        self.assertTrue(r["ok"])
        self.assertEqual(r["mode"], "read")
        self.assertEqual(r["intent"], "check_stock")
        self.assertEqual(r["products"][0]["name"], "브라스: 버밍엄")

    def test_register_alt_word_order(self):
        with self._offline():
            r = operator_agent.handle(self.db, "상품 등록해줘 이름 스플렌더 가격 48000 재고 3")
        self.assertTrue(r["ok"])
        self.assertEqual(r["mode"], "write")
        self.assertEqual(r["intent"], "register_product")
        self.assertEqual(r["args"]["name"], "스플렌더")
        self.assertEqual(r["args"]["price"], 48000)
        self.assertEqual(r["args"]["stock"], 3)

    def test_help_register_method(self):
        with self._offline():
            r = operator_agent.handle(self.db, "상품 등록하는 방법 알려줘")
        self.assertTrue(r["ok"])
        self.assertEqual(r["mode"], "help")
        self.assertEqual(r["intent"], "help")
        self.assertEqual(r["topic"], "register_product")
        self.assertIsNone(r.get("plan_id"))
        self.assertNotIn("지금 등록할까요", r["message"])
        self.assertEqual(r["trace"]["branch"], "agent-help")

    def test_help_what_info_needed_for_add(self):
        with self._offline():
            r = operator_agent.handle(
                self.db, "새로운 게임 상품을 추가하려고 하는데, 어떤 정보가 필요하지?"
            )
        self.assertEqual(r["mode"], "help")
        self.assertEqual(r["topic"], "register_product")
        self.assertIn("필수", r["message"])
        self.assertIn("가격", r["message"])
        self.assertNotRegex(r["message"], r"명시되어 있지 않|안내할 수 없")

    def test_help_refusal_falls_back_to_playbook(self):
        with self._offline():
            with patch.object(
                operator_agent.agent,
                "chat_text",
                return_value="제공된 플레이북에는 구체적인 정보 목록이나 절차가 명시되어 있지 않습니다.",
            ):
                r = operator_agent.handle(
                    self.db, "새로운 게임 상품을 추가하려고 하는데, 어떤 정보가 필요하지?"
                )
        self.assertEqual(r["mode"], "help")
        self.assertEqual(r["topic"], "register_product")
        self.assertIn("상품명", r["message"])
        self.assertIn("재고", r["message"])
        self.assertNotIn("명시되어 있지 않습니다", r["message"])

    def test_help_capabilities(self):
        with self._offline():
            r = operator_agent.handle(self.db, "뭐 할 수 있어?")
        self.assertEqual(r["mode"], "help")
        self.assertEqual(r["topic"], "capabilities")

    def test_help_shop_admin(self):
        with self._offline():
            r = operator_agent.handle(self.db, "어드민에서 재고 어떻게 바꿔?")
        self.assertEqual(r["mode"], "help")
        self.assertIn(r["topic"], ("shop_admin", "adjust_stock"))

    def test_help_mixed_sentence_is_help_only(self):
        with self._offline():
            r = operator_agent.handle(
                self.db, "상품 등록 방법 알려주고 윙스팬도 등록해줘"
            )
        self.assertEqual(r["mode"], "help")
        self.assertIsNone(r.get("plan_id"))

    def test_help_keeps_pending(self):
        with self._offline():
            r1 = operator_agent.handle(self.db, "상품을 추가하자 이름은 카르카손이야")
            self.assertEqual(r1["mode"], "ask")
            r2 = operator_agent.handle(
                self.db, "가격은 어떻게 넣어요?", pending=r1["pending"]
            )
        self.assertEqual(r2["mode"], "help")
        self.assertEqual(r2.get("pending"), r1["pending"])

    def test_history_resolves_pronoun_for_stock(self):
        """With history naming 윙스팬, follow-up uses that name (fake LLM + slots)."""
        with self._offline():
            history = [
                {"role": "user", "content": "윙스팬 상품 있어?"},
                {"role": "assistant", "content": "윙스팬 재고를 확인했습니다."},
            ]
            # Force act check_stock via rule path on explicit text; history for context
            r = operator_agent.handle(
                self.db, "그거 재고 알려줘", history=history
            )
        # May be check_stock or list; should not be help
        self.assertNotEqual(r["mode"], "help")

    def test_stream_help_tokens(self):
        with self._offline():
            events = list(
                operator_agent.stream_events(self.db, "상품 수정하는 방법")
            )
        kinds = [e["event"] for e in events]
        self.assertEqual(kinds[0], "meta")
        self.assertIn("token", kinds)
        self.assertEqual(kinds[-1], "done")
        self.assertEqual(events[-1]["result"]["mode"], "help")
        joined = "".join(e["text"] for e in events if e["event"] == "token")
        self.assertEqual(joined, events[-1]["result"]["message"])

if __name__ == "__main__":
    unittest.main()
