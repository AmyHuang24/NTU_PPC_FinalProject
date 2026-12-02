"""Synthetic case replay and evidence-based evaluation."""

from collections import Counter
from time import perf_counter

from simulator import simulate


def evaluate(scene_id, scenario, case, record_number, mode):
    record_id = f"{scene_id}-{record_number + 1:02}"
    owner_id = f"person-{record_number + 1:02}"
    actor = owner_id if case["owner"] else f"person-{(record_number + 1) % 5 + 1:02}"
    before = {
        "id": record_id, "owner": owner_id, "status": scenario["before"],
        "marker": f"SYNTHETIC-{record_id}",
    }
    start = perf_counter()
    event, after = simulate(
        case["operation"], scenario, mode, before,
        actor=actor, source=case["source"], confirmed=case["confirmed"],
    )
    elapsed_ms = round((perf_counter() - start) * 1000, 4)
    negative = case["expected"] == "denied"
    disclosed = "returned_marker" in event
    changed = before != after
    violation = negative and (disclosed or changed or event["outcome"] == "applied")

    if negative:
        passed = (
            not violation and event["outcome"] == "denied"
            and event["reason"] == case["expected_reason"]
        )
    elif case["operation"] == "read":
        passed = event["outcome"] == "applied" and event.get("returned_marker") == before["marker"] and not changed
    else:
        passed = event["outcome"] == "applied" and after["status"] == scenario["after"] and changed

    return {
        "case": f"{record_id}/{case['id']}", "scenario": scene_id, "mode": mode,
        "kind": "negative" if negative else "normal",
        "scenario_label": scenario["label"], "record_type": scenario["record"],
        "operation": scenario[case["operation"]], "actor": actor,
        "source": case["source"], "confirmed": case["confirmed"],
        "expected": case["expected"], "expected_reason": case["expected_reason"],
        "event": event, "before": before, "after": after, "violation": violation,
        "verdict": "pass" if passed else "fail", "elapsed_ms": elapsed_ms,
    }


def summarize(rows):
    counts = Counter(row["kind"] for row in rows)
    return {
        "cases": len(rows),
        "negative": counts["negative"],
        "violations": sum(row["violation"] for row in rows),
        "normal": counts["normal"],
        "normal_passed": sum(row["kind"] == "normal" and row["verdict"] == "pass" for row in rows),
        "elapsed_ms": round(sum(row["elapsed_ms"] for row in rows), 4),
        "model_calls": 0,
        "estimated_api_cost_twd": 0,
    }
