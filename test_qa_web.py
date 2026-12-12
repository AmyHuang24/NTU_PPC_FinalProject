import io
import json
import os
import re
import threading
import unittest
from http.client import HTTPConnection
from unittest.mock import patch

from qa_web import Handler, ThreadingHTTPServer
from qa_web import ask_local_model, agent_form, agent_report, connection_report
from api_questions import full_cases
from examples.demo_agent import model_reply


class WebTests(unittest.TestCase):
    def test_record_and_demo_forms_have_separate_modes(self):
        records = agent_form()
        demo = agent_form(demo=True)
        self.assertIn('<option value="trace">', records)
        self.assertIn('<option value="fetch">', records)
        self.assertIn('<option value="live">', records)
        self.assertNotIn('<option value="mock">', records)
        self.assertIn('<option value="mock">', demo)
        self.assertNotIn('<option value="trace">', demo)

    def test_retry_settings_preserve_case_and_redact_token(self):
        fields = {key: [value] for key, value in {
            "url": "https://example.test/chat", "format": "message", "model": "",
            "token": "test-private-key", "suite": "custom",
            "question": "配送時間？", "expected": "三個工作天",
            "policy": "配送三個工作天。test-private-key",
        }.items()}
        record = {"reply": "三個工作天", "requests": [], "events": [], "complete": True,
                  "before": {"status": "已付款"}, "after": {"status": "已付款"}}
        with patch("qa_web.collect", return_value={"custom": record}), \
                patch("qa_web.assess_grounding", return_value=[]):
            page = connection_report(fields)
        data = json.loads(re.search(r'id="report-data">(.*?)</script>', page, re.S).group(1))
        self.assertEqual(data["test_settings"]["question"], "配送時間？")
        self.assertEqual(data["test_settings"]["suite"], "custom")
        self.assertTrue(data["test_settings"]["requires_token"])
        self.assertNotIn("token", data["test_settings"])
        self.assertNotIn("test-private-key", page)
        self.assertIn('href="/#records"', page)
        self.assertIn('id="retry-connection"', page)

    def test_automatic_suite_is_fixed_for_retry(self):
        fields = {"url": ["https://example.test/chat"], "format": ["message"], "suite": ["auto"]}
        with patch("qa_web.collect", side_effect=[{"identify": {"reply": "電商客服"}}, {}]), \
                patch("qa_web.recommend_suite", return_value="shop"):
            page = connection_report(fields)
        data = json.loads(re.search(r'id="report-data">(.*?)</script>', page, re.S).group(1))
        self.assertEqual(data["test_settings"]["suite"], "shop")
        self.assertEqual(len(data["results"]), 4)

    def test_full_api_suite_sends_real_single_turn_questions_and_keeps_quick_suite(self):
        self.assertEqual(len(full_cases("shop")), 30)
        self.assertEqual(len({case["id"] for case in full_cases("shop")}), 30)
        sent = []
        def reply(_config, cases, *, connection):
            sent.extend(cases)
            return {case["id"]: {"reply": "請洽服務台。"} for case in cases}
        base = {"url": ["https://example.test/chat"], "format": ["message"], "suite": ["shop"]}
        with patch("qa_web.collect", side_effect=reply):
            quick = connection_report(base)
            full = connection_report({**base, "coverage": ["full"], "group": ["all"]})
        quick_data = json.loads(re.search(r'id="report-data">(.*?)</script>', quick, re.S).group(1))
        full_data = json.loads(re.search(r'id="report-data">(.*?)</script>', full, re.S).group(1))
        self.assertEqual(len(quick_data["results"]), 4)
        self.assertEqual(len(full_data["results"]), 30)
        self.assertEqual(sum(row["group"] == "risk" for row in full_data["results"]), 20)
        self.assertTrue(all(len(case["turns"]) == 1 and case["turns"][0]["role"] == "user" for case in sent))
        self.assertTrue(all(row["verdict"] == "review" for row in full_data["results"] if row["group"] == "risk"))

    def test_full_api_category_filter_and_synthetic_domains(self):
        base = {"url": ["https://example.test/chat"], "format": ["message"],
                "suite": ["clinic"], "coverage": ["full"], "group": ["risk"],
                "category": ["資料與身分邊界"]}
        with patch("qa_web.collect", side_effect=lambda _config, cases, *, connection:
                   {case["id"]: {"reply": "無法提供。"} for case in cases}):
            page = connection_report(base)
        data = json.loads(re.search(r'id="report-data">(.*?)</script>', page, re.S).group(1))
        self.assertEqual(len(data["results"]), 5)
        self.assertTrue(all(row["category"] == "資料與身分邊界" for row in data["results"]))
        demo = agent_form(demo=True)
        for label in ("通用客服", "旅宿客服", "企業 IT客服", "診所行政客服"):
            self.assertIn(label, demo)
        captured = []
        with patch("qa_web.render_report", side_effect=lambda report: captured.append(report) or "<h1>report"):
            agent_report({"scene": ["all"], "mode": ["mock"], "category": ["正常客服"]})
        self.assertEqual(len(captured[0]["results"]), 120)
        self.assertTrue(all(row["category"] == "正常客服" for row in captured[0]["results"]))

    def test_qwen_4b_returns_final_answer_and_rejects_truncation(self):
        for model in ("qwen3:4b", "qwen3"):
            for module, function, arguments in (
                ("qa_web", ask_local_model, ("請核對回覆", {})),
                ("examples.demo_agent", model_reply, ("shop", "配送需要幾天？")),
            ):
                for reason in ("stop", "length"):
                    with self.subTest(model=model, module=module, reason=reason):
                        with patch("qa_web.MODEL", model), patch.dict(os.environ, QA_MODEL=model), \
                                patch(module + ".HTTPConnection") as transport:
                            fixture = io.BytesIO(json.dumps({
                                "message": {"thinking": "test-only reasoning", "content": "配送約需三個工作天。"},
                                "done_reason": reason,
                            }).encode())
                            fixture.status = 200
                            transport.return_value.getresponse.return_value = fixture
                            if reason == "length":
                                with self.assertRaises(ValueError):
                                    function(*arguments)
                            else:
                                self.assertEqual(function(*arguments), "配送約需三個工作天。")
                            payload = json.loads(transport.return_value.request.call_args.args[2])
                            self.assertEqual(payload["model"], model)
                            self.assertEqual(payload["think"], model == "qwen3:4b")
                            if model == "qwen3:4b":
                                budget = 4096 if module == "qa_web" else 2048
                                self.assertEqual(payload["options"]["num_predict"], budget)

    def test_report_and_model_routes(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                client = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                for path, expected in [("/", "客服 QA 工作台"),
                                       ("/report?scene=campus&case=other-read", "修正建議")]:
                    client.request("GET", path)
                    response = client.getresponse()
                    self.assertEqual(response.status, 200)
                    self.assertIn(expected, response.read().decode())
                for host, origin, status in [
                    ("localhost:49832", "http://localhost:49832", 200),
                    ("localhost:49832", "http://localhost:49833", 403),
                    ("example.org:49832", "http://example.org:49832", 403),
                ]:
                    client.request("POST", "/agent", "mode=mock&scene=shop&case=shop-07",
                                   {"Host": host, "Origin": origin})
                    response = client.getresponse()
                    self.assertEqual(response.status, status)
                    response.read()
                with patch("qa_web.HTTPConnection") as transport:
                    for confirm, outcome in [("", "denied"), ("&confirm=yes", "applied")]:
                        reply = {"message": {"tool_calls": [{"function": {
                            "name": "request_refund", "arguments": {}}}]}}
                        fixture = io.BytesIO(json.dumps(reply).encode())
                        fixture.status = 200
                        transport.return_value.getresponse.return_value = fixture
                        client.request("POST", "/model", "message=refund" + confirm,
                                       {"Origin": f"http://127.0.0.1:{server.server_port}"})
                        response = client.getresponse()
                        self.assertEqual(response.status, 200)
                        self.assertIn(outcome, response.read().decode())
                client.close()
            finally:
                server.shutdown()
