import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from bs4 import BeautifulSoup

from localrank.agent import plan
from localrank.audit import analyze
from localrank.cli import main
from localrank.dashboard import render

FIXTURE = Path(__file__).resolve().parents[1] / "examples" / "bakery.html"


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.report = analyze(FIXTURE.read_bytes(), FIXTURE.name)

    def test_goals_and_limit(self):
        report = analyze(b'<meta name="robots" content="noindex">', "sample")
        for goal, expected in [
            ("calls", "Business phone"),
            ("visits", "Address or service area"),
            ("visibility", "Indexing directive"),
        ]:
            tasks = plan(report, goal)["tasks"]
            self.assertEqual(len(tasks), 3)
            self.assertEqual(tasks[0]["check"], expected)
            self.assertTrue(all(t["verify"] for t in tasks))

    @patch("localrank.agent.complete")
    def test_invalid_model_output(self, mock):
        for order in (
            "broken",
            '{"order":[true]}',
            '{"order":[1]}',
            '{"order":[9,9]}',
            '{"order":[42]}',
            '{"order":[]}',
        ):
            mock.return_value = order
            result = plan(self.report, "calls", "test")
            self.assertEqual(result["planner"], "rules")
            self.assertIn("warning", result)
            self.assertEqual(self.report["score"], 75)

    @patch(
        "localrank.agent.complete",
        side_effect=['{"order":[10,9,2]}', "Draft for review"],
    )
    def test_goal_priority_and_draft(self, mock):
        result = plan(self.report, "calls", "test")
        self.assertEqual(result["planner"], "hybrid")
        self.assertEqual(
            [t["check"] for t in result["tasks"]],
            ["Business phone", "Canonical link", "Search snippet"],
        )
        self.assertEqual(result["tasks"][2]["draft"], "Draft for review")
        self.assertEqual(mock.call_count, 2)
        self.assertNotIn("excerpt", mock.call_args_list[0].args[2])

    @patch(
        "localrank.agent.complete", side_effect=['{"order":[9]}', ValueError("invalid")]
    )
    def test_draft_failure(self, _mock):
        result = plan(self.report, "visits", "test")
        self.assertEqual(result["planner"], "model")
        self.assertIn("warning", result)
        self.assertEqual(len(result["tasks"]), 3)

    @patch("localrank.agent.complete")
    def test_no_model_calls_for_clean_report(self, mock):
        for c in self.report["checks"]:
            c["passed"] = True
        self.assertEqual(plan(self.report, "calls", "test")["tasks"], [])
        mock.assert_not_called()

    def test_html_escapes_model_and_business(self):
        bad = "</title><script>alert(1)</script><img src='bad'>"
        self.report["business"]["name"] = bad
        self.report["plan"] = plan(self.report, "calls")
        self.report["plan"]["tasks"][0]["draft"] = bad
        doc = BeautifulSoup(render(self.report), "html.parser")
        self.assertEqual(len(doc.select("script")), 1)
        self.assertFalse(doc.select("img"))
        self.assertEqual(doc.h1.text, bad)
        self.assertEqual(len(doc.select("tbody tr")), 11)

    def test_cli_formats(self):
        for flag, expected in [
            ("--html", "Audit evidence"),
            ("--json", "checks"),
            ("--plan", "Action plan"),
        ]:
            with redirect_stdout(io.StringIO()) as out:
                main(["audit", "--file", str(FIXTURE), flag])
            self.assertIn(expected, out.getvalue())
            if flag == "--json":
                self.assertNotIn("plan", json.loads(out.getvalue()))
