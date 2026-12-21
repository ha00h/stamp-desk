import sys, unittest
sys.path.insert(0, "backend")
from app.db import DB
from app.seed import seed
from app import service

class CoreTest(unittest.TestCase):
    def setUp(self):
        self.db = DB(); seed(self.db)
        self.inquiries = self.db.all("SELECT * FROM inquiry ORDER BY created_at")
    def test_seed(self):
        self.assertEqual(len(self.inquiries), 12)
        self.assertEqual(self.db.one("SELECT COUNT(*) c FROM product")["c"], 5)
    def test_green_auto_executes(self):
        inq = self.inquiries[0]
        doc = self.db.one("SELECT id FROM document LIMIT 1")["id"]
        plan = service.create_plan(self.db, inq["id"], "내일 도착합니다", [{"tool": "lookup_delivery"}], [doc])
        self.assertEqual(plan["risk_level"], "green")
        self.assertEqual(self.db.one("SELECT status FROM inquiry WHERE id=?", (inq["id"],))["status"], "closed")
    def test_yellow_waits_and_idempotent_approve(self):
        inq = self.inquiries[4]
        doc = self.db.one("SELECT id FROM document LIMIT 1")["id"]
        plan = service.create_plan(self.db, inq["id"], "환불해드리겠습니다", [{"tool": "create_refund"}], [doc], amount=45000)
        self.assertEqual(plan["risk_level"], "yellow")
        a1 = service.decide(self.db, plan["id"], "상담원", "approved", "key-1")
        a2 = service.decide(self.db, plan["id"], "상담원", "approved", "key-1")
        self.assertEqual(a1["id"], a2["id"])
        self.assertEqual(self.db.one("SELECT COUNT(*) c FROM execution WHERE plan_id=?", (plan["id"],))["c"], 1)
    def test_red_keyword_escalates(self):
        inq = [i for i in self.inquiries if "신고" in i["body"]][0]
        doc = self.db.one("SELECT id FROM document LIMIT 1")["id"]
        plan = service.create_plan(self.db, inq["id"], "환불", [{"tool": "create_refund"}], [doc])
        self.assertEqual(plan["risk_level"], "red")
        self.assertEqual(self.db.one("SELECT status FROM inquiry WHERE id=?", (inq["id"],))["status"], "escalated")
    def test_no_evidence_blocks(self):
        inq = self.inquiries[7]
        plan = service.create_plan(self.db, inq["id"], "4인입니다", [{"tool": "check_stock"}], [])
        self.assertEqual(plan["risk_level"], "red")

    def test_save_policy_bumps_version_and_guardrail(self):
        before = service.policy(self.db)
        updated = service.save_policy(
            self.db,
            auto_refund_limit=10000,
            exchange_window_days=5,
            coupon_max_amount=5000,
            escalate_keywords=["보상", "신고", "법적", "고소"],
            require_evidence=True,
        )
        self.assertEqual(updated["version"], before["version"] + 1)
        self.assertEqual(updated["auto_refund_limit"], 10000)
        self.assertIn("고소", updated["escalate_keywords"])
        # new keyword must escalate
        iid = self.inquiries[0]["id"]
        self.db.execute(
            "UPDATE inquiry SET body=?, category=?, status=? WHERE id=?",
            ("환불 안 되면 고소할 거예요", "refund", "received", iid),
        )
        doc = self.db.one("SELECT id FROM document LIMIT 1")["id"]
        plan = service.create_plan(
            self.db, iid, "환불", [{"tool": "create_refund"}], [doc], amount=5000
        )
        self.assertEqual(plan["risk_level"], "red")
        # lowered auto refund limit → yellow reason mentions 10000
        iid2 = self.inquiries[1]["id"]
        self.db.execute(
            "UPDATE inquiry SET body=?, category=?, status=? WHERE id=?",
            ("단순 변심 환불요", "refund", "received", iid2),
        )
        plan2 = service.create_plan(
            self.db, iid2, "환불", [{"tool": "create_refund"}], [doc], amount=15000
        )
        self.assertEqual(plan2["risk_level"], "yellow")
        reasons = plan2["risk_reasons"]
        if isinstance(reasons, str):
            import json
            reasons = json.loads(reasons)
        self.assertTrue(any("10,000" in r or "10000" in r for r in reasons))

if __name__ == "__main__":
    unittest.main()

class SimulatorTest(unittest.TestCase):
    def setUp(self):
        self.db = DB(); seed(self.db)
    def test_burst_12_and_100(self):
        from app import simulator
        created = simulator.burst(self.db, 12, seed_value=1)
        self.assertEqual(len(created), 12)
        created = simulator.burst(self.db, 100, seed_value=2)
        self.assertEqual(len(created), 100)
        channels = {c["channel"] for c in created}
        self.assertTrue(channels <= {"talktalk", "kakao", "coupang"})
    def test_channel_adapters(self):
        from app import simulator
        a = simulator.receive(self.db, "kakao", {"sender": "k1", "text": "배송 언제 와요?"})
        self.assertEqual(a["body"], "배송 언제 와요?")
        b = simulator.receive(self.db, "coupang", {"buyer_id": "c1", "inquiry_content": "환불요"})
        self.assertEqual(b["channel"], "coupang")

class PipelineTest(unittest.TestCase):
    def setUp(self):
        self.db = DB(); seed(self.db)
    def test_pipeline_all_seed_inquiries(self):
        from app import pipeline
        plans = pipeline.process_pending(self.db)
        self.assertEqual(len(plans), 12)
        risks = [p["risk_level"] for p in plans]
        self.assertIn("green", risks); self.assertIn("yellow", risks); self.assertIn("red", risks)
    def test_burst_then_pipeline(self):
        from app import simulator, pipeline
        simulator.burst(self.db, 100, seed_value=3)
        plans = pipeline.process_pending(self.db, limit=200)
        self.assertEqual(len(plans), 112)
