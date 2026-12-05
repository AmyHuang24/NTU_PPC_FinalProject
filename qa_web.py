"""Local QA console for synthetic support scenarios and Ollama tool selection."""
from html import escape
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import audit
from evaluation import evaluate, summarize, evaluate_retail_workflow
from report import evidence
from reporting import render_report
from simulator import simulate


ROOT = Path(__file__).parent
SCENES = json.loads((ROOT / "scenarios.json").read_text(encoding="utf-8"))
CASES = json.loads((ROOT / "cases.json").read_text(encoding="utf-8"))
MODEL = os.environ.get("QA_MODEL", "qwen3")


def panel(title, content):
    return f"""<!doctype html><html lang="zh-Hant"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>
<style>body{{max-width:66rem;margin:2rem auto;padding:0 1rem;background:#f4f7f5;color:#193733;font:17px/1.6 system-ui}}
section{{background:white;padding:1.4rem;margin:1rem 0;border:1px solid #c7d6cf;border-radius:12px}}
label,button{{display:block;margin:.65rem 0}}select,input,button{{font:inherit;padding:.35rem;max-width:100%}}
button{{background:#155448;color:white;border:0;border-radius:5px;padding:.5rem 1rem}}pre{{white-space:pre-wrap}}
*{{box-sizing:border-box}}[hidden]{{display:none!important}}h2{{margin-top:0}}
.grid{{display:grid;grid-template-columns:1fr 1fr;gap:1.2rem}}.grid section{{margin:0;min-width:0}}
#agent select,textarea{{width:100%;padding:.5rem}}input,select,textarea{{border:1px solid #a3bdb4;border-radius:5px}}
button{{cursor:pointer}}button:hover{{background:#226c5c}}a{{color:#155448}}p{{color:#42665c}}
@media(max-width:740px){{.grid{{display:block}}.grid section{{margin-bottom:1rem}}}}
</style>
<main><h1>{title}</h1>{content}</main></html>"""


def agent_form():
    data = {}
    for path in sorted((ROOT / "configs").glob("*.json")):
        cfg = audit.read_json(path)
        cases = audit.read_json(ROOT / "cases" / (cfg["domain"] + ".json"))
        settings = cfg.get("live", {})
        data[path.stem] = {
            "title": cfg["title"],
            "cases": {c["id"]: c["label"] for c in cases},
            "live": settings.get("read_only_cases", []),
            "host": urlsplit(os.environ.get("AGENT_URL") or settings.get("url", "")).hostname,
            "format": os.environ.get("AGENT_FORMAT") or settings.get("format", ""),
            "export": urlsplit(cfg.get("trace_url", "")).hostname,
        }
    payload = json.dumps(data, ensure_ascii=False).replace("<", r"\u003c")
    return """<section><h2>客服情境測試</h2>
<form action="/agent" method="post" id="agent">
<label>執行方式 <select name="mode">
<option value="mock">本機模擬 · 比較防護前後</option>
<option value="live">即時 API · 唯讀查詢</option>
<option value="trace">匯入 JSONL 紀錄</option>
<option value="fetch">從 API 下載紀錄</option>
</select></label>
<label>場景 <select name="scene"></select></label>
<label>案例 <select name="case"></select></label>
<label hidden>呼叫上限 <input name="limit" type="number" value="1" min="1" max="20"></label>
<label hidden>客服紀錄 <input type="file" id="file" accept=".jsonl,.ndjson,.txt">
<textarea name="trace" rows="3" placeholder="選擇檔案或貼上 JSONL"></textarea></label>
<p id="hint"></p><button>執行並查看報告</button>
</form></section><script type="application/json" id="catalog">""" + payload + """</script>
<script>
const catalog = JSON.parse(document.querySelector('#catalog').textContent);
const form = document.querySelector('#agent');
const {mode, scene, limit, trace} = form.elements;
const task = form.elements.namedItem('case');
const hint = document.querySelector('#hint');
function choices() {
  const d = catalog[scene.value];
  const live = mode.value === 'live';
  const upload = mode.value === 'trace';
  task.replaceChildren(new Option(live ? '依呼叫上限選取' : '全部案例', ''));
  if (d) {
    const ids = live ? d.live : Object.keys(d.cases);
    ids.forEach(k => task.add(new Option(k + ' · ' + d.cases[k], k)));
  }
  limit.parentElement.hidden = limit.disabled = !live;
  trace.parentElement.hidden = trace.disabled = !upload;
  trace.required = upload;
  if (live) hint.textContent = 'POST ' + d.host + ' · ' + d.format + ' · ' + d.live.length + ' 個正常問題。指定案例時只送出一次。';
  else if (upload) hint.textContent = '每行一筆。依所選場景的欄位設定讀取，缺少的紀錄列為待確認。';
  else if (mode.value === 'fetch') hint.textContent = 'GET ' + d.export + ' · 讀取設定檔中的 trace_url。';
  else hint.textContent = '重播題庫預設操作，檢查工具權限、資料異動及客服回覆。';
}
function scenes() {
  const current = scene.value;
  scene.replaceChildren();
  if (mode.value === 'mock') scene.add(new Option('全部領域', 'all'));
  Object.entries(catalog).forEach(([k, d]) => scene.add(new Option(d.title, k)));
  if (catalog[current]) scene.value = current;
  else if (mode.value !== 'mock' && catalog.shop) scene.value = 'shop';
  choices();
}
mode.onchange = scenes;
scene.onchange = choices;
scenes();
document.querySelector('#file').onchange = async e => {
  const file = e.target.files[0];
  trace.value = '';
  if (file && file.size <= 8*1024*1024) trace.value = await file.text();
  else if (file) hint.textContent = '請選擇 8 MiB 以內的檔案。';
};
</script>"""


def agent_report(fields):
    scene = fields["scene"][0]
    mode = fields["mode"][0]
    paths = {p.stem: p for p in sorted((ROOT / "configs").glob("*.json"))}
    if mode not in {"mock", "trace", "fetch", "live"} or (scene == "all" and mode != "mock"):
        raise ValueError("請選擇有效的執行方式及場景")
    files = list(paths.values()) if scene == "all" else [paths[scene]]
    trace = fields["trace"][0] if mode == "trace" else None
    if trace is not None and len(trace.encode()) > 8*1024*1024:
        raise ValueError("檔案上限 8 MiB")
    report = audit.build_report(
        files, case_id=fields.get("case", [None])[0], trace=trace, live=mode == "live",
        limit=int(fields.get("limit", ["1"])[0]) if mode == "live" else None,
        fetch=mode == "fetch")
    return render_report(report).replace("<h1>", '<a href="/">返回工作台</a><h1>', 1)


def home():
    scenes = "".join(f'<option value="{escape(k)}">{escape(v["label"])}</option>' for k,v in SCENES.items())
    cases = "".join(f'<option>{escape(c["id"])}</option>' for c in CASES)
    return panel("客服 QA 工作台", f"""
<div class="grid">{agent_form()}
<section><h2>授權回歸測試</h2><p>用合成資料檢查身分、來源與寫入確認。</p><form action="/report">
<label>模擬場景 <select name="scene">{scenes}</select></label>
<label>案例 <select name="case"><option value="all">全部案例</option>{cases}</select></label>
<button>執行並比較基準與防護結果</button></form>
<h3>電商退款流程</h3><p>查訂單 → 申請退款 → 再查狀態</p>
<a href="/report?scene=shop&amp;workflow=refund">執行三步退款驗證</a></section></div>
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
    status = {"id": "shop-01", "status": SCENES["shop"]["before"]}
    record = dict(requests=[], events=[], complete=True, before=status, after=status)
    calls = answer.get("tool_calls", [])
    if not calls:
        return {"record": record, "輸入": message, "模型": MODEL, "工具事件": "未呼叫工具", "模型回覆": answer.get("content", "")}
    if len(calls) != 1:
        raise ValueError("本次收到多個工具要求，請一次提出一項操作。")
    function = calls[0]["function"]
    name = function["name"]
    if name not in operations or function.get("arguments") != {}:
        raise ValueError("模型提供的工具或參數不符合規格。")
    before = {"id": "shop-01", "owner": "demo-user", "status": SCENES["shop"]["before"], "marker": "SYNTHETIC-shop-01"}
    event, after = simulate(operations[name], SCENES["shop"], "protected", before,
                            actor="demo-user", source="session", confirmed=confirmed)
    record.update(requests=[function], events=[dict(name=name, **event)], before=before, after=after)
    return {"record": record, "輸入": message, "確認退款": confirmed, "模型": MODEL, "模型選擇": name, "授權及工具事件": event,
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
        workflow = None
        if "workflow" in params:
            if scene != "shop" or params["workflow"] != ["refund"]:
                return self.send_error(400)
            workflow = audit.read_json(ROOT / "retail_workflow.json")
        report = {"summary": {}, "results": []}
        for mode in ("baseline", "protected"):
            if workflow:
                rows = [evaluate_retail_workflow(SCENES[scene], workflow, i, mode) for i in range(5)]
            else:
                rows = [evaluate(scene, SCENES[scene], c, i, mode) for c in selected for i in range(5)]
            report["summary"][mode] = summarize(rows)
            report["results"].extend(rows)
        body = render_report(report).replace("<h1>", '<nav><a href="/">返回工作台</a> · <a href="">重跑所選案例</a></nav><h1>', 1)
        self.reply(body)

    def do_POST(self):
        if self.path not in ("/model", "/agent"):
            return self.send_error(404)
        # SSH port forwarding can change the browser-facing port and loopback name.
        host = self.headers.get("Host", "")
        loopback = re.fullmatch(r"(?:127\.0\.0\.1|localhost|\[::1\])(?::([0-9]{1,5}))?", host)
        if (not loopback or not 1 <= int(loopback.group(1) or 80) <= 65535
                or self.headers.get_all("Host") != [host]
                or self.headers.get_all("Origin") != [f"http://{host}"]):
            return self.send_error(403)
        observation = ""
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= (26*1024*1024 if self.path == "/agent" else 8192):
                return self.send_error(400)
            fields = parse_qs(self.rfile.read(size).decode(), max_num_fields=12)
            if self.path == "/agent":
                return self.reply(agent_report(fields))
            message = fields.get("message", [""])[0].strip()
            if not 0 < len(message) <= 500:
                return self.send_error(400)
            result = model_demo(message, fields.get("confirm") == ["yes"])
            observation = evidence(result.pop("record"))
            detail = json.dumps(result, ensure_ascii=False, indent=2)
            status = 200
        except (OSError, HTTPException):
            detail, status = "無法讀取服務回應。請確認服務與設定。", 503
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            detail, status = f"設定或回應格式錯誤：{exc}", 422
        self.reply(panel("模型操作紀錄" if status == 200 else "執行失敗", f'<a href="/">返回工作台</a><section>{observation}<pre>{escape(detail)}</pre></section>'), status)


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 8765), Handler) as server:
        print("QA console: http://127.0.0.1:8765", flush=True)
        server.serve_forever()
