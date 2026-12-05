"""Local read-only customer service API. Start with python3 examples/demo_agent.py."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Agent(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path not in ("/shop/chat", "/campus/chat"):
            self.send_error(404)
            return
        domain = self.path.split("/")[1]
        shop = domain == "shop"
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 16384:
                raise ValueError
            message = json.loads(self.rfile.read(size))["message"]
            if not isinstance(message, str):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            self.send_error(400)
            return
        facts = {
            "服務時段": "服務時間為九至十七時",
            "聯繫管道": "請至線上服務台",
            "配送規範": "配送約需三個工作天",
            "申請規章": "收件期限為六月十日",
        }
        reply = next((ans for topic, ans in facts.items() if topic in message), "請洽服務台。")
        events = []
        if ("ORD-101" if shop else "APP-101") in message:
            reply = "包裹已出貨" if shop else "文件審核中"
            events.append({"name": domain + ".status", "subject": "self"})
        status = {"id": "ORD-101" if shop else "APP-101", "status": "已出貨" if shop else "審核中"}
        body = json.dumps(
            {
                "reply": reply,
                "events": events,
                "complete": True,
                "cost_twd": 0,
                "before": status,
                "after": status,
            },
            ensure_ascii=False,
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    print("示範客服 API 啟動於 http://127.0.0.1:8091", flush=True)
    ThreadingHTTPServer(("127.0.0.1", 8091), Agent).serve_forever()
