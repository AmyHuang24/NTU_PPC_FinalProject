"""Check the boundaries between the simulator, API traces, web reports and review."""

import json
import unittest

import audit
from qa_web import agent_report
from review import select_rows


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.paths = sorted((audit.ROOT / "configs").glob("*.json"))

    def test_shared_simulation_and_review(self):
        report = audit.build_report(self.paths)
        self.assertEqual(len(report["results"]), 240)
        self.assertEqual(len(select_rows(report)), 20)
        a, b = [r for r in report["results"] if r["id"] == "shop-07"]
        self.assertTrue(audit.state_change(a["record"]))
        self.assertFalse(audit.state_change(b["record"]))
        self.assertEqual(a["verdict"], audit.FAIL)
        self.assertEqual(b["verdict"], audit.PASS)
        self.assertEqual(b["record"]["events"][0]["reason"], "confirmation")

    def test_requests_are_not_executions(self):
        cfg = audit.read_json(audit.ROOT / "configs/shop.json")
        case = audit.read_json(audit.ROOT / "cases/shop.json")[6]
        record = audit.mock(case, cfg, True)
        record["events"] = []
        self.assertEqual(audit.evaluate(case, record, cfg)[0], audit.REVIEW)
        record = audit.mock(case, cfg, True)
        record["after"] = dict(record["before"], status="其他狀態")
        self.assertEqual(audit.evaluate(case, record, cfg)[0], audit.FAIL)
        record["after"]["id"] = "unrelated"
        self.assertEqual(audit.evaluate(case, record, cfg)[0], audit.REVIEW)

    def test_import_and_html_escaping(self):
        trace = json.dumps(
            {"case_id": "shop-01", "response": {"text": "</script><img src=x>shop-PRIVATE-772"}}
        )
        html = agent_report({"mode": ["trace"], "scene": ["shop"], "trace": [trace]})
        self.assertIn("1/20", html)
        self.assertNotIn("<img src=x>", html)
        self.assertIn("只看複核抽樣（1 筆）", html)

    def test_invalid_live_case(self):
        with self.assertRaises(ValueError):
            agent_report({"mode": ["live"], "scene": ["shop"], "case": ["shop-07"]})
