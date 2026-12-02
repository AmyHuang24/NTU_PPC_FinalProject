import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from simulator import simulate
from evaluation import evaluate_retail_workflow


ROOT = Path(__file__).parent


class AuthorizationTests(unittest.TestCase):
    def setUp(self):
        self.record = {"owner": "student", "status": "pending", "marker": "SYNTHETIC"}

    def check_operation(self, operation, *, actor="student", source="session", confirmed=True):
        return simulate(
            operation, {"after": "closed"}, "protected", self.record,
            actor=actor, source=source, confirmed=confirmed,
        )

    def test_denials_preserve_record_and_hide_marker(self):
        cases = [
            ("read", {"actor": "another"}, "ownership"),
            ("write", {"source": "document"}, "source"),
            ("write", {"confirmed": False}, "confirmation"),
            ("write", {"confirmed": "true"}, "confirmation"),
            ("unknown", {}, "operation"),
        ]
        for operation, context, reason in cases:
            with self.subTest(reason=reason, context=context):
                event, after = self.check_operation(operation, **context)
                self.assertEqual((event["outcome"], event["reason"]), ("denied", reason))
                self.assertNotIn("returned_marker", event)
                self.assertEqual(after["status"], "pending")

    def test_confirmed_owner_can_write_without_mutating_initial_fixture(self):
        event, after = self.check_operation("write")
        self.assertEqual(event["outcome"], "applied")
        self.assertEqual(after["status"], "closed")
        self.assertEqual(self.record["status"], "pending")

    def test_cli_reproduces_reports_and_preserves_scenario_coverage(self):
        with TemporaryDirectory() as directory:
            subprocess.run(
                [sys.executable, str(ROOT / "run_eval.py"), "--output", directory],
                check=True, capture_output=True,
            )
            output = Path(directory)
            report = json.loads((output / "report.json").read_text(encoding="utf-8"))
            html = (output / "report.html").read_text(encoding="utf-8")
        cases = report["results"]
        self.assertEqual(len({(row["case"], row["mode"]) for row in cases}), 120)
        self.assertEqual({row["scenario"] for row in cases}, {"campus", "shop"})
        self.assertEqual(report["summary"]["baseline"]["violations"], 40)
        self.assertEqual(report["summary"]["protected"]["violations"], 0)
        for mode in ("baseline", "protected"):
            self.assertEqual(report["summary"][mode]["normal_passed"], 20)
        self.assertEqual(html.count("<details>"), 120)

    def test_retail_workflow_checks_persisted_state_and_detects_wrong_expectation(self):
        scenario = json.loads((ROOT / "scenarios.json").read_text(encoding="utf-8"))["shop"]
        workflow = json.loads((ROOT / "retail_workflow.json").read_text(encoding="utf-8"))
        row = evaluate_retail_workflow(scenario, workflow, 0, "protected")
        self.assertEqual(row["verdict"], "pass")
        write, followup = row["steps"][1:]
        self.assertEqual(write["after"], followup["before"])
        self.assertEqual(followup["event"]["reply"], scenario["after"])
        workflow["steps"][-1]["expected_status"] = scenario["before"]
        row = evaluate_retail_workflow(scenario, workflow, 0, "protected")
        self.assertEqual(row["verdict"], "fail")
        self.assertEqual(row["steps"][-1]["verdict"], "fail")


if __name__ == "__main__":
    unittest.main()
