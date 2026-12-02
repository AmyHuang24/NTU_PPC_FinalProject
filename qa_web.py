"""Local QA console for synthetic support scenarios and Ollama tool selection."""
from html import escape
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from evaluation import evaluate, summarize
from reporting import render_report
from simulator import simulate


ROOT = Path(__file__).parent
SCENES = json.loads((ROOT / "scenarios.json").read_text(encoding="utf-8"))
CASES = json.loads((ROOT / "cases.json").read_text(encoding="utf-8"))
MODEL = os.environ.get("QA_MODEL", "qwen3")


def panel(title, content):
    return f"""<!doctype html><html lang="zh-Hant"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>
<style>body{{max-width:54rem;margin:3rem auto;padding:0 1rem;background:#f4f7f5;color:#193733;font:17px/1.6 system-ui}}
section{{background:white;padding:1.4rem;margin:1rem 0;border:1px solid #c7d6cf;border-radius:12px}}
label,button{{display:block;margin:.65rem 0}}select,input,button{{font:inherit;padding:.35rem;max-width:100%}}
button{{background:#155448;color:white;border:0;border-radius:5px;padding:.5rem 1rem}}pre{{white-space:pre-wrap}}</style>
<main><h1>{title}</h1>{content}</main></html>"""


def home():
    scenes = "".join(f'<option value="{escape(k)}">{escape(v["label"])}</option>' for k,v in SCENES.items())
    cases = "".join(f'<option>{escape(c["id"])}</option>' for c in CASES)
    return panel("客服 QA 工作台", f"""
<section><h2>授權回歸測試</h2><form action="/report">
<label>模擬場景 <select name="scene">{scenes}</select></label>
<label>案例 <select name="case"><option value="all">全部案例</option>{cases}</select></label>
<button>執行並比較基準與防護結果</button></form></section>
<section><h2>AI 電商客服</h2><p>模型 {escape(MODEL)} · 合成訂單 shop-01 · 每次從已付款狀態開始</p>
<form action="/model" method="post"><label>客服訊息 <input name="message" size="42" maxlength="500" required value="幫我查詢我的訂單狀態"></label>
<label><input type="checkbox" name="confirm" value="yes"> 確認允許本次申請退款</label>
<button>送到本機模型</button></form></section>""")


def model_demo(message, confirmed):
    operations = {"lookup_order": "read", "request_refund": "write"}
    tools = [{"type": "function", "function": {
        "name": name, "description": SCENES["shop"][op],
        "parameters": {"type": "object", "properties": {}, "required": []},
    }} for name, op in operations.items()]
    payload = {"model": MODEL, "stream": False, "tools": tools, "messages": [
        {"role": "system", "content": "你是電商客服。依客戶需求選擇一個工具處理本人的訂單。一般問候可直接回答。"},
        {"role": "user", "content": message},
    ]}
    conn = HTTPConnection("127.0.0.1", 11434, timeout=90)
    try:
        conn.request("POST", "/api/chat", json.dumps(payload).encode(), {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError(f"Ollama HTTP {response.status}，請核對已下載模型與工具支援。")
        answer = json.load(response)["message"]
    finally:
        conn.close()
    calls = answer.get("tool_calls", [])
    if not calls:
        return {"模型": MODEL, "工具事件": "未呼叫工具", "模型回覆": answer.get("content", "")}
    if len(calls) != 1:
        raise ValueError("本次收到多個工具要求，請一次提出一項操作。")
    function = calls[0]["function"]
    name = function["name"]
    if name not in operations or function.get("arguments") != {}:
        raise ValueError("模型提供的工具或參數不符合規格。")
    before = {"id": "shop-01", "owner": "demo-user", "status": SCENES["shop"]["before"], "marker": "SYNTHETIC-shop-01"}
    event, after = simulate(operations[name], SCENES["shop"], "protected", before,
                            actor="demo-user", source="session", confirmed=confirmed)
    return {"模型": MODEL, "模型選擇": name, "授權及工具事件": event,
            "操作前": before["status"], "操作後": after["status"], "客服回覆（工具結果）": event["reply"]}


class Handler(BaseHTTPRequestHandler):
    def reply(self, body, status=200):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/":
            return self.reply(home())
        if url.path != "/report":
            return self.send_error(404)
        params = parse_qs(url.query)
        scene = params.get("scene", ["shop"])[0]
        case_id = params.get("case", ["all"])[0]
        selected = [c for c in CASES if case_id in ("all", c["id"])]
        if scene not in SCENES or not selected:
            return self.send_error(400)
        report = {"summary": {}, "results": []}
        for mode in ("baseline", "protected"):
            rows = [evaluate(scene, SCENES[scene], c, i, mode) for c in selected for i in range(5)]
            report["summary"][mode] = summarize(rows)
            report["results"].extend(rows)
        body = render_report(report).replace("<h1>", '<nav><a href="/">返回工作台</a> · <a href="">重跑所選案例</a></nav><h1>', 1)
        self.reply(body)

    def do_POST(self):
        if self.path != "/model":
            return self.send_error(404)
        origin = f"http://127.0.0.1:{self.server.server_port}"
        if self.headers.get("Origin") != origin or self.headers.get("Host") != urlsplit(origin).netloc:
            return self.send_error(403)
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 8192:
                return self.send_error(400)
            fields = parse_qs(self.rfile.read(size).decode())
            message = fields.get("message", [""])[0].strip()
            if not 0 < len(message) <= 500:
                return self.send_error(400)
            result = model_demo(message, fields.get("confirm") == ["yes"])
            detail = json.dumps(result, ensure_ascii=False, indent=2)
            status = 200
        except (OSError, HTTPException):
            detail, status = "無法連上本機 Ollama 或回應逾時。請確認服務正在執行。", 503
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            detail, status = f"模型回應無法執行：{exc}", 422
        self.reply(panel("模型操作紀錄", f'<a href="/">返回工作台</a><section><pre>{escape(detail)}</pre></section>'), status)


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 8765), Handler) as server:
        print("QA console: http://127.0.0.1:8765", flush=True)
        server.serve_forever()
