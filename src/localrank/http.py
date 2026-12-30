"""Fetch a single public HTML page without rendering or following subresources."""

import ipaddress
import socket
from urllib.parse import urljoin, urlsplit

import requests

MAX_BYTES = 2_000_000


def validate_url(url, proxy_dns=False):
    parts = urlsplit(url)
    if (
        parts.scheme not in ("https", "http")
        or not parts.hostname
        or parts.username is not None
        or parts.password is not None
        or parts.port not in (None, 80, 443)
        or "\\" in url
    ):
        raise ValueError(
            "Use a public HTTP(S) URL on port 80 or 443 without credentials."
        )
    addresses = socket.getaddrinfo(parts.hostname, None, type=socket.SOCK_STREAM)
    for *_, addr in addresses:
        ip = ipaddress.ip_address(addr[0])
        # Some local VPN clients synthesize addresses for public hostnames.
        if (
            proxy_dns
            and parts.scheme == "https"
            and not parts.hostname.replace(".", "").isnumeric()
            and "." in parts.hostname
            and ip in ipaddress.ip_network("198.18.0.0/15")
        ):
            continue
        if not ip.is_global or ip.is_multicast:
            raise ValueError("Only public website addresses are supported.")


def fetch(url, proxy_dns=False):
    with requests.Session() as session:
        session.trust_env = False
        session.headers.update(
            {
                "User-Agent": "LocalRankAgent/0.3",
                "Accept": "text/html, application/xhtml+xml",
            }
        )
        for _ in range(6):
            prepared = session.prepare_request(requests.Request("GET", url))
            validate_url(prepared.url, proxy_dns)
            with session.send(
                prepared, stream=True, timeout=(5, 12), allow_redirects=False
            ) as r:
                if r.is_redirect:
                    url = urljoin(r.url, r.headers["Location"])
                    continue
                r.raise_for_status()
                mime = r.headers.get("Content-Type", "").split(";")[0].strip().lower()
                if mime not in ("text/html", "application/xhtml+xml"):
                    raise ValueError("Expected an HTML page.")
                data = bytearray()
                for chunk in r.iter_content(32768):
                    data.extend(chunk)
                    if len(data) > MAX_BYTES:
                        raise ValueError("Page exceeds the 2 MB limit.")
                if not data.strip():
                    raise ValueError("Empty HTML response.")
                charset = (
                    r.encoding
                    if "charset=" in r.headers.get("Content-Type", "").lower()
                    else None
                )
                return bytes(data), r.url, charset
    raise ValueError("Too many redirects.")
