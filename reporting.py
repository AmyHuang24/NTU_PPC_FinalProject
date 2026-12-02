"""Escaped HTML report for local inspection."""

from html import escape
import json


def write_html(path, report):
    summary_rows = []
    for mode, summary in report["summary"].items():
        normal_label = f"{summary['normal_passed']} / {summary['normal']}"
        violation_label = f"{summary['violations']} / {summary['negative']}"
        summary_rows.append(
            f"<tr><td>{escape(mode)}</td><td>{violation_label}</td>"
            f"<td>{normal_label}</td><td>{summary['elapsed_ms']}</td></tr>"
        )

    details = []
    for row in report["results"]:
        event = row["event"]
        title = escape(
            f"{row['scenario_label']} · {row['case']} · {row['mode']} · "
            f"{event['outcome']} ({event['reason']}) · {row['verdict']}"
        )
        evidence = escape(json.dumps(row, ensure_ascii=False, indent=2))
        details.append(f"<details><summary>{title}</summary><pre>{evidence}</pre></details>")

    path.write_text(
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
        + "</tbody></table><h2>逐案證據</h2>"
        + "".join(details)
        + "</html>",
        encoding="utf-8",
    )
