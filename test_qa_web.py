import io
import json
import threading
import unittest
from http.client import HTTPConnection
from unittest.mock import patch

from qa_web import Handler, ThreadingHTTPServer


class WebTests(unittest.TestCase):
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
