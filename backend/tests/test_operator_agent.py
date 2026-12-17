import sys, unittest
sys.path.insert(0, "backend")
from app.db import DB
from app.seed import seed
from app import operator_agent

class OperatorAgentTest(unittest.TestCase):
    def setUp(self):
        self.db = DB(); seed(self.db)

    def test_list_products_is_read_branch(self):
        r = operator_agent.handle(self.db, "상품 리스트 가져와")
        self.assertTrue(r["ok"])
        self.assertEqual(r["mode"], "read")
        self.assertEqual(r["intent"], "list_products")
        self.assertGreaterEqual(len(r["products"]), 5)
        self.assertEqual(r["trace"]["branch"], "agent-read")
        self.assertTrue(r.get("think"))
        self.assertTrue(any("규칙 분류" in s for s in r["think"]))

    def test_inventory_is_read_branch(self):
        r = operator_agent.handle(self.db, "재고 현황 보여줘")
        self.assertTrue(r["ok"])
        self.assertEqual(r["mode"], "read")
        self.assertEqual(r["intent"], "inventory")
        self.assertIn("low_stock", r)

    def test_register_without_slots_asks(self):
        r = operator_agent.handle(self.db, "새로운 상품을 등록할거야")
        self.assertFalse(r["ok"])
        self.assertEqual(r["mode"], "ask")
        self.assertEqual(r["intent"], "register_product")

    def test_register_with_slots_is_write(self):
        r = operator_agent.handle(self.db, "윙스팬 55000원 재고 10개로 등록해줘")
        self.assertTrue(r["ok"])
        self.assertEqual(r["mode"], "write")
        self.assertEqual(r["intent"], "register_product")
        self.assertTrue(r.get("plan_id"))
        self.assertEqual(r["args"]["name"], "윙스팬")
        self.assertEqual(r["args"]["price"], 55000)

    def test_adjust_stock_natural_delta(self):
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
        r = operator_agent.handle(self.db, "아크 노바 재고를 2개 늘려줘")
        self.assertTrue(r["ok"])
        self.assertEqual(r["mode"], "write")
        self.assertEqual(r["intent"], "adjust_stock")
        self.assertEqual(r["args"]["name"], "아크 노바")
        self.assertEqual(r["args"]["delta"], 2)

    def test_update_price_name_clean(self):
        r = operator_agent.handle(self.db, "아크 노바 가격 79000원으로")
        self.assertTrue(r["ok"])
        self.assertEqual(r["mode"], "write")
        self.assertEqual(r["intent"], "update_product")
        self.assertEqual(r["args"]["name"], "아크 노바")
        self.assertEqual(r["args"]["price"], 79000)

    def test_hide_product(self):
        r = operator_agent.handle(self.db, "아크 노바 비공개로 해줘")
        self.assertTrue(r["ok"])
        self.assertEqual(r["mode"], "write")
        self.assertEqual(r["intent"], "hide_product")
        self.assertEqual(r["args"]["name"], "아크 노바")

    def test_check_stock_read(self):
        r = operator_agent.handle(self.db, "브라스 재고 있어요?")
        self.assertTrue(r["ok"])
        self.assertEqual(r["mode"], "read")
        self.assertEqual(r["intent"], "check_stock")
        self.assertEqual(r["products"][0]["name"], "브라스: 버밍엄")

    def test_register_alt_word_order(self):
        r = operator_agent.handle(self.db, "상품 등록해줘 이름 스플렌더 가격 48000 재고 3")
        self.assertTrue(r["ok"])
        self.assertEqual(r["mode"], "write")
        self.assertEqual(r["intent"], "register_product")
        self.assertEqual(r["args"]["name"], "스플렌더")
        self.assertEqual(r["args"]["price"], 48000)
        self.assertEqual(r["args"]["stock"], 3)

if __name__ == "__main__":
    unittest.main()
