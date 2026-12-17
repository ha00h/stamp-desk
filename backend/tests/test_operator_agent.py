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

if __name__ == "__main__":
    unittest.main()
