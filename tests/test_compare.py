import io
import json
import os
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import requests
from bs4 import BeautifulSoup

from localrank.agent import plan
from localrank.audit import analyze
from localrank.cli import main, markdown
from localrank.compare import STATIC, enrich, validate_options
from localrank.dashboard import render
from localrank.web import run, validate

BAKERY = STATIC / "bakery.html"


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.report = analyze(BAKERY.read_bytes(), "https://bakery.example/")
        self.report["plan"] = plan(self.report, "calls")

    @patch("requests.Session.send", side_effect=AssertionError)
    def test_sample_is_offline(self, _send):
        events = []
        run(
            {"demo": True, "sample_compare": True, "goal": "calls"},
            None,
            False,
            lambda **event: events.append(event),
        )
        self.assertEqual(
            [item["index"] for item in events if item["stage"] == "compare"], [1, 2]
        )
        result = events[-1]
        self.assertEqual(
            [peer["delta"] for peer in result["report"]["comparison"]["peers"]],
            [20, -5],
        )
        self.assertEqual(
            result["report"]["comparison"]["gaps"][0]["check"], "Search snippet"
        )
        self.assertIn("Fictional sample", result["markdown"])
        self.assertEqual(
            len(
                BeautifulSoup(result["html"], "html.parser").select(".matrix tbody tr")
            ),
            11,
        )

    @patch("localrank.compare.fetch")
    def test_partial_failure_and_redirect(self, fetch):
        fetch.side_effect = [
            requests.Timeout(),
            (b"test", "https://www.bakery.example/", None),
            (b"<title>Another</title>", "https://other.example/?k=secret", None),
        ]
        enrich(
            self.report,
            ["https://bad.example", "https://alias.example", "https://other.example"],
            {},
            "",
        )
        comp = self.report["comparison"]
        self.assertEqual(len(comp["skipped"]), 2)
        self.assertEqual(len(comp["peers"]), 1)
        self.assertNotIn("secret", str(comp))
        self.assertIn("Business identity", comp["strengths"])
        self.assertEqual(self.report["score"], 75)

    @patch("localrank.compare.fetch", side_effect=AssertionError)
    def test_duplicate_only(self, _fetch):
        enrich(self.report, ["http://www.bakery.example/?campaign=1"], {}, "")
        self.assertFalse(self.report["comparison"]["peers"])
        self.assertIn("Duplicate page", render(self.report))
        self.assertFalse(self.report["comparison"]["strengths"])

    def test_listing(self):
        enrich(
            self.report,
            [],
            {
                "name": "Juniper BAKERY",
                "phone": "1-503-555-0100",
                "website": "www.bakery.example/book",
            },
            "",
        )
        self.assertEqual(
            [r["status"] for r in self.report["listing"]["rows"]],
            ["Match", "Review", "Unverified", "Match"],
        )
        self.assertIn("Google listing", markdown(self.report))

    def test_untrusted_listing_text(self):
        enrich(self.report, [], {"name": "<script>bad()</script>"}, "")
        self.assertNotIn("<script>bad()", render(self.report))
        self.assertNotIn("<script>bad()", markdown(self.report))

    @patch.dict(os.environ, {"GOOGLE_PLACES_API_KEY": "test-key"})
    @patch("requests.Session.get")
    def test_places_lookup(self, get):
        get.return_value.status_code = 200
        get.return_value.json.return_value = {
            "displayName": {"text": "Juniper Bakery"},
            "websiteUri": "https://bakery.example",
            "attributions": [{"provider": "Example"}],
        }
        enrich(self.report, [], {}, "ChIJ_123")
        self.assertEqual(
            get.call_args.args[0], "https://places.googleapis.com/v1/places/ChIJ_123"
        )
        self.assertFalse(get.call_args.kwargs["allow_redirects"])
        self.assertEqual(self.report["listing"]["source"], "Google Maps")
        self.assertEqual(self.report["listing"]["credits"], ["Example"])
        self.assertNotIn("test-key", json.dumps(self.report))

    @patch.dict(os.environ, {"GOOGLE_PLACES_API_KEY": ""})
    def test_missing_key(self):
        enrich(self.report, [], {}, "ChIJ_123")
        self.assertIn("warning", self.report["listing"])
        self.assertEqual(self.report["score"], 75)

    @patch("localrank.compare.fetch")
    def test_cli(self, fetch):
        fetch.return_value = (
            (STATIC / "clover.html").read_bytes(),
            "https://clover.example",
            None,
        )
        with redirect_stdout(io.StringIO()) as out:
            main(
                [
                    "audit",
                    "--file",
                    str(BAKERY),
                    "--compare",
                    "https://clover.example",
                    "--json",
                ]
            )
        self.assertEqual(
            json.loads(out.getvalue())["comparison"]["peers"][0]["score"], 95
        )

    def test_input_limits(self):
        for sites, listing, pid in [
            (["https://example.org"] * 4, {}, ""),
            (["file:///a"], {}, ""),
            ([], {"bad": "value"}, ""),
            ([], {"phone": "abc"}, "ChIJ"),
            ([], {}, "x/abc"),
        ]:
            with self.assertRaises(ValueError):
                validate_options(sites, listing, pid)
        with self.assertRaises(ValueError):
            validate({"demo": True, "goal": "calls", "place_id": "ChIJ123"}, None)
