import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import requests

from localrank.audit import analyze
from localrank.cli import main, markdown
from localrank.http import fetch, validate_url
from localrank.review import review

DEMO = Path(__file__).resolve().parents[1] / "examples" / "bakery.html"
PAGE = DEMO.read_bytes()


class AuditTests(unittest.TestCase):
    def test_demo(self):
        report = analyze(PAGE, DEMO.name)
        self.assertEqual(sum(c["weight"] for c in report["checks"]), 100)
        self.assertEqual(report["score"], 75)
        self.assertEqual(report["business"]["city"], "Portland")
        self.assertEqual(report["business"]["name"], "Juniper Bakery")
        self.assertEqual(
            markdown(report), DEMO.with_name("report.md").read_text(encoding="utf-8")
        )

    def test_repaired(self):
        data = PAGE.replace(b"50109", b"50100").replace(
            b"</head>",
            b'<meta name="description" content="Sourdough in Portland"><link rel="canonical" href="/"></head>',
        )
        self.assertEqual(analyze(data, "https://example.org")["score"], 100)

    def test_noindex_and_city_override(self):
        data = PAGE.replace(
            b"</head>", b'<meta name="robots" content="NOINDEX,follow"></head>'
        )
        self.assertEqual(analyze(data, "demo", "Seattle")["score"], 50)

    def test_malformed_json_and_escaping(self):
        data = b'<script type="application/ld+json">{bad</script><h1>A | ![B](x) &lt;b&gt;</h1>'
        md = markdown(analyze(data, "demo"))
        self.assertIn(r"A \| \!\[B\](x) &lt;b&gt;", md)

    def test_area_and_types(self):
        data = b'<script type="application/ld+json">[{"@type":["Organization","https://schema.org/Plumber"],"areaServed":{"name":"Tampa"}}]</script><p>Tampa</p>'
        report = analyze(data, "demo")
        self.assertEqual(report["business"]["location"], "Tampa")
        self.assertEqual(report["score"], 50)

    def test_private_urls(self):
        for url in (
            "http://127.0.0.1/",
            "http://[::1]/",
            "file:///tmp/site",
            "http://user:pass@example.org",
            "http://10.0.0.1",
            "https://198.18.1.1/",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                validate_url(url, True)

    @patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("198.18.1.1", 0))])
    def test_proxy_opt_in(self, _dns):
        with self.assertRaises(ValueError):
            validate_url("https://example.org")
        validate_url("https://example.org", True)

    @patch("requests.Session.send")
    def test_redirect_validation(self, send):
        response = send.return_value.__enter__.return_value
        response.is_redirect = True
        response.headers = {"Location": "http://127.0.0.1/"}
        response.url = "https://example.org"
        with (
            patch(
                "socket.getaddrinfo",
                side_effect=[
                    [(2, 1, 6, "", ("1.1.1.1", 0))],
                    [(2, 1, 6, "", ("127.0.0.1", 0))],
                ],
            ),
            self.assertRaises(ValueError),
        ):
            fetch(response.url)
        self.assertEqual(send.call_count, 1)

    @patch("requests.Session.post")
    @patch.dict(
        os.environ,
        {
            "LOCALRANK_BASE_URL": "http://localhost:11434/v1",
            "LOCALRANK_API_KEY": "dummy",
        },
    )
    def test_review(self, post):
        post.return_value.status_code = 200
        post.return_value.json.return_value = {
            "choices": [{"message": {"content": "Try a pickup CTA."}}]
        }
        self.assertEqual(review(analyze(PAGE, "demo"), "test"), "Try a pickup CTA.")
        self.assertNotIn("application/ld+json", str(post.call_args.kwargs["json"]))
        self.assertFalse(post.call_args.kwargs["allow_redirects"])

    @patch("localrank.cli.review", side_effect=requests.Timeout)
    def test_model_outage(self, _review):
        with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()):
            main(["audit", "--file", str(DEMO), "--model", "test", "--json"])
        result = json.loads(out.getvalue())
        self.assertIn("warning", result)
        self.assertEqual(result["score"], 75)
        self.assertNotIn("content", result)

    @patch("requests.Session.send", side_effect=AssertionError)
    def test_offline_and_no_overwrite(self, _send):
        with tempfile.TemporaryDirectory() as root:
            args = ["audit", "--file", str(DEMO), "-o", root + "/report.md"]
            self.assertEqual(main(args), 0)
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                main(args)
