"""Local-only web UI with per-request streaming progress and no audit storage."""

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import requests

from .agent import GOALS, plan
from .audit import analyze
from .cli import markdown
from .compare import enrich, validate_options
from .dashboard import render
from .http import fetch
from .leads import INDUSTRIES, search, validate_search

STATIC = Path(__file__).with_name("static")
FILES = {
    "/leads": ("leads.html", "text/html"),
    "/leads.css": ("leads.css", "text/css"),
    "/leads.js": ("leads.js", "text/javascript"),
    "/": ("index.html", "text/html"),
    "/app.css": ("app.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
    "/map.svg": ("map.svg", "image/svg+xml"),
}
LIMIT = 32768


def validate(data, model):
    if not isinstance(data, dict) or set(data) - {
        "url",
        "city",
        "goal",
        "demo",
        "ai",
        "sites",
        "listing",
        "place_id",
        "sample_compare",
    }:
        raise ValueError
    if not isinstance(data.get("demo", False), bool) or not isinstance(
        data.get("ai", False), bool
    ):
        raise TypeError
    validate_options(
        data.get("sites", []), data.get("listing", {}), data.get("place_id", "")
    )
    if not isinstance(data.get("sample_compare", False), bool) or (
        data.get("sample_compare") and not data.get("demo")
    ):
        raise ValueError
    if data.get("demo") and (
        data.get("place_id") or data.get("listing") or data.get("sites")
    ):
        raise ValueError
    if data.get("ai") and not model:
        raise ValueError
    if not isinstance(data.get("goal"), str) or data["goal"] not in GOALS:
        raise ValueError
    city = data.get("city", "")
    url = data.get("url", "")
    if (
        not isinstance(city, str)
        or len(city) > 100
        or not isinstance(url, str)
        or len(url) > 2048
    ):
        raise ValueError
    if not data.get("demo"):
        parts = urlsplit(url)
        if (
            not parts.hostname
            or parts.scheme not in ("http", "https")
            or parts.username is not None
        ):
            raise ValueError


def run(data, model, proxy_dns, emit):
    emit(stage="fetch")
    if data.get("demo"):
        raw, url, charset = (STATIC / "bakery.html").read_bytes(), "bakery.html", None
    else:
        raw, url, charset = fetch(data["url"], proxy_dns)
        url = urlsplit(url)._replace(query="", fragment="").geturl()
    emit(stage="audit")
    report = analyze(
        raw, url, "" if data.get("demo") else data.get("city", ""), charset
    )
    enrich(
        report,
        data.get("sites", []),
        data.get("listing", {}),
        data.get("place_id", ""),
        proxy_dns,
        demo=data.get("sample_compare", False),
        progress=lambda index, total: emit(stage="compare", index=index, total=total),
    )
    emit(stage="plan", count=len(report["checks"]), score=report["score"])
    report["plan"] = plan(report, data["goal"], model if data.get("ai") else None)
    report.pop("content")
    emit(
        stage="report",
        tasks=len(report["plan"]["tasks"]),
        planner=report["plan"]["planner"],
    )
    emit(stage="done", report=report, html=render(report), markdown=markdown(report))


class LocalApp(ThreadingHTTPServer):
    def __init__(self, port=8765, model=None, proxy_dns=False):
        super().__init__(("127.0.0.1", port), Handler)
        self.model = model
        self.proxy_dns = proxy_dns
        self.busy = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        # Keep submitted addresses and query parameters out of logs.
        pass

    def local(self):
        port = self.server.server_port
        return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def headers_for(self, mime, length=None):
        self.send_response(200)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; frame-src 'self' blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
        )
        if length is not None:
            self.send_header("Content-Length", str(length))
        self.end_headers()

    def do_GET(self):
        if not self.local():
            return self.send_error(403)
        if self.path == "/config":
            model = self.server.model
            mode = (
                "local"
                if model and model.startswith("mlx:")
                else "endpoint"
                if model
                else "off"
            )
            config = {"mode": mode}
            if os.getenv("GOOGLE_PLACES_API_KEY"):
                config["places"] = True
            content = json.dumps(config).encode()
            mime = "application/json"
        elif self.path == "/industries":
            content = json.dumps(list(INDUSTRIES)).encode()
            mime = "application/json"
        elif self.path in FILES:
            path, mime = FILES[self.path]
            content = (STATIC / path).read_bytes()
        else:
            return self.send_error(404)
        self.headers_for(mime, len(content))
        self.wfile.write(content)

    def emit(self, **event):
        self.wfile.write((json.dumps(event, ensure_ascii=True) + "\n").encode())
        self.wfile.flush()

    def do_POST(self):
        if self.path not in ("/audit", "/leads"):
            return self.send_error(404)
        if (
            not self.local()
            or self.headers.get("Origin") != "http://" + self.headers["Host"]
        ):
            return self.send_error(403)
        if self.headers.get_content_type() != "application/json" or self.headers.get(
            "Transfer-Encoding"
        ):
            return self.send_error(415)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= LIMIT:
                return self.send_error(413)
            self.connection.settimeout(10)
            data = json.loads(self.rfile.read(size))
            if self.path == "/leads":
                validate_search(data, self.server.model)
            else:
                validate(data, self.server.model)
        except (TypeError, ValueError, RecursionError, TimeoutError):
            return self.send_error(400)
        if not self.server.busy.acquire(blocking=False):
            return self.send_error(409)
        try:
            self.headers_for("application/x-ndjson")
            try:
                operation = search if self.path == "/leads" else run
                operation(data, self.server.model, self.server.proxy_dns, self.emit)
            except requests.HTTPError as exc:
                self.emit(
                    error=f"The website returned HTTP {exc.response.status_code}. Check the address or try another public page."
                )
            except (requests.RequestException, OSError):
                self.emit(
                    error="Could not reach this page. Check the address, network and HTTPS connection."
                )
            except ValueError:
                self.emit(
                    error="Use a public HTML page under 2 MB on port 80 or 443. Private addresses and unsupported redirects are blocked."
                )
            except (RuntimeError, TypeError, LookupError, RecursionError):
                self.emit(
                    error="The audit could not finish. Try the sample or switch off AI planning."
                )
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass
        finally:
            self.server.busy.release()


def serve(port, model, proxy_dns):
    with LocalApp(port, model, proxy_dns) as server:
        print(
            f"LocalRank Agent is running at http://127.0.0.1:{server.server_port}",
            flush=True,
        )
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
