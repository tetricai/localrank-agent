"""CLI and Markdown renderer."""

import argparse
import html
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

import requests

from .audit import analyze
from .http import MAX_BYTES, fetch
from .review import review


def safe(value, limit=220):
    text = " ".join(value.split())
    if len(text) > limit:
        text = text[:limit] + "…"
    return re.sub(r"([\\`*_|\[\]~!#])", r"\\\1", html.escape(text, quote=False))


def markdown(report):
    biz = report["business"]
    checks = report["checks"]
    gaps = [c for c in checks if not c["passed"]]
    lines = [
        f"# Local SEO audit · {safe(biz['name'] or 'Business name unconfirmed')}",
        "",
        f"**{report['score']}/100** · {len(checks) - len(gaps)} of {len(checks)} checks passed · {safe(report['url'])}",
        "",
        "This score measures evidence on one HTML page. Search rankings and listing accuracy require separate checks.",
        "",
        "## Business details",
        "",
    ]
    for key, label in [
        ("phone", "Phone"),
        ("location", "Address or service area"),
        ("city", "Target location"),
    ]:
        lines.append(f"- **{label}** · {safe(biz[key]) or 'Unconfirmed'}")
    lines += ["", "## What to check first", ""]
    for i, c in enumerate(gaps, 1):
        lines.append(f"{i}. **{c['name']}** · {safe(c['fix'], 480)}")
    if not gaps:
        lines.append(
            "All checks passed. Verify the business details against your current listing."
        )
    lines += [
        "",
        "## Evidence",
        "",
        "Check | Points | Page evidence",
        "--- | ---: | ---",
    ]
    for c in checks:
        score = c["weight"] if c["passed"] else 0
        lines.append(
            f"{c['name']} | {score}/{c['weight']} | {safe(c['evidence']) or 'Review needed'}"
        )
    if "review" in report:
        lines += [
            "",
            "## AI copy review",
            "",
            "Verify all suggestions before publishing.",
            "",
            *["> " + safe(line, 2000) for line in report["review"].splitlines()],
        ]
    if "warning" in report:
        lines += ["", report["warning"]]
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="localrank", description="Audit local SEO signals on a single page."
    )
    sub = parser.add_subparsers(required=True)
    audit = sub.add_parser("audit", help="Inspect a website or saved HTML file")
    source = audit.add_mutually_exclusive_group(required=True)
    source.add_argument("url", nargs="?", help="Public HTTP(S) page")
    source.add_argument("--file", type=Path, help="Saved HTML for an offline audit")
    audit.add_argument("--city", default="", help="Override the target city")
    audit.add_argument("--model", help="Enable AI review via LOCALRANK_BASE_URL")
    audit.add_argument(
        "--json", action="store_true", help="Produce machine-readable JSON"
    )
    audit.add_argument("-o", "--output", type=Path, help="Create a new report file")
    audit.add_argument(
        "--proxy-dns",
        action="store_true",
        help="Allow HTTPS hostnames on a local 198.18.0.0/15 fake-DNS proxy",
    )
    args = parser.parse_args(argv)
    try:
        if args.file:
            with args.file.open("rb") as f:
                data = f.read(MAX_BYTES + 1)
            if not data.strip() or len(data) > MAX_BYTES:
                raise ValueError("Provide a nonempty HTML file up to 2 MB.")
            url, charset = args.file.name, None
        else:
            data, url, charset = fetch(args.url, args.proxy_dns)
            url = urlsplit(url)._replace(query="", fragment="").geturl()
        report = analyze(data, url, args.city, charset)
        if args.model:
            try:
                report["review"] = review(report, args.model)
            except (requests.RequestException, ValueError):
                report["warning"] = (
                    "AI review unavailable. Check the endpoint, model and credentials."
                )
                print(report["warning"], file=sys.stderr)
        report.pop("content")
        output = (
            json.dumps(report, ensure_ascii=False, indent=2) + "\n"
            if args.json
            else markdown(report)
        )
        if args.output:
            with args.output.open("x", encoding="utf-8") as out:
                out.write(output)
        else:
            sys.stdout.write(output)
    except requests.RequestException as exc:
        parser.exit(
            1,
            f"Could not fetch the page ({type(exc).__name__}). Check the URL and connection.\n",
        )
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Audit failed: {exc}\n")
    return 0
