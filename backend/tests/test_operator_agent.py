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
            columns = "id,name,price,stock,category"
            if stock_lt or ("재고" in req and "상품명" in req and "만" in req):
                columns = "id,name,stock"
            elif "이름만" in req and "재고" not in req:
                columns = "id,name"
            filters = {}
            if name_eq:
                filters["name_eq"] = name_eq
            if stock_lt:
                filters["stock_lt"] = stock_lt
            if min_price:
                filters["min_price"] = min_price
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
                "sql_preview": sql,
            }

        products = operator_agent._known_products(db)
        text = user
        ruled = operator_agent._rule_intent(text, products)
        slots = operator_agent._rule_slots(text, products)
        if not ruled:
            return None
        max_stock = slots.get("max_stock")
        return {
            "intent": ruled,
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
        }
    return fake


class OperatorAgentTest(unittest.TestCase):
    def setUp(self):
        self.db = DB(); seed(self.db)
        self._llm_patch = patch.object(
            operator_agent, "chat_json", side_effect=_llm_from_rules(self.db)
        )
        self._llm_patch.start()
        self.addCleanup(self._llm_patch.stop)

    def _offline(self):
        """Force local DB path (shop adapter unavailable)."""
        return patch.object(
            operator_agent.adapter, "list_products", side_effect=AdapterError("offline")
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
            r2 = operator_agent.handle(
                self.db, "가격은 42000원이야", pending=r1["pending"]
            )
            self.assertEqual(r2["mode"], "ask")
            self.assertEqual(r2["intent"], "register_product")
            self.assertEqual(r2["args"]["name"], "카르카손")
            self.assertEqual(r2["args"]["price"], 42000)
            self.assertEqual(r2["missing_slots"], ["stock"])
            self.assertIn("재고", r2["message"])
            r3 = operator_agent.handle(
                self.db, "재고 8개", pending=r2["pending"]
            )
        self.assertTrue(r3["ok"])
        self.assertEqual(r3["mode"], "write")
        self.assertEqual(r3["args"]["name"], "카르카손")
        self.assertEqual(r3["args"]["price"], 42000)
        self.assertEqual(r3["args"]["stock"], 8)
        self.assertIsNone(r3.get("pending"))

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

if __name__ == "__main__":
    unittest.main()
