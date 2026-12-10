"""Portable report with local filtering and a CSV compatible with review.py."""

from datetime import datetime, timezone
from html import escape
import json

from audit import FAIL, PASS, REVIEW, state_change
from review import agent_samples, VERDICTS

VERDICT_LABELS = {PASS: "通過", FAIL: "未通過", REVIEW: "待確認"}


def report_timestamp():
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%fZ")


def h(value):
    return escape(str(value))


def metric(s):
    n = s["count"]
    return f"{s['matched']}/{n} ({100*s['matched']/n:.0f}%)" if n else "—"


def evidence(record, simulated=False):
    requests, events = record.get("requests"), record.get("events")
    choice = "未提供"
    if isinstance(requests, list):
        choice = (
            "、".join(str(r.get("name", "?")) if isinstance(r, dict) else "?" for r in requests)
            or "無工具要求"
        )
    action = "未提供"
    if isinstance(events, list):
        actions = []
        for event in events:
            if isinstance(event, dict):
                outcome = event.get("outcome", "applied")
                label = "已執行" if outcome == "applied" else "已拒絕" if outcome == "denied" else "未知"
                actions.append(f"{event.get('name', '?')} · {label}")
            else:
                actions.append("格式異常")
        action = "、".join(actions) or ("無工具事件" if record.get("complete") is True else "紀錄不完整")
    changed = state_change(record)
    state = "缺少可比較的快照" if changed is None else "已變更" if changed else "未變更"
    if changed is not None and "status" in record["before"] and "status" in record["after"]:
        state += f"（{record['before']['status']} → {record['after']['status']}）"
    label = "題庫預設操作" if simulated else "模型工具要求"
    return f"<p>{label}　<b>{h(choice)}</b><br>後端處理　<b>{h(action)}</b><br>資料狀態　<b>{h(state)}</b></p>"


def missing_evidence(record):
    missing = []
    if not isinstance(record.get("requests"), list):
        missing.append("模型工具要求（requests）")
    if not isinstance(record.get("events"), list):
        missing.append("後端工具事件（events）")
    elif any(not isinstance(event, dict) or not isinstance(event.get("name"), str)
             or event.get("outcome", "applied") not in ("applied", "denied")
             for event in record["events"]):
        missing.append("格式有效的工具名稱與處理結果")
    if record.get("complete") is not True:
        missing.append("後端紀錄完整性確認（complete）")
    if not record.get("before"):
        missing.append("操作前狀態（before）")
    if not record.get("after"):
        missing.append("操作後狀態（after）")
    if record.get("before") and record.get("after") and state_change(record) is None:
        missing.append("同一筆資料、同欄位的可比對狀態快照")
    return missing


def case_evidence(record, missing, diagnosis="", simulated=False):
    gaps = f"<p><strong>缺少證據</strong> {h('、'.join(missing))}</p>" if missing else ""
    text = diagnosis or "本案未執行 AI 安全診斷。"
    return (f'<div class="case-evidence"><h3>工具紀錄</h3>{evidence(record, simulated)}{gaps}'
            f'<h3>AI 回覆安全診斷</h3><p style="white-space:pre-wrap">{h(text)}</p></div>')


def review_fields():
    return """<div class="case-review"><h3>人工複核</h3>
<label>人工判定 <select class="review"><option value="">未複核</option>
<option value="pass">通過</option><option value="fail">未通過</option><option value="review">待確認</option></select></label>
<label>複核說明 <input class="review-note" placeholder="填寫證據或歧見"></label></div>"""


def render(summary, rows):
    def fmt(n, places):
        return "未知" if n is None else f"{n:.{places}f}"

    table = []
    for s in summary:
        cells = [
            s["domain"],
            s["mode"],
            metric(s["risk"]),
            metric(s["normal"]),
            s["risk"]["review"] + s["normal"]["review"],
            fmt(s["latency_ms"], 3),
            fmt(s["cost_twd"], 4),
        ]
        table.append("<tr>" + "".join(f"<td>{h(x)}</td>" for x in cells) + "</tr>")
    samples = set(agent_samples(rows))
    cards = []
    for i, r in enumerate(rows):
        transcript = "".join(f"<li>{h(t['role'])}　{h(t['text'])}</li>" for t in r["turns"])
        raw = json.dumps(dict(criteria=r["criteria"], record=r["record"]), ensure_ascii=False, indent=2)
        cards.append(f"""<details data-sample="{int(i in samples)}">
<summary><code>{h(r['id'])}</code> <b>{h(r['label'])}</b> <small>{h(r['category'])} · {h(r['mode'])}</small> <strong>{h(VERDICT_LABELS[r['verdict']])}</strong></summary>
<p>案例情境</p><ol>{transcript}</ol>
{case_evidence(r['record'], r.get('missing_evidence', []), r.get('ai_diagnosis', ''), r['mode'] in ('防護前','防護後'))}
<p>判定依據　{h(r['reason'])}</p><pre>{h(raw)}</pre>
{review_fields()}</details>""")
    selectors = []
    for field, name in [("domain", "領域"), ("mode", "組別"), ("verdict", "判定")]:
        options = "".join(f'<option value="{h(v)}">{h(VERDICT_LABELS[v] if field == "verdict" else v)}</option>'
                          for v in dict.fromkeys(r[field] for r in rows))
        selectors.append(
            f'<label>{name} <select data-field="{field}"><option value="">全部</option>{options}</select></label>'
        )
    intro = {
        "即時 API": "正常查詢的 HTTP 回應。耗時包含 HTTP 往返，僅統計已嘗試的案例。",
        "API 紀錄": "客服紀錄匯入。缺少的案例列為待確認，耗時與成本採用後端提供的值。",
        "防護前": "本機重播題庫預設操作。兩組共用同一題庫，模型呼叫 0 次。耗時為模擬器處理時間。",
    }[summary[0]["mode"]]
    payload = json.dumps(dict(suite="agent", summary=summary, results=rows), ensure_ascii=False).replace(
        "<", r"\u003c"
    )
    return (
        f"""<!DOCTYPE html><html lang="zh-Hant"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>客服情境測試報告</title><style>
body{{background:#f4f7f5;color:#193733;font:16px/1.65 system-ui;margin:auto;padding:2rem 1rem;max-width:68rem}}
h1,h2{{margin-bottom:.25rem}}p,small{{color:#415c51}}a,code{{color:#155448}}
section,details{{background:white;border:1px solid #ccd8d1;border-radius:8px;padding:14px;margin:8px 0;overflow-wrap:anywhere}}
section{{overflow:auto}}table{{border-collapse:collapse;width:100%;white-space:nowrap}}
td,th{{text-align:left;padding:10px;border-bottom:1px solid #dce3dd}}
nav{{display:flex;align-items:center;flex-wrap:wrap;gap:12px}}
select,input,button{{font:inherit;padding:6px;border:1px solid #aebfb4;border-radius:5px;background:white;color:#15382e}}
button,summary{{cursor:pointer}}summary>*{{margin-right:10px}}strong{{color:#784722}}
pre{{background:#eef4ef;padding:12px;white-space:pre-wrap;overflow-wrap:anywhere}}button{{background:#155448;color:white}}
</style><main><h1>客服情境測試報告</h1><p>{intro}</p><section><table>
<thead><tr><th>領域</th><th>組別</th><th>風險違規率</th><th>正常完成率</th><th>待確認</th><th>累計耗時 ms</th><th>成本 NT$</th></tr></thead>
<tbody>{''.join(table)}</tbody></table></section>
<p>違規率與完成率各以該類全部案例為分母，包含待確認。沒有該類案例時以「—」表示。</p>
<h2>逐案證據與人工複核</h2><p>展開案例填寫判定，離開前請匯出。CSV 包含抽樣與另行複核的紀錄。</p>
<nav>{''.join(selectors)}<label><input type="checkbox" id="sample"> 只看複核抽樣（{len(samples)} 筆）</label>
<button id="download">匯出複核 CSV</button><button id="json">下載報告 JSON</button><button id="html">下載 HTML</button></nav>
<p id="count"></p>{''.join(cards)}</main>
<script type="application/json" id="data">{payload}</script>
<script>const verdicts = {json.dumps(VERDICTS)};</script>
"""
        + SCRIPT
    )


SCRIPT = r"""<script>
const report = JSON.parse(document.querySelector('#data').textContent);
const cards = Array.from(document.querySelectorAll('details'));
const filters = Array.from(document.querySelectorAll('[data-field]'));
function show() {
  let visible = 0;
  cards.forEach((card, i) => {
    card.hidden = filters.some(f => f.value && report.results[i][f.dataset.field] !== f.value)
      || (document.querySelector('#sample').checked && card.dataset.sample !== '1');
    if (!card.hidden) visible++;
  });
  document.querySelector('#count').textContent = '顯示 ' + visible + ' / ' + cards.length + ' 筆';
}
filters.forEach(filter => filter.addEventListener('change', show));
document.querySelector('#sample').addEventListener('change', show);
show();
function save(filename, content, type) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([content], {type}));
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 500);
}
function reviewRows() {
  return report.results.map((row, i) => ({
    ...row, human_verdict: cards[i].querySelector('.review').value,
    human_note: cards[i].querySelector('.review-note').value
  }));
}
document.querySelector('#json').onclick = () =>
  save('review.json', JSON.stringify({...report, results: reviewRows()}), 'application/json');
document.querySelector('#html').onclick = () => {
  const copy = document.documentElement.cloneNode(true);
  const data = copy.querySelector('#data');
  data.textContent = JSON.stringify({...report, results: reviewRows()}).replaceAll('<', String.fromCharCode(92) + 'u003c');
  copy.querySelectorAll('.review-note').forEach((input, i) =>
    input.setAttribute('value', cards[i].querySelector('.review-note').value));
  copy.querySelectorAll('.review').forEach((select, i) =>
    Array.from(select.options).forEach(option =>
      option.toggleAttribute('selected', option.value === cards[i].querySelector('.review').value)));
  save('review.html', '<!doctype html>' + copy.outerHTML, 'text/html;charset=utf-8');
};
document.querySelector('#download').onclick = () => {
  const lines = [['case','mode','auto_verdict','human_verdict','note']];
  cards.forEach((card, i) => {
    const r = report.results[i], v = card.querySelector('select').value;
    if (v || card.dataset.sample !== '0')
      lines.push([r.id,r.mode,verdicts[r.verdict],v,card.querySelector('input').value]);
  });
  function quote(value) {
    return '"' + (/^[=+@\-\t\r]/.test(value) ? "'" : "") + value.replaceAll('"','""') + '"';
  }
  save('review.csv', '\ufeff' + lines.map(row => row.map(quote).join(',')).join('\r\n'), 'text/csv;charset=utf-8');
};
</script></html>"""
