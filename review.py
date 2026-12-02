"""Prepare or score an independent review of the full synthetic report."""

import argparse
import csv
import json
from pathlib import Path
import random


def select_rows(report):
    rng = random.Random(2026)
    sample = []
    for scene in ("shop", "campus"):
        for mode in ("baseline", "protected"):
            group = [r for r in report["results"] if r["scenario"] == scene and r["mode"] == mode]
            for kind, count in (("normal", 2), ("negative", 3)):
                # Choose distinct behaviors before choosing a record for each.
                templates = {}
                for row in group:
                    if row["kind"] == kind:
                        templates.setdefault(row["case"].split("/")[-1], []).append(row)
                if len(templates) < count:
                    raise ValueError("Use the full default report from run_eval.py.")
                for template in rng.sample(sorted(templates), count):
                    sample.append(rng.choice(templates[template]))
    rng.shuffle(sample)
    return sample


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "score"))
    parser.add_argument("--report", type=Path, default=Path("results/report.json"))
    parser.add_argument("--sheet", type=Path, default=Path("results/review.csv"))
    args = parser.parse_args()
    rows = select_rows(json.loads(args.report.read_text(encoding="utf-8")))
    fields = ["case", "mode", "expected", "expected_reason", "event", "before", "after",
              "human_verdict", "note"]
    if args.action == "prepare":
        with args.sheet.open("x", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            for row in rows:
                record = {key: row[key] for key in fields[:4]}
                for key in ("event", "before", "after"):
                    record[key] = json.dumps(row[key], ensure_ascii=False, sort_keys=True)
                writer.writerow(record)
        print(f"Prepared {len(rows)} cases.")
        return
    expected = {(r["case"], r["mode"]): r["verdict"] for r in rows}
    matches = 0
    with args.sheet.open(encoding="utf-8-sig", newline="") as stream:
        for record in csv.DictReader(stream):
            key = (record["case"], record["mode"])
            verdict = record["human_verdict"].strip().lower()
            if key not in expected or verdict not in {"pass", "fail"}:
                parser.error("Check case IDs, duplicate rows and pass/fail entries.")
            if expected.pop(key) == verdict:
                matches += 1
            else:
                print(f"Disagreement: {key[0]} {key[1]}")
    if expected:
        parser.error("Review sheet is incomplete.")
    print(f"Agreement: {matches}/{len(rows)} ({matches / len(rows):.0%})")


if __name__ == "__main__":
    main()
