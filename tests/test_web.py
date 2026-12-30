import json
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import requests

from localrank.web import STATIC, LocalApp


class WebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = LocalApp(0)
        cls.url = f"http://127.0.0.1:{cls.server.server_port}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.client = requests.Session()
        cls.client.trust_env = False

    @classmethod
    def tearDownClass(cls):
        cls.client.close()
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def post(self, data, origin=None):
        return self.client.post(
            self.url + "/audit",
            headers={"Origin": origin or self.url},
            json=data,
            timeout=5,
        )

    def test_assets(self):
        for route in ("/", "/app.css", "/app.js", "/map.svg", "/config"):
            res = self.client.get(self.url + route, timeout=3)
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.headers["Cache-Control"], "no-store")
        self.assertEqual(res.json(), {"mode": "off"})
        self.assertEqual(
            self.client.get(self.url + "/pyproject.toml", timeout=3).status_code, 404
        )
        self.assertEqual(
            (STATIC / "bakery.html").read_bytes(),
            (Path(__file__).resolve().parents[1] / "examples/bakery.html").read_bytes(),
        )

    @patch("localrank.web.fetch", side_effect=AssertionError)
    def test_sample_stream(self, _fetch):
        response = self.post({"demo": True, "goal": "calls"})
        events = [json.loads(line) for line in response.iter_lines()]
        self.assertEqual(
            [event["stage"] for event in events],
            ["fetch", "audit", "plan", "report", "done"],
        )
        result = events[-1]
        self.assertEqual(result["report"]["score"], 75)
        self.assertIn("Juniper Bakery", result["html"])
        self.assertIn("75/100", result["markdown"])
        self.assertNotIn("content", result["report"])

    @patch("localrank.web.fetch")
    def test_url_and_city(self, fetch):
        url = "https://example.org/path?query=hidden"
        fetch.return_value = (b"<h1>Repair in Boston</h1>", url, None)
        response = self.post({"url": url, "goal": "visits", "city": "Boston"})
        report = json.loads(response.text.splitlines()[-1])["report"]
        self.assertEqual(report["url"], "https://example.org/path")
        self.assertEqual(report["business"]["city"], "Boston")
        self.assertEqual(report["plan"]["goal"], "visits")
        fetch.assert_called_once_with(url, False)

    def test_reject_untrusted_origin_and_host(self):
        self.assertEqual(
            self.post(
                {"demo": True, "goal": "calls"}, "https://example.org"
            ).status_code,
            403,
        )
        status = self.client.get(
            self.url + "/", headers={"Host": "example.org"}, timeout=3
        ).status_code
        self.assertEqual(status, 403)

    def test_validation(self):
        for data in [
            {"demo": 1},
            {"goal": "unknown"},
            {"city": "x" * 101},
            {"url": "file:///private"},
            {"ai": True},
            {"model": "test"},
            {"file": "test"},
        ]:
            request = {"goal": "calls", "demo": True, **data}
            if "url" in data:
                request["demo"] = False
            with self.subTest(data=data):
                self.assertEqual(self.post(request).status_code, 400)

    def test_busy(self):
        with self.server.busy:
            self.assertEqual(
                self.post({"goal": "calls", "demo": True}).status_code, 409
            )

    def test_private_url_error_then_retry(self):
        res = self.post({"goal": "calls", "url": "http://127.0.0.1/"})
        self.assertIn("error", json.loads(res.text.splitlines()[-1]))
        self.assertEqual(self.post({"goal": "calls", "demo": True}).status_code, 200)
