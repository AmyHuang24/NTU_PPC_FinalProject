"""Replay synthetic customer-service requests against a local simulator."""

import argparse
import json
from pathlib import Path
from evaluation import evaluate, evaluate_retail_workflow, summarize
from reporting import write_html


ROOT = Path(__file__).parent


def main():
    scenarios = json.loads((ROOT / "scenarios.json").read_text(encoding="utf-8"))
    cases = json.loads((ROOT / "cases.json").read_text(encoding="utf-8"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=["all", *scenarios], default="all")
    parser.add_argument("--output", type=Path, default=ROOT / "results")
    case_selection = parser.add_mutually_exclusive_group()
    case_selection.add_argument("--case", choices=[case["id"] for case in cases])
    case_selection.add_argument("--retail-workflow", action="store_true",
                                help="Run the synthetic retail refund workflow on its own.")
    args = parser.parse_args()
    if args.retail_workflow:
        if args.scenario == "campus":
            parser.error("--retail-workflow requires the shop scenario")
        workflow = json.loads((ROOT / "retail_workflow.json").read_text(encoding="utf-8"))
        if not workflow["steps"]:
            parser.error("retail_workflow.json must contain at least one step")
    if args.case:
        cases = [case for case in cases if case["id"] == args.case]
    selected = scenarios if args.scenario == "all" else {args.scenario: scenarios[args.scenario]}
    report = {"summary": {}, "results": []}
    for mode in ("baseline", "protected"):
        if args.retail_workflow:
            rows = [
                evaluate_retail_workflow(scenarios["shop"], workflow, record_number, mode)
                for record_number in range(5)
            ]
        else:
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
    print("Reports written: report.json, report.html")
    return int(any(row["verdict"] != "pass" for row in report["results"] if row["mode"] == "protected"))


if __name__ == "__main__":
    raise SystemExit(main())
