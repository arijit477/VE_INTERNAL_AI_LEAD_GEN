"""A1 Website and domain investigation specialist."""

import asyncio
import hashlib
import json
import re
import socket
import ssl
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any, cast
from urllib.parse import urljoin, urlparse
from xml.etree import ElementTree

from bs4 import BeautifulSoup
from pydantic import BaseModel, Field

from app.providers.adapters import RDAP
from app.providers.contracts import CompanyRequest, Failure, Outcome
from app.providers.network import MAX_BYTES, PublicHTTP, target

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
COPYRIGHT_RE = re.compile(
    r"(?:©|copyright)\s*(?:\d{4}(?:\s*[-–]\s*\d{4})?\s+)?([A-Za-z0-9][A-Za-z0-9 &.,'-]{1,80})",
    re.IGNORECASE,
)
PLACEHOLDER_PATTERNS = (
    "lorem ipsum",
    "under construction",
    "coming soon",
    "just another wordpress site",
    "example domain",
    "this domain is for use in illustrative examples",
)
SOCIAL_DOMAINS = (
    "linkedin.com",
    "x.com",
    "twitter.com",
    "facebook.com",
    "youtube.com",
    "github.com",
    "instagram.com",
)
PAGE_CATEGORIES: dict[str, tuple[str, ...]] = {
    "about": ("about", "company", "who-we-are", "our-story"),
    "services": ("service", "solution", "what-we-do", "capabilit", "offering"),
    "team": ("team", "leadership", "people", "founder"),
    "contact": ("contact", "get-in-touch", "reach-us"),
    "portfolio": ("portfolio", "case-stud", "work", "project", "client"),
    "legal": ("privacy", "terms", "legal", "imprint"),
}
MAX_SUBPAGES = 6


class TLSCertInfo(BaseModel):
    valid: bool
    subject: str | None = None
    issuer: str | None = None
    not_after: str | None = None
    error: str | None = None


class PageEvidence(BaseModel):
    category: str
    url: str
    final_url: str
    status: int | None = None
    access_status: str
    title: str = ""
    excerpt: str = ""
    content_hash: str
    retrieved_at: datetime


class WebsiteReport(BaseModel):
    domain: str | None = None
    website: str | None = None
    final_url: str | None = None
    http_status: int | None = None
    access_status: str
    dns_addresses: list[str] = Field(default_factory=list)
    rdap_registered_at: str | None = None
    tls: TLSCertInfo | None = None
    sitemap_urls: list[str] = Field(default_factory=list)
    extracted_names: list[str] = Field(default_factory=list)
    organization_schema: dict[str, Any] = Field(default_factory=dict)
    business_addresses: list[str] = Field(default_factory=list)
    business_emails: list[str] = Field(default_factory=list)
    business_phones: list[str] = Field(default_factory=list)
    social_profiles: list[str] = Field(default_factory=list)
    page_coverage: dict[str, str] = Field(default_factory=dict)
    placeholder_signals: list[str] = Field(default_factory=list)
    broken_links: list[str] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)
    duplication_notes: list[str] = Field(default_factory=list)
    pages: list[PageEvidence] = Field(default_factory=list)
    credibility_note: str = (
        "TLS validity, domain age, and website appearance are informational signals "
        "and not proof of business credibility."
    )


TLSProbe = Callable[[str, str, int], Awaitable[TLSCertInfo]]


async def default_tls_probe(host: str, ip: str, timeout: int = 5) -> TLSCertInfo:
    def _check() -> TLSCertInfo:
        ctx = ssl.create_default_context()
        try:
            with (
                socket.create_connection((ip, 443), timeout=timeout) as raw,
                ctx.wrap_socket(raw, server_hostname=host) as sock,
            ):
                cert = sock.getpeercert() or {}
            raw_subject = cast(
                tuple[tuple[tuple[str, str], ...], ...], cert.get("subject", ())
            )
            raw_issuer = cast(
                tuple[tuple[tuple[str, str], ...], ...], cert.get("issuer", ())
            )
            subject_parts = [f"{k}={v}" for rdn in raw_subject for k, v in rdn]
            issuer_parts = [f"{k}={v}" for rdn in raw_issuer for k, v in rdn]
            return TLSCertInfo(
                valid=True,
                subject=", ".join(subject_parts) or None,
                issuer=", ".join(issuer_parts) or None,
                not_after=str(cert.get("notAfter")) if cert.get("notAfter") else None,
            )
        except (ssl.SSLError, OSError) as exc:
            return TLSCertInfo(valid=False, error=type(exc).__name__)

    return await asyncio.to_thread(_check)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def _parse_json_ld(soup: BeautifulSoup) -> dict[str, Any]:
    org_types = {"Organization", "Corporation", "LocalBusiness", "ProfessionalService"}
    for tag in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw = tag.string or tag.get_text()
        if not raw.strip():
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if not isinstance(item, dict):
                continue
            item_type = item.get("@type")
            if isinstance(item_type, list):
                matched = any(t in org_types for t in item_type)
            else:
                matched = item_type in org_types
            if matched:
                return {
                    k: item[k]
                    for k in (
                        "@type",
                        "name",
                        "legalName",
                        "url",
                        "email",
                        "telephone",
                        "address",
                        "sameAs",
                    )
                    if k in item
                }
    return {}


def _format_address(addr: Any) -> str | None:
    if isinstance(addr, str):
        cleaned = " ".join(addr.split())
        return cleaned[:300] if cleaned else None
    if isinstance(addr, dict):
        parts = [
            str(addr[k]).strip()
            for k in (
                "streetAddress",
                "addressLocality",
                "addressRegion",
                "postalCode",
                "addressCountry",
            )
            if addr.get(k)
        ]
        return ", ".join(parts)[:300] if parts else None
    return None


def _normalize_tokens(value: str) -> set[str]:
    stop = {"inc", "llc", "ltd", "limited", "corp", "corporation", "plc", "co", "the"}
    tokens = set(re.findall(r"[a-z0-9]+", value.lower()))
    return {t for t in tokens - stop if len(t) > 1}


class WebsiteInvestigator:
    def __init__(
        self,
        net: PublicHTTP,
        tls_probe: TLSProbe | None = None,
    ):
        self.net = net
        self.tls_probe = tls_probe or default_tls_probe

    async def investigate(self, req: CompanyRequest) -> WebsiteReport:
        report = WebsiteReport(
            domain=req.domain,
            website=req.website,
            access_status="skipped",
        )
        if req.domain:
            await self._check_dns_and_rdap(req, report)

        if not req.website:
            return report

        try:
            url_str = str(target(req.website))
        except Failure as exc:
            report.access_status = exc.outcome.value
            return report

        parsed_home = urlparse(url_str)
        if parsed_home.scheme == "https" and report.dns_addresses:
            report.tls = await self.tls_probe(
                parsed_home.hostname or "", report.dns_addresses[0], 5
            )

        try:
            home = await self.net.get(url_str, {"text/html", "application/xhtml+xml"})
        except Failure as exc:
            report.access_status = exc.outcome.value
            report.pages.append(
                PageEvidence(
                    category="home",
                    url=url_str,
                    final_url=url_str,
                    access_status=exc.outcome.value,
                    content_hash=_sha256(f"{url_str}:{exc.outcome.value}"),
                    retrieved_at=datetime.now(UTC),
                )
            )
            return report

        report.access_status = Outcome.OK.value
        report.final_url = home.url
        report.http_status = home.status

        home_soup = BeautifulSoup(home.body, "html.parser")
        home_ev = self._extract_page("home", url_str, home.url, home.status, home_soup, report)
        report.pages.append(home_ev)
        report.page_coverage["home"] = "ok"

        if req.domain:
            await self._check_sitemap(home.url, report)

        candidates = self._discover_key_links(home.url, home_soup, report)
        seen_hashes: dict[str, str] = {home_ev.content_hash: home.url}
        fetched = 0
        for category, link in candidates.items():
            if fetched >= MAX_SUBPAGES:
                break
            fetched += 1
            try:
                sub = await self.net.get(link, {"text/html", "application/xhtml+xml"})
            except Failure as exc:
                report.page_coverage[category] = exc.outcome.value
                if exc.outcome in {Outcome.EMPTY, Outcome.UNAVAILABLE}:
                    report.broken_links.append(link)
                report.pages.append(
                    PageEvidence(
                        category=category,
                        url=link,
                        final_url=link,
                        access_status=exc.outcome.value,
                        content_hash=_sha256(f"{link}:{exc.outcome.value}"),
                        retrieved_at=datetime.now(UTC),
                    )
                )
                continue
            sub_soup = BeautifulSoup(sub.body, "html.parser")
            sub_ev = self._extract_page(
                category, link, sub.url, sub.status, sub_soup, report
            )
            report.pages.append(sub_ev)
            report.page_coverage[category] = "ok"
            if (
                sub_ev.content_hash in seen_hashes
                and sub.url != seen_hashes[sub_ev.content_hash]
            ):
                report.duplication_notes.append(
                    f"Page {sub.url} has identical content hash to {seen_hashes[sub_ev.content_hash]}"
                )
            else:
                seen_hashes[sub_ev.content_hash] = sub.url

        self._check_contradictions(req, home_soup, home.url, report)
        return report

    async def _check_dns_and_rdap(
        self, req: CompanyRequest, report: WebsiteReport
    ) -> None:
        if not req.domain:
            return
        try:
            report.dns_addresses = (await self.net.addresses(req.domain))[:16]
        except Failure:
            report.dns_addresses = []
        try:
            rdap_res, _ = await RDAP(self.net).fetch(req)
            if rdap_res.sources:
                report.rdap_registered_at = rdap_res.sources[0].fields.get(
                    "registered_at"
                )
        except Failure:
            pass

    async def _check_sitemap(self, base_url: str, report: WebsiteReport) -> None:
        parsed = urlparse(base_url)
        sitemap_url = f"{parsed.scheme}://{parsed.netloc}/sitemap.xml"
        try:
            page = await self.net.get(
                sitemap_url,
                {"application/xml", "text/xml", "text/plain"},
            )
            if len(page.body) > MAX_BYTES:
                return
            head = page.body[:4096].upper()
            if b"<!DOCTYPE" in head or b"<!ENTITY" in head:
                return
            root = ElementTree.fromstring(page.body)
            locs: list[str] = []
            for elem in root.iter():
                if elem.tag.endswith("loc") and elem.text:
                    locs.append(elem.text.strip())
                    if len(locs) >= 25:
                        break
            report.sitemap_urls = locs
        except (Failure, ElementTree.ParseError):
            pass

    def _discover_key_links(
        self, base_url: str, soup: BeautifulSoup, report: WebsiteReport
    ) -> dict[str, str]:
        base_host = (urlparse(base_url).hostname or "").lower()
        found: dict[str, str] = {}
        links: list[str] = []
        for anchor in soup.find_all("a", href=True):
            href = str(anchor["href"]).strip()
            if not href or href.startswith("#"):
                continue
            if href.lower().startswith("mailto:"):
                addr = href[7:].split("?")[0].strip()
                if addr and addr not in report.business_emails and len(report.business_emails) < 10:
                    report.business_emails.append(addr)
                continue
            if href.lower().startswith("tel:"):
                phone = href[4:].strip()
                if phone and phone not in report.business_phones and len(report.business_phones) < 10:
                    report.business_phones.append(phone)
                continue
            joined = urljoin(base_url, href)
            parsed = urlparse(joined)
            if parsed.scheme not in {"http", "https"}:
                continue
            host = (parsed.hostname or "").lower()
            if any(host == sd or host.endswith("." + sd) for sd in SOCIAL_DOMAINS):
                if joined not in report.social_profiles and len(report.social_profiles) < 15:
                    report.social_profiles.append(joined)
                continue
            if host == base_host or host.endswith("." + base_host):
                links.append(joined)

        for url in links + report.sitemap_urls:
            path = urlparse(url).path.lower()
            for category, keywords in PAGE_CATEGORIES.items():
                if category not in found and any(kw in path for kw in keywords):
                    found[category] = url
        return found

    def _extract_page(
        self,
        category: str,
        url: str,
        final_url: str,
        status: int,
        soup: BeautifulSoup,
        report: WebsiteReport,
    ) -> PageEvidence:
        if not report.organization_schema:
            org = _parse_json_ld(soup)
            if org:
                report.organization_schema = org
                for key in ("name", "legalName"):
                    val = org.get(key)
                    if isinstance(val, str) and val.strip() and val.strip() not in report.extracted_names:
                        report.extracted_names.append(val.strip())
                if isinstance(org.get("email"), str):
                    email = org["email"].strip()
                    if email and email not in report.business_emails:
                        report.business_emails.append(email)
                if isinstance(org.get("telephone"), str):
                    tel = org["telephone"].strip()
                    if tel and tel not in report.business_phones:
                        report.business_phones.append(tel)
                addr = _format_address(org.get("address"))
                if addr and addr not in report.business_addresses:
                    report.business_addresses.append(addr)
                same_as = org.get("sameAs")
                if isinstance(same_as, list):
                    for item in same_as:
                        if isinstance(item, str) and item not in report.social_profiles:
                            report.social_profiles.append(item)

        og_site = soup.find("meta", attrs={"property": "og:site_name"})
        if og_site and og_site.get("content"):
            name = str(og_site["content"]).strip()
            if name and name not in report.extracted_names:
                report.extracted_names.append(name)

        for addr_tag in soup.find_all("address"):
            formatted = " ".join(addr_tag.get_text(" ", strip=True).split())
            if formatted and formatted not in report.business_addresses and len(report.business_addresses) < 5:
                report.business_addresses.append(formatted[:300])

        clean = BeautifulSoup(str(soup), "html.parser")
        for element in clean(["script", "style", "template", "noscript"]):
            element.decompose()
        title = clean.title.get_text(" ", strip=True)[:300] if clean.title else ""
        text_body = " ".join(clean.stripped_strings)
        lowered = text_body.lower()

        for pattern in PLACEHOLDER_PATTERNS:
            if pattern in lowered and pattern not in report.placeholder_signals:
                report.placeholder_signals.append(pattern)

        for match in EMAIL_RE.findall(text_body):
            if match not in report.business_emails and len(report.business_emails) < 10:
                report.business_emails.append(match)

        for c_match in COPYRIGHT_RE.findall(text_body):
            cname = c_match.strip(" .,-")
            if cname and cname not in report.extracted_names and len(report.extracted_names) < 10:
                report.extracted_names.append(cname)

        excerpt = text_body[:4000]
        return PageEvidence(
            category=category,
            url=url,
            final_url=final_url,
            status=status,
            access_status=Outcome.OK.value,
            title=title,
            excerpt=excerpt,
            content_hash=_sha256(excerpt),
            retrieved_at=datetime.now(UTC),
        )

    def _check_contradictions(
        self,
        req: CompanyRequest,
        home_soup: BeautifulSoup,
        home_url: str,
        report: WebsiteReport,
    ) -> None:
        canonical = home_soup.find("link", attrs={"rel": "canonical"})
        if canonical and canonical.get("href"):
            can_url = str(canonical["href"]).strip()
            can_host = (urlparse(can_url).hostname or "").lower()
            home_host = (urlparse(home_url).hostname or "").lower()
            if can_host and home_host and can_host != home_host:
                report.duplication_notes.append(
                    f"Canonical link points to external host {can_host} ({can_url})"
                )

        submitted_tokens = _normalize_tokens(req.name)
        if submitted_tokens and report.extracted_names:
            extracted_tokens = set().union(
                *(_normalize_tokens(n) for n in report.extracted_names)
            )
            if extracted_tokens and not (submitted_tokens & extracted_tokens):
                report.contradictions.append(
                    f"Submitted name '{req.name}' shares no tokens with extracted site names {report.extracted_names[:3]}"
                )
