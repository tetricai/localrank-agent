"""Extract evidence and score a transparent local business checklist."""

import json
import re
from dataclasses import asdict, dataclass
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

LOCAL_TYPES = {
    "LocalBusiness",
    "Restaurant",
    "Dentist",
    "Store",
    "Bakery",
    "CafeOrCoffeeShop",
    "MedicalClinic",
    "AutoRepair",
    "HairSalon",
    "ProfessionalService",
    "LegalService",
    "Attorney",
    "HomeAndConstructionBusiness",
    "Electrician",
    "Plumber",
    "HVACBusiness",
    "BeautySalon",
    "Hotel",
    "RealEstateAgent",
    "HealthClub",
    "VeterinaryCare",
    "FoodEstablishment",
    "BarOrPub",
    "DaySpa",
    "Florist",
    "Locksmith",
    "MovingCompany",
    "RoofingContractor",
    "Physician",
}


def clean(value):
    return " ".join(value.split()) if isinstance(value, str) else ""


def many(value):
    return value if isinstance(value, list) else [value]


def records(soup):
    for script in soup.select('script[type="application/ld+json" i]'):
        try:
            root = json.loads(script.string or "")
        except (ValueError, RecursionError):
            continue
        stack = [root]
        while stack:
            node = stack.pop()
            if isinstance(node, list):
                stack.extend(reversed(node))
            elif isinstance(node, dict):
                yield node
                stack.extend(reversed(list(node.values())))


def types(node):
    return {clean(t).rstrip("/").split("/")[-1] for t in many(node.get("@type"))}


def address(node):
    if isinstance(node, dict):
        return ", ".join(
            filter(
                None,
                (
                    clean(node.get(k))
                    for k in (
                        "streetAddress",
                        "addressLocality",
                        "addressRegion",
                        "postalCode",
                        "addressCountry",
                    )
                ),
            )
        )
    return clean(node)


def digits(text):
    return re.sub(r"\D", "", text)


def usable_phone(value):
    return 7 <= len(digits(value)) <= 15


@dataclass(frozen=True)
class Check:
    name: str
    weight: int
    evidence: str
    fix: str

    @property
    def passed(self):
        return bool(self.evidence)


def analyze(data, url, city="", charset=None):
    soup = BeautifulSoup(data, "html.parser", from_encoding=charset)

    def text(selector):
        node = soup.select_one(selector)
        return clean(node.get_text(" ", strip=True)) if node else ""

    def attr(selector, key):
        node = soup.select_one(selector)
        return clean(node.get(key)) if node else ""

    local, org = {}, {}
    for node in records(soup):
        if types(node) & LOCAL_TYPES:
            local = node
            break
        if not org and "Organization" in types(node):
            org = node
    business = local or org
    addr = next((a for a in many(business.get("address")) if address(a)), {})
    area = business.get("areaServed")
    if isinstance(area, list):
        area = next(iter(area), "")
    if isinstance(area, dict):
        area = area.get("name")
    city = (
        clean(city)
        or (clean(addr.get("addressLocality")) if isinstance(addr, dict) else "")
        or clean(area)
    )
    name = clean(business.get("name")) or attr(
        'meta[property="og:site_name" i]', "content"
    )
    title = text("title")
    description = attr('meta[name="description" i]', "content")
    canonical = attr('link[rel~="canonical" i]', "href")
    try:
        canonical = urljoin(url, canonical) if canonical else ""
        if (
            urlsplit(canonical).scheme not in ("http", "https")
            or not urlsplit(canonical).hostname
        ):
            canonical = ""
    except ValueError:
        canonical = ""
    robots = " ".join(
        clean(n.get("content"))
        for n in soup.select('meta[name="robots" i],meta[name="googlebot" i]')
    )
    blocked = re.search(r"\b(noindex|none)\b", robots, re.IGNORECASE)
    viewport = attr('meta[name="viewport" i]', "content")
    for element in soup.select("script,style,noscript,template,head,[hidden]"):
        element.decompose()
    headings = [clean(n.get_text(" ", strip=True)) for n in soup.select("h1")]
    body = clean((soup.body or soup).get_text(" ", strip=True))
    location = address(addr) or text("address") or clean(area)
    tel = next(
        (
            v
            for a in soup.select('a[href^="tel:" i]')
            if usable_phone(v := a["href"][4:].split(";")[0])
        ),
        "",
    )
    phone = next(
        (clean(x) for x in many(business.get("telephone")) if usable_phone(clean(x))),
        "",
    )
    mismatch = bool(phone and tel and digits(phone) != digits(tel))
    place = next(
        (
            label
            for label, val in [
                ("title", title),
                ("H1", " ".join(headings)),
                ("body", body),
            ]
            if city and city.casefold() in val.casefold()
        ),
        "",
    )
    checks = [
        Check(
            "Indexing directive",
            15,
            "" if blocked else "No noindex in robots or googlebot meta tags",
            f"Review the robots directive ({robots}). Remove restrictions only if this page should be public in search.",
        ),
        Check(
            "Business phone",
            15,
            "" if mismatch else phone or tel,
            f"Compare the structured phone ({phone}) with the call link ({tel}). Verify country codes and tracking numbers."
            if mismatch
            else "Add a working tel link with the public business number.",
        ),
        Check(
            "Address or service area",
            15,
            location,
            "Show a customer-facing address or describe the service area. Keep private addresses private.",
        ),
        Check(
            "Local relevance",
            10,
            f"{city} in {place}" if place else "",
            f"Check whether the page explains which services are available in {city}."
            if city
            else "Supply --city or declare addressLocality or areaServed to check local relevance.",
        ),
        Check(
            "Business identity",
            10,
            name,
            "Set the business name in JSON-LD or og:site_name.",
        ),
        Check(
            "Local business markup",
            10,
            ", ".join(sorted(types(local) & LOCAL_TYPES)),
            "Check for a relevant LocalBusiness subtype in JSON-LD and match its fields to the page.",
        ),
        Check(
            "Page title",
            5,
            title,
            "Write a title that identifies the service and business.",
        ),
        Check(
            "Main heading",
            5,
            headings[0] if len(headings) == 1 else "",
            f"Review the main heading ({len(headings)} H1 elements found). Use one clear heading for this page.",
        ),
        Check(
            "Search snippet",
            5,
            description,
            "Draft a meta description with a service, location and next step.",
        ),
        Check(
            "Canonical link",
            5,
            canonical,
            "Confirm the preferred page URL and add a canonical link.",
        ),
        Check(
            "Mobile viewport",
            5,
            viewport
            if re.search(r"width\s*=\s*device-width", viewport, re.IGNORECASE)
            else "",
            "Check mobile rendering and declare width=device-width in the viewport tag.",
        ),
    ]
    return {
        "url": url,
        "business": {
            "name": name,
            "phone": phone or tel,
            "location": location,
            "city": city,
        },
        "score": sum(c.weight for c in checks if c.passed),
        "checks": [{**asdict(c), "passed": c.passed} for c in checks],
        "content": {
            "title": title[:180],
            "heading": " ".join(headings)[:240],
            "description": description[:350],
            "excerpt": body[:1800],
        },
    }
