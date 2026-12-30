"""Discover a small set of local businesses and prepare reviewable outreach drafts."""

import csv
import io
import math
import os
from pathlib import Path
from urllib.parse import urlsplit

import requests

from .agent import MODEL_ERRORS, ranked_ids
from .audit import analyze, clean
from .compare import page_url
from .http import fetch

INDUSTRIES = {
    "Dentist": "amenity=dentist",
    "Bakery": "shop=bakery",
    "Cafe": "amenity=cafe",
    "Restaurant": "amenity=restaurant",
    "Hotel": "tourism=hotel",
    "Hair salon": "shop=hairdresser",
    "Beauty salon": "shop=beauty",
    "Gym": "leisure=fitness_centre",
    "Veterinarian": "amenity=veterinary",
    "Florist": "shop=florist",
    "Auto repair": "shop=car_repair",
    "Pharmacy": "amenity=pharmacy",
    "Law firm": "office=lawyer",
    "Real estate": "office=estate_agent",
    "Plumber": "craft=plumber",
    "Electrician": "craft=electrician",
    "Optician": "shop=optician",
    "Clinic": "amenity=clinic",
    "Physiotherapy": "healthcare=physiotherapist",
    "Bicycle shop": "shop=bicycle",
}
SAMPLES = [
    ("Juniper Bakery", "bakery"),
    ("Oak & Rye", "rye"),
    ("Clover Bakehouse", "clover"),
]
CREDIT = "© OpenStreetMap contributors · ODbL · https://www.openstreetmap.org/copyright"
AGENT = "LocalRankAgent/0.5 (https://github.com/tetricai/localrank-agent)"
COLUMNS = (
    "name",
    "industry",
    "location",
    "website",
    "score",
    "opportunity",
    "focus",
    "finding",
    "next_step",
    "subject",
    "draft",
    "selection",
    "status",
    "source",
    "attribution",
)

# Only a validated finding can reach the email. Raw page text and model prose stay out.
OBSERVATIONS = {
    "Business phone": "I couldn’t find a click-to-call link or a structured phone number in the page HTML.",
    "Mobile viewport": "I couldn’t find a device-width viewport setting in the page HTML.",
    "Address or service area": "I couldn’t identify an address or service area in the page’s business markup or address element.",
    "Local relevance": "I couldn’t find the exact city name in the page title, main heading or text I could read.",
    "Business identity": "I couldn’t find a business name in the structured data or site-name tag I checked.",
    "Local business markup": "I couldn’t identify a local business type in the page’s JSON-LD.",
    "Indexing directive": "I found a search indexing restriction in the page’s meta tags. It may be intentional.",
    "Canonical link": "I couldn’t find a usable canonical link in the page HTML.",
    "Search snippet": "I couldn’t find a meta description in the page HTML.",
    "Main heading": "The page HTML didn’t have a single, nonempty H1 heading.",
    "Page title": "I couldn’t find a page title in the HTML.",
}


def validate_search(data, model):
    if not isinstance(data, dict) or set(data) - {
        "industry",
        "city",
        "limit",
        "radius",
        "demo",
        "ai",
    }:
        raise ValueError("Check the search fields.")
    if not isinstance(data.get("industry"), str) or data["industry"] not in INDUSTRIES:
        raise ValueError("Choose an industry from the list.")
    if (
        not isinstance(data.get("city"), str)
        or not 1 <= len(data["city"].strip()) <= 100
    ):
        raise ValueError("Provide a city and optional state or country.")
    for key, values in (("limit", (3, 5, 10)), ("radius", (3, 7, 15))):
        if type(data.get(key)) is not int or data[key] not in values:
            raise ValueError("Choose a supported radius and result limit.")
    if any(type(data.get(key, False)) is not bool for key in ("demo", "ai")) or (
        data.get("ai") and not model
    ):
        raise ValueError("Invalid model or demo setting.")


def lookup(url, params):
    with requests.Session() as session:
        session.trust_env = False
        r = session.get(
            url,
            params=params,
            headers={"User-Agent": AGENT},
            timeout=(5, 26),
            allow_redirects=False,
        )
        if r.status_code != 200:
            raise ValueError("Directory request failed.")
        result = r.json()
        if not isinstance(result, dict):
            raise TypeError("Unexpected response.")
        return result


def locate(city):
    data = lookup(
        "https://photon.komoot.io/api/", {"q": city, "limit": 5, "lang": "en"}
    )
    for candidate in data.get("features", []):
        props = candidate["properties"]
        if props.get("type") not in (
            "city",
            "town",
            "village",
            "locality",
            "district",
        ) or not props.get("name"):
            continue
        lon, lat = map(float, candidate["geometry"]["coordinates"])
        if (
            not math.isfinite(lat)
            or not math.isfinite(lon)
            or not (-90 <= lat <= 90 and -180 <= lon <= 180)
        ):
            continue
        name = props["name"]
        label = ", ".join(
            dict.fromkeys(
                filter(None, [name, props.get("state"), props.get("country")])
            )
        )
        return name, label, lat, lon
    return None


def site_url(raw):
    raw = clean(raw)
    if not raw or len(raw) > 2048 or any(c in raw for c in (" ", "\\", ";")):
        return None
    if "://" not in raw:
        raw = "https://" + raw
    try:
        parts = urlsplit(raw)
        if (
            parts.scheme not in ("https", "http")
            or not parts.hostname
            or "." not in parts.hostname
            or parts.username is not None
            or parts.port not in (None, 80, 443)
        ):
            return None
    except ValueError:
        return None
    return page_url(raw)


def discover(industry, lat, lon, radius, limit):
    key, value = INDUSTRIES[industry].split("=")
    query = (
        f"[out:json][timeout:18];nwr(around:{radius * 1000},{lat:.5f},{lon:.5f})"
        f'["{key}"="{value}"]["name"][~"^(contact:)?website$"~"."];out tags {limit * 4};'
    )
    endpoint = os.getenv(
        "LOCALRANK_OVERPASS_URL", "https://overpass-api.de/api/interpreter"
    )
    if urlsplit(endpoint).scheme != "https":
        raise ValueError("Use HTTPS for Overpass.")
    result = lookup(endpoint, {"data": query})
    if result.get("remark") or not isinstance(result.get("elements"), list):
        raise ValueError("Incomplete directory response.")
    rows = []
    seen = set()
    for item in result["elements"]:
        tags = item.get("tags", {})
        site = site_url(tags.get("website") or tags.get("contact:website"))
        name = clean(tags.get("name"))
        if (
            not name
            or not site
            or item.get("type") not in ("node", "way", "relation")
            or type(item.get("id")) is not int
        ):
            continue
        host = urlsplit(site).hostname.removeprefix("www.").rstrip(".")
        if host in seen or host in {
            "facebook.com",
            "instagram.com",
            "linktr.ee",
            "google.com",
            "yelp.com",
            "maps.google.com",
        }:
            continue
        seen.add(host)
        rows.append(
            {
                "name": name[:160],
                "website": site,
                "source": f"https://www.openstreetmap.org/{item['type']}/{item['id']}",
            }
        )
        if len(rows) >= limit:
            break
    return rows


OFFERS = {
    "Business phone": "a quick check of where mobile visitors can tap to call",
    "Mobile viewport": "a short mobile display test and a suggested viewport setting",
    "Address or service area": "an example of how to describe the area you serve without publishing a private address",
    "Local relevance": "a sample heading that makes your service area clearer",
    "Business identity": "a short example showing where the business name can go in your site metadata",
    "Local business markup": "a sample business listing in structured data using the details you confirm",
    "Indexing directive": "the exact tag I found so your team can confirm whether to keep it",
    "Canonical link": "an example showing how to identify the preferred page URL",
    "Search snippet": "a draft description for the page based on the services you list",
    "Main heading": "an example of a clearer main heading for visitors",
    "Page title": "a suggested title that includes your business name and location",
}


def prepare(row, report, city, model):
    gaps = {i: c for i, c in enumerate(report["checks"], 1) if not c["passed"]}
    row.update(
        score=report["score"],
        opportunity=100 - report["score"],
        status="Audited",
        gaps=[c["name"] for c in gaps.values()],
    )
    if not gaps:
        row["status"] = "No gaps"
        return
    selected = max(gaps, key=lambda i: gaps[i]["weight"])
    row["selection"] = "Rules"
    if model:
        try:
            selected = ranked_ids(
                gaps, "help local visitors contact this business", model
            )[0]
            row["selection"] = "AI"
        except MODEL_ERRORS:
            row["selection"] = "Rules (AI unavailable)"
    check = gaps[selected]
    focus = check["name"]
    finding = OBSERVATIONS[focus]
    if focus == "Business phone" and report["business"]["phone"]:
        finding = "The phone link and the structured phone number use different digits. This could be intentional call tracking."
    subject = f"{row['name']} · {focus.lower()} on your website"
    host = urlsplit(row["website"]).hostname
    body = (
        f"Hi {row['name']} team,\n\nI checked the public page at {host} while researching businesses near {city}. "
        f"{finding}\n\nWould you like me to send {OFFERS[focus]}?\n\nBest,\n[Your name]"
    )
    row.update(
        focus=focus,
        finding=finding,
        next_step=check["fix"],
        subject=subject,
        draft=body,
    )


def csv_text(rows):
    def safe(value):
        text = str(value) if value is not None else ""
        return (
            "'" + text
            if text.lstrip().startswith(("=", "@", "+", "-", "＝", "＋", "－", "＠"))
            else text
        )

    buf = io.StringIO(newline="")
    writer = csv.writer(buf, quoting=csv.QUOTE_ALL)
    writer.writerow(COLUMNS)
    for row in rows:
        writer.writerow([safe(row.get(key)) for key in COLUMNS])
    return buf.getvalue()


def search(data, model, proxy_dns, emit):
    validate_search(data, model)
    demo = data.get("demo", False)
    industry = "Bakery" if demo else data["industry"]
    emit(stage="locate")
    if demo:
        city, label = "Portland", "Portland, OR · Fictional sample"
        rows = [
            {
                "name": name,
                "website": f"https://{slug}.example/",
                "source": "Fictional sample",
            }
            for name, slug in SAMPLES
        ]
    else:
        try:
            location = locate(data["city"].strip())
            if not location:
                emit(error="City not found. Add a state or country and try again.")
                return
            city, label, lat, lon = location
            emit(stage="discover", location=label)
            rows = discover(industry, lat, lon, data["radius"], data["limit"])
        except (
            requests.RequestException,
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
        ):
            emit(
                error="The map directory is unavailable or busy. Retry later or try the offline sample."
            )
            return
    for index, row in enumerate(rows):
        row.update(
            location=label,
            industry=industry,
            attribution="Fictional sample" if demo else CREDIT,
        )
        emit(stage="audit", name=row["name"], index=index + 1, total=len(rows))
        try:
            if demo:
                raw = (
                    Path(__file__).with_name("static") / (SAMPLES[index][1] + ".html")
                ).read_bytes()
                url, charset = row["website"], None
            else:
                raw, url, charset = fetch(row["website"], proxy_dns)
            report = analyze(raw, page_url(url), city, charset)
            title = report["content"]["title"].casefold()
            if len(report["content"]["excerpt"]) < 20 or any(
                x in title
                for x in (
                    "access denied",
                    "just a moment",
                    "captcha",
                    "403 forbidden",
                    "verify you are human",
                )
            ):
                raise ValueError("Not enough readable content.")
            prepare(row, report, city, model if data.get("ai") else None)
        except (requests.RequestException, OSError, ValueError, RecursionError):
            row.update(status="Unverified", score=None, opportunity=None, gaps=[])
    rows.sort(
        key=lambda row: -(row["opportunity"] if row["opportunity"] is not None else -1)
    )
    emit(
        stage="done",
        location=label,
        industry=industry,
        rows=rows,
        columns=COLUMNS,
        demo=demo,
    )
