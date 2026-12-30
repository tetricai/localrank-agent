import csv
import io
import json
import threading
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import requests

from localrank.cli import main
from localrank.leads import (
    INDUSTRIES,
    csv_text,
    discover,
    locate,
    search,
    site_url,
    validate_search,
)
from localrank.web import STATIC, LocalApp


def options(**kwargs):
    return {
        "industry": "Dentist",
        "city": "Los Angeles, CA",
        "limit": 3,
        "radius": 7,
        **kwargs,
    }


def execute(data, model=None):
    events = []
    search(data, model, False, lambda **event: events.append(event))
    return events[-1]


class LeadTests(unittest.TestCase):
    def test_validation(self):
        for changes in (
            {"limit": 11},
            {"industry": "not a category"},
            {"city": "  "},
            {"ai": True},
            {"radius": False},
            {"endpoint": "test"},
        ):
            with self.assertRaises(ValueError):
                validate_search(options(**changes), None)
        self.assertEqual(len(INDUSTRIES), 20)

    def test_site_urls(self):
        self.assertEqual(site_url("example.org/a?key=hidden"), "https://example.org/a")
        for raw in (
            "javascript:alert(1)",
            "file:///test",
            "https://user:pass@example.org",
            "https://example.org:8000",
            "http://[",
        ):
            self.assertIsNone(site_url(raw))

    @patch("localrank.leads.lookup")
    def test_resolve(self, lookup):
        lookup.return_value = {
            "features": [
                {"properties": {"type": "house"}},
                {
                    "properties": {
                        "type": "city",
                        "name": "Portland",
                        "state": "Oregon",
                    },
                    "geometry": {"coordinates": [-122.6, 45.5]},
                },
            ]
        }
        self.assertEqual(
            locate("Portland, OR"), ("Portland", "Portland, Oregon", 45.5, -122.6)
        )

    @patch("localrank.leads.lookup")
    def test_discovery_deduplicates(self, lookup):
        lookup.return_value = {
            "elements": [
                {
                    "type": "node",
                    "id": i,
                    "tags": {"name": f"Shop {i}", "contact:website": site},
                }
                for i, site in enumerate(
                    [
                        "https://a.example",
                        "https://www.a.example/branch",
                        "https://b.example",
                        "instagram.com/abc",
                    ]
                )
            ]
        }
        rows = discover("Dentist", 1, 2, 7, 3)
        self.assertEqual([r["name"] for r in rows], ["Shop 0", "Shop 2"])
        self.assertIn("7000", lookup.call_args.args[1]["data"])
        self.assertIn('"amenity"="dentist"', lookup.call_args.args[1]["data"])

    @patch("requests.Session.send", side_effect=AssertionError)
    def test_demo(self, _send):
        result = execute(options(demo=True))
        self.assertEqual([r["opportunity"] for r in result["rows"]], [30, 25, 5])
        self.assertIn("different digits", result["rows"][1]["draft"])
        self.assertEqual(len({r["draft"] for r in result["rows"]}), 3)

    @patch("localrank.leads.ranked_ids", side_effect=ValueError)
    def test_invalid_ai_falls_back(self, _model):
        result = execute(options(demo=True, ai=True), "model")
        self.assertTrue(all("unavailable" in r["selection"] for r in result["rows"]))

    @patch("localrank.leads.fetch")
    @patch("localrank.leads.discover")
    @patch(
        "localrank.leads.locate", return_value=("Portland", "Portland, OR", 45, -122)
    )
    def test_failures_do_not_inflate_score(self, _locate, discovery, fetch):
        discovery.return_value = [
            {"name": name, "website": "https://example.org"}
            for name in ("Timeout", "Block", "Bakery")
        ]
        fetch.side_effect = [
            requests.Timeout(),
            (
                b"<title>Just a moment</title><p>We are checking your browser</p>",
                "https://example.org",
                None,
            ),
            ((STATIC / "bakery.html").read_bytes(), "https://example.org", None),
        ]
        rows = execute(options())["rows"]
        self.assertEqual([r["score"] for r in rows], [75, None, None])
        self.assertNotIn("draft", rows[1])
        self.assertNotIn("draft", rows[2])

    @patch("localrank.leads.lookup", side_effect=requests.Timeout())
    def test_directory_failure(self, _mock):
        self.assertIn("error", execute(options()))

    def test_csv_and_cli(self):
        text = csv_text([{"name": " =BAD()", "draft": 'Line one, "quoted"\nLine two'}])
        row = next(csv.DictReader(io.StringIO(text)))
        self.assertEqual(row["name"], "' =BAD()")
        self.assertEqual(row["draft"], 'Line one, "quoted"\nLine two')
        with redirect_stdout(io.StringIO()) as out:
            main(["leads", "--demo"])
        self.assertEqual(len(list(csv.DictReader(io.StringIO(out.getvalue())))), 3)

    def test_web_search_and_origin(self):
        with LocalApp(0) as app, requests.Session() as session:
            session.trust_env = False
            url = f"http://127.0.0.1:{app.server_port}"
            thread = threading.Thread(target=app.serve_forever, daemon=True)
            thread.start()
            try:
                for path in ("/leads", "/leads.js", "/leads.css", "/industries"):
                    self.assertEqual(
                        session.get(url + path, timeout=3).status_code, 200
                    )
                self.assertEqual(
                    session.post(
                        url + "/leads", json=options(demo=True), timeout=4
                    ).status_code,
                    403,
                )
                result = session.post(
                    url + "/leads",
                    json=options(demo=True),
                    headers={"Origin": url},
                    timeout=4,
                )
                self.assertEqual(
                    len(json.loads(result.text.splitlines()[-1])["rows"]), 3
                )
            finally:
                app.shutdown()
                thread.join()
