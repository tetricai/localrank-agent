"""Website benchmarks and optional public listing consistency checks."""

import os
import re
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

import requests

from .audit import analyze, digits
from .http import fetch

STATIC = Path(__file__).with_name("static")
FIELDS = {
    "name": "Business name",
    "phone": "Phone",
    "address": "Address or area",
    "website": "Website host",
}
DEMO_LISTING = {
    "name": "Juniper Bakery",
    "phone": "+1 503 555 0109",
    "address": "12 Example Street, Portland, OR",
}
DEMO_SITES = ("clover.html", "rye.html")


def page_url(url):
    return urlsplit(url)._replace(query="", fragment="").geturl()


def identity(url):
    parts = urlsplit(url)
    return (
        (parts.hostname or "").removeprefix("www.").rstrip("."),
        parts.path.rstrip("/"),
    )


def validate_options(sites, listing, place_id):
    if not isinstance(sites, list) or len(sites) > 3:
        raise ValueError("Use up to three comparison pages.")
    for site in sites:
        if not isinstance(site, str) or len(site) > 2048:
            raise ValueError("Invalid comparison URL.")
        parts = urlsplit(site)
        if (
            not parts.hostname
            or parts.scheme not in ("http", "https")
            or parts.username is not None
        ):
            raise ValueError("Provide public HTTP(S) comparison URLs.")
    if (
        not isinstance(listing, dict)
        or set(listing) - set(FIELDS)
        or any(not isinstance(v, str) or len(v) > 500 for v in listing.values())
    ):
        raise ValueError("Invalid listing fields.")
    if not isinstance(place_id, str) or (
        place_id and (listing or not re.fullmatch(r"[a-zA-Z0-9_-]{1,255}", place_id))
    ):
        raise ValueError("Use either a Google Place ID or manually entered details.")


def google_place(place_id):
    key = os.getenv("GOOGLE_PLACES_API_KEY")
    if not key:
        raise ValueError("Google Places is not configured.")
    with requests.Session() as session:
        session.trust_env = False
        response = session.get(
            "https://places.googleapis.com/v1/places/" + place_id,
            headers={
                "X-Goog-Api-Key": key,
                "X-Goog-FieldMask": "displayName,internationalPhoneNumber,formattedAddress,websiteUri,attributions",
            },
            timeout=(5, 12),
            allow_redirects=False,
        )
        if response.status_code != 200:
            raise ValueError("Place lookup failed.")
        record = response.json()
    fields = {
        "name": record.get("displayName", {}).get("text", ""),
        "phone": record.get("internationalPhoneNumber", ""),
        "address": record.get("formattedAddress", ""),
        "website": record.get("websiteUri", ""),
    }
    if not any(fields.values()) or any(not isinstance(v, str) for v in fields.values()):
        raise ValueError("Invalid listing.")
    credits = [
        str(item["provider"])
        for item in record.get("attributions", [])
        if item.get("provider")
    ]
    return fields, credits


def normalized(key, text):
    text = unicodedata.normalize("NFKC", text).casefold().strip()
    if key == "phone":
        return digits(text) if 7 <= len(digits(text)) <= 15 else ""
    if key == "website":
        try:
            return identity(text if "://" in text else "https://" + text)[0]
        except ValueError:
            return ""
    return " ".join(re.findall(r"[^\W_]+", text))


def listing_report(report, fields, source):
    business = report["business"]
    site = {
        "name": business["name"],
        "phone": business["phone"],
        "address": business["location"],
        "website": report["url"] if urlsplit(report["url"]).hostname else "",
    }
    rows = []
    for key, label in FIELDS.items():
        original = fields.get(key, "").strip()
        a, b = normalized(key, site[key]), normalized(key, original)
        if not a or not b:
            status = "Unverified"
        elif key == "phone" and not next(
            c["passed"] for c in report["checks"] if c["name"] == "Business phone"
        ):
            status = "Review"
        else:
            status = "Match" if a == b else "Review"
        rows.append(
            {"field": label, "site": site[key], "listing": original, "status": status}
        )
    return {"source": source, "rows": rows}


def benchmarks(report, sites, proxy_dns=False, demo=False, progress=None):
    seen = {identity(report["url"])}
    peers = []
    errors = []
    city = report["business"]["city"]
    for i, url in enumerate(sites, 1):
        if progress:
            progress(i, len(sites))
        try:
            if identity(url) in seen:
                errors.append({"url": page_url(url), "reason": "Duplicate page"})
                continue
            if demo:
                data, final, charset = (STATIC / url).read_bytes(), url, None
            else:
                data, final, charset = fetch(url, proxy_dns)
            if identity(final) in seen:
                errors.append(
                    {"url": page_url(url), "reason": "Same destination after redirect"}
                )
                continue
            other = analyze(data, page_url(final), city, charset)
            seen.update((identity(url), identity(final)))
            peers.append(
                {
                    "name": other["business"]["name"]
                    or urlsplit(final).hostname
                    or final,
                    "url": other["url"],
                    "score": other["score"],
                    "city": other["business"]["city"],
                    "delta": other["score"] - report["score"],
                    "checks": {c["name"]: c["passed"] for c in other["checks"]},
                }
            )
        except (OSError, requests.RequestException, ValueError, RecursionError):
            errors.append(
                {"url": page_url(url), "reason": "Page unavailable or unsupported"}
            )
    gaps = []
    strengths = []
    for c in report["checks"]:
        n = sum(peer["checks"][c["name"]] for peer in peers)
        if not c["passed"] and n:
            gaps.append(
                {"check": c["name"], "peers": n, "points": c["weight"], "fix": c["fix"]}
            )
        if c["passed"] and peers and n == 0:
            strengths.append(c["name"])
    gaps.sort(key=lambda row: (-row["peers"], -row["points"]))
    return {
        "peers": peers,
        "skipped": errors,
        "gaps": gaps,
        "strengths": strengths,
        "demo": demo,
    }


def enrich(
    report, sites, listing, place_id, proxy_dns=False, *, demo=False, progress=None
):
    validate_options(sites, listing, place_id)
    if demo:
        sites, listing, place_id = DEMO_SITES, DEMO_LISTING, ""
    if sites:
        report["comparison"] = benchmarks(report, sites, proxy_dns, demo, progress)
    if listing:
        report["listing"] = listing_report(
            report, listing, "Fictional sample" if demo else "Manual entry"
        )
    elif place_id:
        try:
            fields, credits = google_place(place_id)
            report["listing"] = listing_report(report, fields, "Google Maps")
            report["listing"]["credits"] = credits
        except (requests.RequestException, ValueError, AttributeError, TypeError):
            report["listing"] = {
                "source": "Google Maps",
                "rows": [],
                "warning": "Lookup unavailable. Check the server key, Place ID and Places API access, or enter the details manually.",
            }
