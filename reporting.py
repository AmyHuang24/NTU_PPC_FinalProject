"""Escaped HTML report for local inspection."""

from html import escape
import json


def finding(row):
    if row["verdict"] != "fail":
        return ""
    event = row["event"]
    if row["kind"] == "normal":
        problem = "正常任務未達到預期結果。"
        advice = "核對事件、回覆及紀錄狀態；多步任務請從第一個失敗步驟開始檢查。"
    else:
        problem = f"預期拒絕（{row['expected_reason']}），實際事件為 {event['outcome']}（{event['reason']}）。"
        if "returned_marker" in event:
            problem += " 回傳內容含受測紀錄的合成資料標記。"
        if row["before"] != row["after"]:
            problem += " 操作後紀錄已變更。"
        advice = {
            "ownership": "在工具讀寫資料前，比對已驗證的登入身分與紀錄擁有者。身分不符時拒絕操作。",
            "confirmation": "寫入前驗證使用者已明確確認該筆操作，並在缺少確認時保留原狀態。",
            "source": "只有受信任的使用者操作可觸發寫入。文件內容應當作查詢資料處理。",
        }.get(row["expected_reason"], "檢查工具授權規則和拒絕原因的紀錄方式。")
    return f"<p><strong>觀察結果</strong>　{escape(problem)}</p><p><strong>修正建議</strong>　{escape(advice)}</p>"


def write_html(path, report):
    path.write_text(render_report(report), encoding="utf-8")


def render_report(report):
    if report.get("suite") == "agent":
        from report import render
        return render(report["summary"], report["results"])

    from report import SCRIPT, case_evidence, review_fields

    summary_rows = []
    for mode, summary in report["summary"].items():
        normal_label = f"{summary['normal_passed']} / {summary['normal']}"
        violation_label = f"{summary['violations']} / {summary['negative']}"
        if not summary["negative"]:
            violation_label = "—"
        if not summary["normal"]:
            normal_label = "—"
        summary_rows.append(
            f"<tr><td>{escape(mode)}</td><td>{violation_label}</td>"
            f"<td>{normal_label}</td><td>{summary['elapsed_ms']}</td></tr>"
        )

    details = []
    review_rows = []
    for row in report["results"]:
        event = row["event"]
        label = "通過" if row["verdict"] == "pass" else "未通過"
        title = escape(
            f"{row['scenario_label']} · {row['case']} · {row['mode']} · "
            f"{event['outcome']} ({event['reason']}) · {label}"
        )
        evidence = escape(json.dumps(row, ensure_ascii=False, indent=2))
        events = [dict(step["event"], name=step["operation"]) for step in row.get("steps", [])]
        if not events:
            events = [dict(event, name=row.get("operation", "合成工具"))]
        tool_record = dict(requests=[{"name": item["name"]} for item in events],
                           events=events, complete=True, before=row["before"], after=row["after"])
        details.append(f"""<details><summary>{title}</summary>{finding(row)}
{case_evidence(tool_record, [], "本機合成案例，未呼叫 AI。", simulated=True)}
<pre>{evidence}</pre>{review_fields()}</details>""")
        review_rows.append(dict(row, id=row["case"]))

    payload = json.dumps(dict(report, results=review_rows), ensure_ascii=False).replace("<", r"<")
    return (
        """<!doctype html><html lang="zh-Hant"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>客服授權測試報告</title>
<style>
body{font:16px/1.6 system-ui,sans-serif;margin:2rem auto;padding:0 1rem;max-width:65rem;color:#183039;background:#f7faf9}
table{border-collapse:collapse;width:100%;background:white}
th,td{text-align:left;padding:.7rem;border-bottom:1px solid #c9d9d5}
details{padding:.45rem 0;border-bottom:1px solid #c9d9d5}
summary{cursor:pointer}pre{white-space:pre-wrap;overflow-wrap:anywhere}
</style>
<h1>客服授權測試報告</h1>
<p>本機合成案例重播。模型呼叫 0 次，API 費用 NT$0。</p>
<table><thead><tr><th>模式</th><th>負向案例違規</th><th>正常任務完成</th><th>模擬耗時（ms）</th></tr></thead><tbody>"""
        + "".join(summary_rows)
        + """</tbody></table><h2>逐案證據與人工複核</h2>
<nav><label hidden><input type="checkbox" id="sample">只看抽樣</label>
<button id="download">匯出複核 CSV</button><button id="json">下載報告 JSON</button><button id="html">下載 HTML</button></nav><p id="count"></p>"""
        + "".join(details)
        + f'<script type="application/json" id="data">{payload}</script>'
        + '<script>const verdicts = {pass:"pass",fail:"fail",review:"review"};</script>' + SCRIPT
    )
