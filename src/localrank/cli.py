"""CLI and Markdown renderer."""

import argparse
import html
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

import requests

from .agent import GOALS, plan
from .audit import analyze
from .compare import enrich
from .http import MAX_BYTES, fetch
from .leads import INDUSTRIES, csv_text, search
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
    if "plan" in report:
        work = report["plan"]
        lines += ["", f"## Action plan · {work['goal']} ({work['planner']})", ""]
        for i, task in enumerate(work["tasks"], 1):
            lines.extend(
                [
                    f"{i}. **{task['check']}** · {safe(task['action'], 480)}",
                    f"   - Verify · {safe(task['verify'])}",
                ]
            )
            if "draft" in task:
                lines.append(f"   - AI draft for review · {safe(task['draft'], 600)}")
        if not work["tasks"]:
            lines.append("No failed checks to schedule.")
        if "warning" in work:
            lines.extend(["", work["warning"]])
        lines += ["", "## Other findings", ""]
        names = {t["check"] for t in work["tasks"]}
        gaps = [c for c in gaps if c["name"] not in names]
        if not gaps:
            lines.append("No other failed checks.")
    else:
        lines += ["", "## What to check first", ""]
    for i, c in enumerate(gaps, 1):
        lines.append(f"{i}. **{c['name']}** · {safe(c['fix'], 480)}")
    if not gaps and "plan" not in report:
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
    if "comparison" in report:
        comp = report["comparison"]
        lines += ["", "## Competitor comparison", ""]
        if comp["demo"]:
            lines.append("Fictional sample businesses.")
        for peer in comp["peers"]:
            lines.append(
                f"- **{safe(peer['name'])}** · {peer['score']}/100 ({peer['delta']:+d} vs your page) · {safe(peer['url'])}"
            )
        for gap in comp["gaps"]:
            lines.append(
                f"- {gap['check']} · {gap['peers']} of {len(comp['peers'])} competitors passed. {safe(gap['fix'])}"
            )
        if comp["strengths"]:
            lines.append("- Only your page passed · " + ", ".join(comp["strengths"]))
        for skip in comp["skipped"]:
            lines.append(f"- Skipped {safe(skip['url'])} · {skip['reason']}")
    if "listing" in report:
        listing = report["listing"]
        lines += ["", "## Google listing · " + listing["source"], ""]
        if "warning" in listing:
            lines.append(listing["warning"])
        for row in listing["rows"]:
            lines.append(
                f"- **{row['field']}** · {row['status']} · Website {safe(row['site']) or '—'} · Listing {safe(row['listing']) or '—'}"
            )
        lines.extend(safe(credit) for credit in listing.get("credits", []))
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="localrank", description="Audit local SEO signals on a single page."
    )
    sub = parser.add_subparsers(required=True, dest="command")
    leads = sub.add_parser(
        "leads", help="Find local businesses and export a CSV of draft outreach"
    )
    leads.add_argument("--industry", choices=INDUSTRIES, default="Dentist")
    leads.add_argument("--city", help="City and region")
    leads.add_argument(
        "--radius", type=int, choices=(3, 7, 15), default=7, help="Radius in km"
    )
    leads.add_argument("--limit", type=int, choices=(3, 5, 10), default=3)
    leads.add_argument(
        "--demo", action="store_true", help="Use three fictional Portland bakeries"
    )
    leads.add_argument("--model", help="Use a model to prioritize findings")
    leads.add_argument("--proxy-dns", action="store_true")
    leads.add_argument("-o", "--output", type=Path, help="Write a new UTF-8 CSV")
    web = sub.add_parser("serve", help="Start a local web app on 127.0.0.1")
    web.add_argument("--port", type=int, default=8765)
    web.add_argument("--model", help="Enable an optional model, including mlx:REPO")
    web.add_argument(
        "--proxy-dns",
        action="store_true",
        help="Allow HTTPS sites on a local fake-DNS proxy",
    )
    audit = sub.add_parser("audit", help="Inspect a website or saved HTML file")
    source = audit.add_mutually_exclusive_group(required=True)
    source.add_argument("url", nargs="?", help="Public HTTP(S) page")
    source.add_argument("--file", type=Path, help="Saved HTML for an offline audit")
    audit.add_argument("--city", default="", help="Override the target city")
    audit.add_argument(
        "--model", help="Use a Chat Completions model or mlx:REPO for local inference"
    )
    audit.add_argument(
        "--plan",
        action="store_true",
        help="Prioritize up to three tasks for the selected goal",
    )
    audit.add_argument(
        "--goal", choices=GOALS, help="Select a goal and enable planning"
    )
    formats = audit.add_mutually_exclusive_group()
    formats.add_argument(
        "--html",
        action="store_true",
        help="Build an interactive offline report with a plan",
    )
    formats.add_argument(
        "--json", action="store_true", help="Produce machine-readable JSON"
    )
    audit.add_argument("-o", "--output", type=Path, help="Create a new report file")
    audit.add_argument(
        "--proxy-dns",
        action="store_true",
        help="Allow HTTPS hostnames on a local 198.18.0.0/15 fake-DNS proxy",
    )
    audit.add_argument(
        "--compare",
        action="append",
        default=[],
        metavar="URL",
        help="Compare another site (up to three)",
    )
    listing = audit.add_mutually_exclusive_group()
    listing.add_argument(
        "--listing", type=Path, help="Google listing fields in a JSON file"
    )
    listing.add_argument(
        "--place-id",
        default="",
        help="Explicit Google Places lookup with a server API key",
    )
    args = parser.parse_args(argv)
    if args.command == "serve":
        from .web import serve

        if not 1 <= args.port <= 65535:
            parser.error("Choose a port from 1 to 65535.")
        try:
            serve(args.port, args.model, args.proxy_dns)
        except OSError as exc:
            parser.exit(1, f"Cannot start the web app: {exc}\n")
        return 0
    if args.output and args.output.exists():
        parser.exit(1, "Output file already exists. Choose a new path.\n")
    try:
        if args.command == "leads":
            if not args.demo and not args.city:
                parser.error("Provide --city or --demo.")
            result = {}

            def collect(**event):
                if event.get("error"):
                    raise ValueError(event["error"])
                if event["stage"] == "done":
                    result.update(event)

            search(
                {
                    "city": args.city or "Portland",
                    "industry": args.industry,
                    "limit": args.limit,
                    "radius": args.radius,
                    "demo": args.demo,
                    "ai": bool(args.model),
                },
                args.model,
                args.proxy_dns,
                collect,
            )
            if not result["rows"]:
                print(
                    "No results. Try a wider radius or another city.", file=sys.stderr
                )
            if args.output:
                with args.output.open(
                    "x", encoding="utf-8-sig", newline=""
                ) as output_file:
                    output_file.write(csv_text(result["rows"]))
            else:
                sys.stdout.write(csv_text(result["rows"]))
            return 0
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
        listing_data = (
            json.loads(args.listing.read_text(encoding="utf-8")) if args.listing else {}
        )
        enrich(report, args.compare, listing_data, args.place_id, args.proxy_dns)
        if args.plan or args.goal or args.html:
            report["plan"] = plan(report, args.goal or "calls", args.model)
            if "warning" in report["plan"]:
                print(report["plan"]["warning"], file=sys.stderr)
        elif args.model:
            try:
                report["review"] = review(report, args.model)
            except (requests.RequestException, ValueError):
                report["warning"] = (
                    "AI review unavailable. Check the endpoint, model and credentials."
                )
                print(report["warning"], file=sys.stderr)
        report.pop("content")
        if args.html:
            from .dashboard import render

            output = render(report)
        elif args.json:
            output = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        else:
            output = markdown(report)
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
