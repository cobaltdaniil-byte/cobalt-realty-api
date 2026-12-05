"""Conservative Avito public-page importer.

This client makes one ordinary HTTP request to a configured public search page.
It respects robots.txt, identifies itself, and stops on challenges/blocks. It
does not use browser impersonation, cookies, proxies, CAPTCHA solvers or retries.
"""
from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from html import unescape
from html.parser import HTMLParser
from xml.etree import ElementTree as ET
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urljoin, urlsplit, urlunsplit
from urllib.request import Request, urlopen
from urllib.robotparser import RobotFileParser

from sqlalchemy.orm import Session

from app.models import SourceListing
from app.persistence import create_or_update_listing
from app.schemas import ListingCreateRequest

USER_AGENT = "CobaltRealtyCrawler/0.1 (+https://cobalt-realty-api-test-4i30.onrender.com/)"
DEFAULT_SEARCH_URL = "https://www.avito.ru/ufa/kvartiry/prodam"
MAX_RESPONSE_BYTES = 6 * 1024 * 1024
VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
BLOCK_STATUSES = {403, 429, 439}
FIELD_MARKERS = {
    "item-title",
    "item-price",
    "item-address",
    "item-description",
    "item-date",
    "item-seller",
}


class AvitoSourceError(RuntimeError):
    """A transparent source/network/parser error; never retry around a block."""

    def __init__(self, kind: str, message: str, status_code: int | None = None):
        super().__init__(message)
        self.kind = kind
        self.status_code = status_code


@dataclass(frozen=True)
class AvitoSearchConfig:
    search_url: str = DEFAULT_SEARCH_URL
    city: str = "Уфа"
    region: str = "Башкортостан"
    property_type: str = "apartment"
    deal_type: str = "sale"
    timeout_seconds: int = 20
    max_pages: int = 10
    page_delay_seconds: float = 3.0

    @classmethod
    def from_env(cls) -> "AvitoSearchConfig":
        return cls(
            search_url=os.getenv("AVITO_SEARCH_URL", DEFAULT_SEARCH_URL).strip(),
            city=os.getenv("AVITO_CITY", "Уфа").strip(),
            region=os.getenv("AVITO_REGION", "Башкортостан").strip(),
            property_type=os.getenv("AVITO_PROPERTY_TYPE", "apartment").strip(),
            deal_type=os.getenv("AVITO_DEAL_TYPE", "sale").strip(),
            timeout_seconds=int(os.getenv("AVITO_TIMEOUT_SECONDS", "20")),
            max_pages=max(1, min(50, int(os.getenv("AVITO_MAX_PAGES", "10")))),
            page_delay_seconds=max(0.0, min(30.0, float(os.getenv("AVITO_PAGE_DELAY_SECONDS", "3")))),
        )


@dataclass
class AvitoCard:
    source_listing_id: str | None
    title: str
    url: str
    price_text: str
    address: str
    description: str
    seller_label: str | None
    photos: list[str]


class _CardHTMLParser(HTMLParser):
    """Extract normal result cards identified by Avito's public data markers."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.cards: list[dict] = []
        self.card: dict | None = None
        self.root_tag: str | None = None
        self.stack: list[tuple[str, str | None]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key: value for key, value in attrs if value is not None}
        marker = values.get("data-marker")

        if marker == "item" and self.card is None:
            self.card = {
                "id": values.get("data-item-id"),
                "fields": {name: [] for name in FIELD_MARKERS},
                "url": "",
                "photos": [],
            }
            self.root_tag = tag
            # Keep the outer card as a sentinel so nested <div> elements do not
            # prematurely finish the card when they close.
            self.stack = [(tag, None)]
            return

        if self.card is None:
            return

        if values.get("data-item-id") and not self.card["id"]:
            self.card["id"] = values["data-item-id"]

        active_marker = marker if marker in FIELD_MARKERS else None
        if tag.lower() not in VOID_TAGS:
            self.stack.append((tag, active_marker))

        if tag == "a" and not self.card["url"]:
            href = values.get("href", "")
            if href.startswith("/") and not href.startswith("//"):
                self.card["url"] = href.split("#", 1)[0]

        if tag == "img":
            for key in ("src", "data-src"):
                image_url = values.get(key, "")
                if image_url.startswith("https://"):
                    self.card["photos"].append(image_url)
                    break
            else:
                srcset = values.get("srcset", "")
                if srcset:
                    candidate = srcset.split(",", 1)[0].strip().split(" ", 1)[0]
                    if candidate.startswith("https://"):
                        self.card["photos"].append(candidate)

    def handle_data(self, data: str) -> None:
        if self.card is None:
            return
        text = data.strip()
        if not text:
            return
        for _, marker in self.stack:
            if marker:
                self.card["fields"][marker].append(text)

    def handle_endtag(self, tag: str) -> None:
        if self.card is None:
            return
        # HTML void elements (img, br, input, ...) are never pushed onto the
        # stack. Close the card as soon as its outer element closes, even if a
        # malformed child tag was left open by the source markup.
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                if index == 0:
                    self._finish_card()
                else:
                    del self.stack[index:]
                return

    def close(self) -> None:
        super().close()
        if self.card is not None:
            self._finish_card()

    def _finish_card(self) -> None:
        assert self.card is not None
        fields = self.card["fields"]
        self.cards.append({
            "source_listing_id": self.card["id"],
            "title": _clean_text(" ".join(fields["item-title"])),
            "url": self.card["url"],
            "price_text": _clean_text(" ".join(fields["item-price"])),
            "address": _clean_text(" ".join(fields["item-address"])),
            "description": _clean_text(" ".join(fields["item-description"])),
            "seller_label": _clean_text(" ".join(fields["item-seller"])) or None,
            "photos": list(dict.fromkeys(self.card["photos"])),
        })
        self.card = None
        self.root_tag = None
        self.stack = []


class _PaginationLinkParser(HTMLParser):
    """Collect normal anchor URLs so pagination can be followed without guessing."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.hrefs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "a":
            return
        href = dict(attrs).get("href")
        if href:
            self.hrefs.append(href)


def parse_next_search_page_url(html: str, current_url: str) -> str | None:
    """Return the next numbered Avito page link on the same search path only."""
    current_parts = urlsplit(current_url)
    current_query = parse_qs(current_parts.query)
    try:
        current_page = int(current_query.get("p", ["1"])[0])
    except (TypeError, ValueError):
        current_page = 1

    parser = _PaginationLinkParser()
    parser.feed(html)
    candidates: list[tuple[int, str]] = []
    for href in parser.hrefs:
        candidate = urljoin(current_url, href)
        parts = urlsplit(candidate)
        if (
            parts.scheme != "https"
            or parts.hostname not in {"avito.ru", "www.avito.ru"}
            or parts.hostname != current_parts.hostname
            or parts.path != current_parts.path
            or parts.username
            or parts.password
        ):
            continue
        page_values = parse_qs(parts.query).get("p", [])
        if len(page_values) != 1:
            continue
        try:
            page_number = int(page_values[0])
        except ValueError:
            continue
        if page_number <= current_page:
            continue
        clean_url = urlunsplit((parts.scheme, parts.netloc, parts.path, parts.query, ""))
        candidates.append((page_number, clean_url))

    if not candidates:
        return None
    return min(candidates, key=lambda item: item[0])[1]


def _clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", value.replace("\u00a0", " ").replace("\u202f", " ")).strip()


def _robots_url(search_url: str) -> str:
    parts = urlsplit(search_url)
    return urlunsplit((parts.scheme, parts.netloc, "/robots.txt", "", ""))


def _read_robots(search_url: str, timeout: int) -> RobotFileParser:
    request = Request(_robots_url(search_url), headers={"User-Agent": USER_AGENT, "Accept": "text/plain"})
    try:
        with urlopen(request, timeout=timeout) as response:
            status = response.status
            body = response.read(256 * 1024 + 1)
    except HTTPError as exc:
        if exc.code in {404, 410}:
            parser = RobotFileParser()
            parser.parse([])
            return parser
        raise AvitoSourceError("robots_unavailable", f"robots.txt returned HTTP {exc.code}", exc.code) from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise AvitoSourceError("network_error", f"Could not read robots.txt: {exc}") from exc

    if status != 200 or len(body) > 256 * 1024:
        raise AvitoSourceError("robots_unavailable", f"Unexpected robots.txt response: HTTP {status}")
    parser = RobotFileParser()
    parser.parse(body.decode("utf-8", errors="replace").splitlines())
    return parser


def _fetch_html(search_url: str, timeout: int) -> str:
    parts = urlsplit(search_url)
    if parts.scheme != "https" or parts.hostname not in {"avito.ru", "www.avito.ru"}:
        raise AvitoSourceError("invalid_url", "AVITO_SEARCH_URL must be an HTTPS URL on avito.ru")

    robots = _read_robots(search_url, timeout)
    if not robots.can_fetch(USER_AGENT, search_url):
        raise AvitoSourceError("robots_disallowed", "robots.txt does not allow this search URL")

    request = Request(
        search_url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "ru-RU,ru;q=0.9",
        },
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            status = response.status
            content_type = response.headers.get("Content-Type", "")
            body = response.read(MAX_RESPONSE_BYTES + 1)
    except HTTPError as exc:
        if exc.code in BLOCK_STATUSES:
            raise AvitoSourceError("blocked", f"Avito denied the ordinary public-page request (HTTP {exc.code})", exc.code) from exc
        raise AvitoSourceError("http_error", f"Avito returned HTTP {exc.code}", exc.code) from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise AvitoSourceError("network_error", f"Could not fetch the Avito search page: {exc}") from exc

    if status in BLOCK_STATUSES:
        raise AvitoSourceError("blocked", f"Avito denied the ordinary public-page request (HTTP {status})", status)
    if status != 200:
        raise AvitoSourceError("http_error", f"Avito returned HTTP {status}", status)
    if len(body) > MAX_RESPONSE_BYTES:
        raise AvitoSourceError("response_too_large", "Avito search page exceeded the 6 MiB safety limit", status)
    if "html" not in content_type.lower():
        raise AvitoSourceError("unexpected_content_type", f"Expected HTML, received {content_type or 'unknown'}", status)

    html = body.decode("utf-8", errors="replace")
    lowered = html.lower()
    challenge_markers = (
        "captcha",
        "доступ ограничен",
        "проверка браузера",
        "подтвердите, что вы не робот",
        "firewall captcha",
    )
    if any(marker in lowered for marker in challenge_markers):
        raise AvitoSourceError("challenge", "Avito returned a challenge page; collection stopped", status)
    return html


def _fetch_rss(search_url: str, timeout: int) -> str:
    """Fetch an explicitly configured Avito RSS URL as a normal public request."""
    parts = urlsplit(search_url)
    if parts.scheme != "https" or parts.hostname not in {"avito.ru", "www.avito.ru"}:
        raise AvitoSourceError("invalid_url", "AVITO_SEARCH_URL must be an HTTPS URL on avito.ru")

    robots = _read_robots(search_url, timeout)
    if not robots.can_fetch(USER_AGENT, search_url):
        raise AvitoSourceError("robots_disallowed", "robots.txt does not allow this RSS URL")

    request = Request(
        search_url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9",
            "Accept-Language": "ru-RU,ru;q=0.9",
        },
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            status = response.status
            content_type = response.headers.get("Content-Type", "")
            body = response.read(MAX_RESPONSE_BYTES + 1)
    except HTTPError as exc:
        if exc.code in BLOCK_STATUSES:
            raise AvitoSourceError("blocked", f"Avito denied the ordinary RSS request (HTTP {exc.code})", exc.code) from exc
        raise AvitoSourceError("http_error", f"Avito RSS endpoint returned HTTP {exc.code}", exc.code) from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise AvitoSourceError("network_error", f"Could not fetch the Avito RSS feed: {exc}") from exc

    if status in BLOCK_STATUSES:
        raise AvitoSourceError("blocked", f"Avito denied the ordinary RSS request (HTTP {status})", status)
    if status != 200:
        raise AvitoSourceError("http_error", f"Avito RSS endpoint returned HTTP {status}", status)
    if len(body) > MAX_RESPONSE_BYTES:
        raise AvitoSourceError("response_too_large", "Avito RSS feed exceeded the 6 MiB safety limit", status)

    text = body.decode("utf-8-sig", errors="replace")
    lowered = text.lower()
    if any(marker in lowered for marker in (
        "captcha", "доступ ограничен", "проверка браузера",
        "подтвердите, что вы не робот", "firewall captcha",
    )):
        raise AvitoSourceError("challenge", "Avito returned a challenge page instead of RSS; collection stopped", status)

    media_type = content_type.lower()
    if not any(marker in media_type for marker in ("xml", "rss", "atom")):
        if not text.lstrip().startswith(("<?xml", "<rss", "<feed")):
            raise AvitoSourceError(
                "unexpected_content_type",
                f"Expected an XML/RSS feed, received {content_type or 'unknown'}",
                status,
            )
    return text



AVITO_SITEMAP_INDEX_URL = "https://www.avito.ru/sitemap/index.xml"
_REALTY_SITEMAP_MARKERS = (
    "realty", "nedvizh", "kvart", "dom", "uchast", "commercial",
    "flat", "house", "land",
)


def parse_sitemap_index(xml_text: str) -> dict:
    """Parse only the public sitemap index; never fetch child maps here."""
    try:
        root = ET.fromstring(xml_text.lstrip())
    except ET.ParseError as exc:
        raise AvitoSourceError("invalid_sitemap", f"Avito sitemap is not valid XML: {exc}") from exc

    root_name = _xml_local_name(root.tag)
    if root_name != "sitemapindex":
        raise AvitoSourceError(
            "unexpected_sitemap_type",
            f"Expected sitemapindex, received {root_name}",
        )

    entries: list[dict[str, str]] = []
    rejected_external = 0
    for sitemap in root:
        if _xml_local_name(sitemap.tag) != "sitemap":
            continue
        loc = ""
        for child in sitemap:
            if _xml_local_name(child.tag) == "loc":
                loc = (child.text or "").strip()
                break
        if not loc:
            continue
        parts = urlsplit(loc)
        if parts.scheme != "https" or parts.hostname not in {"avito.ru", "www.avito.ru"}:
            rejected_external += 1
            continue
        path = (parts.path + "?" + parts.query).lower()
        entries.append({
            "url": loc,
            "path": parts.path,
            "looks_realty_related": any(marker in path for marker in _REALTY_SITEMAP_MARKERS),
        })

    matching = [entry for entry in entries if entry["looks_realty_related"]]
    item_maps = [entry for entry in matching if "/item_" in entry["path"].lower()]
    search_maps = [entry for entry in matching if "canonical_serp_" in entry["path"].lower()]
    other_maps = [
        entry for entry in matching
        if entry not in item_maps and entry not in search_maps
    ]
    return {
        "sitemap_count": len(entries),
        "realty_named_sitemap_count": len(matching),
        "realty_item_sitemap_count": len(item_maps),
        "realty_canonical_serp_sitemap_count": len(search_maps),
        "realty_other_sitemap_count": len(other_maps),
        "rejected_external_count": rejected_external,
        "realty_item_samples": [entry["url"] for entry in item_maps[:8]],
        "realty_serp_samples": [entry["url"] for entry in search_maps[:6]],
        "realty_other_samples": [entry["url"] for entry in other_maps[:10]],
        "realty_item_urls": [entry["url"] for entry in item_maps],
        "realty_serp_urls": [entry["url"] for entry in search_maps],
        "sample_paths": [entry["path"] for entry in entries[:12]],
    }




def select_realty_item_sitemap_url(urls: list[str]) -> str | None:
    """Choose one representative housing item map for a metadata-only HEAD."""
    preferred_markers = ("item_doma_dachi_kottedzhi", "item_kvartiry", "item_uchastki")
    for marker in preferred_markers:
        for candidate in urls:
            if marker in urlsplit(candidate).path.lower():
                return candidate
    return urls[0] if urls else None


def probe_avito_item_sitemap_headers(
    sitemap_url: str,
    robots: RobotFileParser,
    timeout: int = 20,
) -> dict:
    """Issue one HEAD request for file metadata only; never read the response body."""
    parts = urlsplit(sitemap_url)
    if parts.scheme != "https" or parts.hostname not in {"avito.ru", "www.avito.ru"}:
        raise AvitoSourceError("invalid_sitemap_url", "Item sitemap URL must be HTTPS on avito.ru")
    if not robots.can_fetch(USER_AGENT, sitemap_url):
        raise AvitoSourceError("robots_disallowed", "robots.txt does not allow this item sitemap URL")

    request = Request(
        sitemap_url,
        method="HEAD",
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/xml, application/gzip, */*;q=0.1",
        },
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            final_parts = urlsplit(response.geturl())
            if final_parts.hostname not in {"avito.ru", "www.avito.ru"}:
                return {
                    "status": "redirected_external",
                    "http_status": response.status,
                    "final_host": final_parts.hostname or "",
                }
            return {
                "status": "ok",
                "http_status": response.status,
                "content_type": response.headers.get("Content-Type", ""),
                "content_length": response.headers.get("Content-Length", ""),
                "last_modified": response.headers.get("Last-Modified", ""),
                "content_encoding": response.headers.get("Content-Encoding", ""),
                "final_host": final_parts.hostname or "",
            }
    except HTTPError as exc:
        # HEAD metadata may be unavailable even while a sitemap is listed.
        # Report it exactly; do not retry using GET or attempt a workaround.
        return {
            "status": "http_error",
            "http_status": exc.code,
            "message": f"Avito item sitemap HEAD returned HTTP {exc.code}",
        }
    except (URLError, TimeoutError, OSError) as exc:
        return {
            "status": "network_error",
            "message": f"Could not inspect Avito item sitemap headers: {exc}",
        }

def probe_avito_sitemap_index(timeout: int = 20) -> dict:
    """Fetch robots.txt and only the sitemap index, honoring robots and limits."""
    robots = _read_robots(AVITO_SITEMAP_INDEX_URL, timeout)
    if not robots.can_fetch(USER_AGENT, AVITO_SITEMAP_INDEX_URL):
        raise AvitoSourceError(
            "robots_disallowed",
            "robots.txt does not allow the Avito sitemap index",
        )

    request = Request(
        AVITO_SITEMAP_INDEX_URL,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/xml, text/xml;q=0.9",
        },
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            status = response.status
            content_type = response.headers.get("Content-Type", "")
            body = response.read(MAX_RESPONSE_BYTES + 1)
    except HTTPError as exc:
        raise AvitoSourceError(
            "sitemap_http_error",
            f"Avito sitemap index returned HTTP {exc.code}",
            exc.code,
        ) from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise AvitoSourceError(
            "sitemap_network_error",
            f"Could not fetch Avito sitemap index: {exc}",
        ) from exc

    if status != 200:
        raise AvitoSourceError(
            "sitemap_http_error",
            f"Avito sitemap index returned HTTP {status}",
            status,
        )
    if len(body) > MAX_RESPONSE_BYTES:
        raise AvitoSourceError(
            "sitemap_too_large",
            "Avito sitemap index exceeded the 6 MiB safety limit",
            status,
        )

    document = body.decode("utf-8-sig", errors="replace")
    lowered = document.lower()
    if any(marker in lowered for marker in (
        "captcha", "доступ ограничен", "проверка браузера",
        "подтвердите, что вы не робот", "firewall captcha",
    )):
        raise AvitoSourceError(
            "sitemap_challenge",
            "Avito returned a security page instead of an XML sitemap",
            status,
        )
    if "xml" not in content_type.lower() and not document.lstrip().startswith("<?xml"):
        raise AvitoSourceError(
            "sitemap_content_type",
            f"Expected XML sitemap, received {content_type or 'unknown'}",
            status,
        )

    result = parse_sitemap_index(document)
    item_urls = result.pop("realty_item_urls", [])
    serp_urls = result.pop("realty_serp_urls", [])
    result["robots_item_allowed_count"] = sum(1 for child_url in item_urls if robots.can_fetch(USER_AGENT, child_url))
    result["robots_item_denied_count"] = len(item_urls) - result["robots_item_allowed_count"]
    result["robots_serp_allowed_count"] = sum(1 for child_url in serp_urls if robots.can_fetch(USER_AGENT, child_url))
    result["robots_serp_denied_count"] = len(serp_urls) - result["robots_serp_allowed_count"]
    result["robots_item_checked_count"] = len(item_urls)
    result["robots_serp_checked_count"] = len(serp_urls)
    sample_item_url = select_realty_item_sitemap_url(item_urls)
    if sample_item_url:
        result["item_head_probe"] = probe_avito_item_sitemap_headers(
            sample_item_url,
            robots,
            timeout,
        )
        result["item_head_probe"]["url"] = sample_item_url
    else:
        result["item_head_probe"] = {"status": "no_item_sitemap"}
    result["status"] = "ok"
    result["url"] = AVITO_SITEMAP_INDEX_URL
    result["content_type"] = content_type
    result["robots_allowed"] = True
    return result

def parse_search_html(html: str) -> list[AvitoCard]:
    parser = _CardHTMLParser()
    parser.feed(html)
    parser.close()
    results: list[AvitoCard] = []
    for item in parser.cards:
        listing_id = str(item["source_listing_id"] or "").strip()
        title = item["title"]
        url_path = item["url"]
        if not listing_id or not title or not url_path:
            continue
        url = urljoin("https://www.avito.ru/", url_path)
        if urlsplit(url).hostname not in {"avito.ru", "www.avito.ru"}:
            continue
        results.append(AvitoCard(
            source_listing_id=listing_id,
            title=title,
            url=url,
            price_text=item["price_text"],
            address=item["address"],
            description=item["description"],
            seller_label=item["seller_label"],
            photos=item["photos"],
        ))
    return results



def _xml_local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].split(":", 1)[-1].lower()


def _xml_first_text(element: ET.Element, names: set[str]) -> str:
    for child in element.iter():
        if _xml_local_name(child.tag) in names:
            value = _clean_text(" ".join(part for part in child.itertext() if part))
            if value:
                return value
    return ""


def _html_to_text(value: str) -> str:
    value = re.sub(r"(?is)<(script|style|noscript).*?>.*?</\1>", " ", value)
    value = re.sub(r"(?s)<[^>]+>", " ", value)
    return _clean_text(unescape(value))


def parse_search_rss(xml_text: str) -> list[AvitoCard]:
    """Parse ordinary RSS 2.0 or Atom search-feed entries without inventing fields."""
    try:
        root = ET.fromstring(xml_text.lstrip())
    except ET.ParseError as exc:
        raise AvitoSourceError("invalid_feed", f"Avito response is not valid RSS/XML: {exc}") from exc

    entries = [
        element for element in root.iter()
        if _xml_local_name(element.tag) in {"item", "entry"}
    ]
    cards: list[AvitoCard] = []
    for entry in entries:
        title = _clean_text(unescape(_xml_first_text(entry, {"title"})))
        guid = _xml_first_text(entry, {"guid", "id"})
        link = ""
        for element in entry.iter():
            if _xml_local_name(element.tag) == "link":
                link = (element.attrib.get("href") or "".join(element.itertext())).strip()
                if link:
                    break
        if not title or not link:
            continue

        url = urljoin("https://www.avito.ru/", unescape(link))
        if urlsplit(url).hostname not in {"avito.ru", "www.avito.ru"}:
            continue

        id_match = re.search(r"(\d{8,})(?:[^0-9]*)$", urlsplit(url).path)
        guid_digits = re.sub(r"\D", "", guid)
        listing_id = guid_digits if len(guid_digits) >= 8 else (id_match.group(1) if id_match else None)
        if not listing_id:
            continue

        description_html = _xml_first_text(entry, {"description", "summary", "content", "encoded"})
        description = _html_to_text(description_html)
        explicit_price = _xml_first_text(entry, {"price"})
        price_text = ""
        if explicit_price:
            digits = re.sub(r"\D", "", explicit_price)
            if digits and int(digits) >= 1000:
                price_text = f"{int(digits):,}".replace(",", " ") + " ₽"
        if not price_text:
            price_match = re.search(
                r"(?:цена|стоимость)\s*[:\-]?\s*(\d[\d\s\u00a0\u202f]*?)\s*(?:₽|руб(?:\.|лей|ля|ль)?)",
                description,
                flags=re.IGNORECASE,
            ) or re.search(
                r"(\d[\d\s\u00a0\u202f]*?)\s*(?:₽|руб(?:\.|лей|ля|ль)?)",
                description,
                flags=re.IGNORECASE,
            )
            if price_match:
                price_text = _clean_text(price_match.group(1)) + " ₽"

        address = _xml_first_text(entry, {"address"})
        if not address:
            address_match = re.search(r"(?:адрес|местоположение)\s*[:\-]\s*([^\n.;]+)", description, flags=re.IGNORECASE)
            address = _clean_text(address_match.group(1)) if address_match else ""

        seller = _xml_first_text(entry, {"author", "seller", "creator"}) or None
        photos: list[str] = []
        for element in entry.iter():
            if _xml_local_name(element.tag) in {"enclosure", "content", "thumbnail"}:
                candidate = element.attrib.get("url") or element.attrib.get("href") or ""
                if candidate.startswith("https://"):
                    photos.append(candidate)
        for match in re.finditer(r"""(?:src|data-src)\s*=\s*["'](https://[^"']+)["']""", description_html, flags=re.IGNORECASE):
            photos.append(unescape(match.group(1)))

        cards.append(AvitoCard(
            source_listing_id=listing_id,
            title=title,
            url=url,
            price_text=price_text,
            address=address,
            description=description,
            seller_label=seller,
            photos=list(dict.fromkeys(photos)),
        ))
    return cards


def _price_value(text: str) -> int | None:
    match = re.search(r"\d[\d\s\u00a0\u202f]*", text)
    if not match:
        return None
    digits = re.sub(r"\D", "", match.group(0))
    if not digits:
        return None
    value = int(digits)
    if value < 1000:
        return None
    return value


def _title_attributes(title: str) -> tuple[int | None, float | None, int | None]:
    normalized = _clean_text(title)
    rooms_match = re.search(r"(\d+)\s*[-‑]?\s*к", normalized, flags=re.IGNORECASE)
    area_match = re.search(r"(\d+(?:[,.]\d+)?)\s*(?:м²|м2)", normalized, flags=re.IGNORECASE)
    floor_match = re.search(r"(\d+)\s*/\s*(\d+)\s*(?:эт|этаж)", normalized, flags=re.IGNORECASE)
    rooms = int(rooms_match.group(1)) if rooms_match else None
    area = float(area_match.group(1).replace(",", ".")) if area_match else None
    floor = int(floor_match.group(1)) if floor_match else None
    return rooms, area, floor


def card_to_payload(card: AvitoCard, config: AvitoSearchConfig, source_parser: str = "avito-public-html-0.2") -> ListingCreateRequest | None:
    price = _price_value(card.price_text)
    if price is None:
        return None
    rooms, area, floor = _title_attributes(card.title)
    seller_text = card.seller_label or card.description
    return ListingCreateRequest.model_validate({
        "property_type": config.property_type,
        "deal_type": config.deal_type,
        "price": price,
        "currency": "RUB",
        "country_code": "RU",
        "region": config.region or None,
        "city": config.city or None,
        "address_raw": card.address or None,
        "area_total_m2": area,
        "rooms": rooms,
        "floor": floor,
        "photos": card.photos[:10],
        "description": card.description or None,
        "title": card.title,
        "source": "avito",
        "source_listing_id": card.source_listing_id,
        "source_url": card.url,
        "status": "active",
        "seller": {
            "source_seller_label": seller_text[:120] if seller_text else None,
            "description": card.description[:5000] if card.description else None,
        },
        "attributes": {
            "avito_price_text": card.price_text or None,
            "source_parser": source_parser,
        },
    })


def import_avito_search_page(db: Session, config: AvitoSearchConfig) -> dict:
    """Import a bounded sequence of public Avito search pages.

    Every page is fetched as one ordinary request after the robots check. A
    source block on page one is raised to the caller. A later block is reported
    as a partial run, preserving listings already committed from earlier pages.
    """
    feed_mode = "format=rss" in config.search_url.lower() or "/rss/" in urlsplit(config.search_url).path.lower()
    source_format = "rss" if feed_mode else "html"
    source_parser = "avito-public-rss-0.1" if feed_mode else "avito-public-html-0.3"
    page_url = config.search_url
    max_pages = 1 if feed_mode else max(1, min(50, config.max_pages))
    summary = {
        "status": "ok",
        "source_format": source_format,
        "search_url": config.search_url,
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "pages_requested": 0,
        "found": 0,
        "created": 0,
        "updated": 0,
        "skipped": 0,
        "rejected": 0,
    }
    visited_urls: set[str] = set()

    while summary["pages_requested"] < max_pages and page_url not in visited_urls:
        visited_urls.add(page_url)
        try:
            if feed_mode:
                source_document = _fetch_rss(page_url, config.timeout_seconds)
                cards = parse_search_rss(source_document)
            else:
                source_document = _fetch_html(page_url, config.timeout_seconds)
                cards = parse_search_html(source_document)
        except AvitoSourceError as exc:
            if summary["pages_requested"] == 0:
                raise
            summary.update({
                "status": "partial",
                "stop_reason": exc.kind,
                "stop_message": str(exc),
                "failed_url": page_url,
            })
            break

        summary["pages_requested"] += 1
        summary["found"] += len(cards)
        for card in cards:
            payload = card_to_payload(card, config, source_parser)
            if payload is None:
                summary["skipped"] += 1
                continue
            existed = (
                db.query(SourceListing)
                .filter(
                    SourceListing.source == "avito",
                    SourceListing.source_listing_id == card.source_listing_id,
                )
                .one_or_none()
                is not None
            )
            try:
                create_or_update_listing(db, payload)
                summary["updated" if existed else "created"] += 1
            except Exception:
                db.rollback()
                summary["rejected"] += 1

        if feed_mode or summary["pages_requested"] >= max_pages:
            break
        next_url = parse_next_search_page_url(source_document, page_url)
        if not next_url or next_url in visited_urls:
            break
        page_url = next_url
        if config.page_delay_seconds > 0:
            time.sleep(config.page_delay_seconds)

    return summary
