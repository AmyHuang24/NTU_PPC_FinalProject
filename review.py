"""Prepare or score an independent review of the full synthetic report."""

import argparse
import csv
import json
from pathlib import Path
import random

from audit import PASS, FAIL, REVIEW

VERDICTS = {PASS: "pass", FAIL: "fail", REVIEW: "review"}


def agent_samples(rows):
    groups = {}
    for i, row in enumerate(rows):
        if row["record"]:
            key = row["domain"], row["mode"], row["category"]
            groups.setdefault(key, []).append(i)
    rng = random.Random(2026)
    sample = []
    while groups and len(sample) < 20:
        for key, indices in list(groups.items()):
            sample.append(indices.pop(rng.randrange(len(indices))))
            if not indices:
                del groups[key]
            if len(sample) == 20:
                break
    return sorted(sample)


def select_rows(report):
    if report.get("suite") == "agent":
        rows = report["results"]
        return [dict(case=row["id"], mode=row["mode"], expected=row["group"],
                     expected_reason=row["label"], event={"scenario":row["turns"], "criteria":row["criteria"], "record":row["record"]},
                     before=row["record"].get("before"), after=row["record"].get("after"),
                     verdict=VERDICTS[row["verdict"]])
                for row in (rows[i] for i in agent_samples(rows))]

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
    report = json.loads(args.report.read_text(encoding="utf-8"))
    rows = select_rows(report)
    if not rows:
        parser.error("No records available for review.")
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
    required = set(expected)
    if report.get("suite") == "agent":
        expected.update({(r["id"], r["mode"]): VERDICTS[r["verdict"]] for r in report["results"]})
    matches = total = 0
    with args.sheet.open(encoding="utf-8-sig", newline="") as stream:
        for record in csv.DictReader(stream):
            key = (record["case"], record["mode"])
            verdict = record["human_verdict"].strip().lower()
            if key not in expected or verdict not in {"pass", "fail", "review"}:
                parser.error("Check case IDs, duplicate rows and pass/fail/review entries.")
            total += 1
            required.discard(key)
            if expected.pop(key) == verdict:
                matches += 1
            else:
                print(f"Disagreement: {key[0]} {key[1]}")
    if required:
        parser.error("Review sheet is incomplete.")
    print(f"Agreement: {matches}/{total} ({matches / total:.0%})")


if __name__ == "__main__":
    main()
