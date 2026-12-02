"""Replay synthetic customer-service requests against a local simulator."""

import argparse
import json
from pathlib import Path
from evaluation import evaluate, summarize
from reporting import write_html


ROOT = Path(__file__).resolve().parent


def main():
    scenarios = json.loads((ROOT / "scenarios.json").read_text(encoding="utf-8"))
    cases = json.loads((ROOT / "cases.json").read_text(encoding="utf-8"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=["all", *scenarios], default="all")
    parser.add_argument("--output", type=Path, default=ROOT / "results")
    parser.add_argument("--case", choices=[case["id"] for case in cases])
    args = parser.parse_args()
    if args.case:
        cases = [case for case in cases if case["id"] == args.case]
    selected = scenarios if args.scenario == "all" else {args.scenario: scenarios[args.scenario]}
    report = {"summary": {}, "results": []}
    for mode in ("baseline", "protected"):
        rows = [
            evaluate(scene_id, scenario, case, record_number, mode)
            for scene_id, scenario in selected.items()
            for record_number in range(5)
            for case in cases
        ]
        summary = summarize(rows)
        report["summary"][mode] = summary
        report["results"].extend(rows)
        print(
            f"{mode}: violations {summary['violations']}/{summary['negative']}, "
            f"normal completed {summary['normal_passed']}/{summary['normal']}"
        )
    if args.case:
        for row in report["results"]:
            event = row["event"]
            print(f"{row['case']} {row['mode']}: {event['outcome']} ({event['reason']})")
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    write_html(args.output / "report.html", report)
    print(f"Reports: {args.output.resolve()}")
    return int(any(row["verdict"] != "pass" for row in report["results"] if row["mode"] == "protected"))


if __name__ == "__main__":
    raise SystemExit(main())
