"""A3 Online presence and reputation specialist."""

import hashlib
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from urllib.parse import urlparse

from pydantic import BaseModel, Field

from app.agents.website import WebsiteReport
from app.providers.contracts import CompanyRequest, Outcome, Result, Source
from app.services.identity import normalize_company_name

HEADCOUNT_RE = re.compile(
    r"\b(\d{1,4}\s*[-–]\s*\d{1,5}|\d{1,5}\+?)\s+(?:employees|staff|team members|people)\b",
    re.IGNORECASE,
)
ALLEGATION_TERMS = ("alleged", "allegation", "accused", "lawsuit", "complaint", "scam", "fraud")

PLATFORM_HOSTS: dict[str, tuple[str, ...]] = {
    "linkedin": ("linkedin.com",),
    "facebook": ("facebook.com",),
    "x": ("x.com", "twitter.com"),
    "youtube": ("youtube.com",),
    "github": ("github.com",),
    "directory": ("crunchbase.com", "clutch.co", "g2.com", "glassdoor.com", "trustpilot.com"),
}


class SocialProfile(BaseModel):
    platform: str
    url: str
    origin: str  # "website_link" | "public_search"
    identity_matched: bool = True


class HeadcountObservation(BaseModel):
    range_text: str
    source_url: str
    observed_at: datetime
    limitation: str = "Self-reported or public snippet; not independently audited."


class ReputationMention(BaseModel):
    title: str
    url: str
    source_host: str
    excerpt: str
    is_allegation: bool = False
    independent_group_hash: str
    retrieved_at: datetime


class ReputationReport(BaseModel):
    access_status: str
    profiles: list[SocialProfile] = Field(default_factory=list)
    headcount: HeadcountObservation | None = None
    mentions: list[ReputationMention] = Field(default_factory=list)
    independent_source_count: int = 0
    syndicated_duplicate_count: int = 0
    excluded_collision_count: int = 0
    limitations: list[str] = Field(default_factory=list)


SearchFn = Callable[[CompanyRequest], Awaitable[Result]]


def _classify_platform(url: str) -> str | None:
    host = (urlparse(url).hostname or "").lower()
    for platform, domains in PLATFORM_HOSTS.items():
        if any(host == d or host.endswith("." + d) for d in domains):
            return platform
    return None


def _matches_company(company_name: str, domain: str | None, source: Source) -> bool:
    norm_target = normalize_company_name(company_name)
    tokens = {t for t in norm_target.split() if len(t) > 2}
    text = f"{source.title} {source.excerpt} {source.final_url}".lower()
    if domain and domain.lower() in text:
        return True
    if norm_target and norm_target in normalize_company_name(f"{source.title} {source.excerpt}"):
        return True
    return bool(tokens and all(tok in text for tok in tokens))


def _syndication_hash(title: str, excerpt: str) -> str:
    norm_title = " ".join(re.findall(r"[a-z0-9]+", title.lower()))
    norm_prefix = " ".join(re.findall(r"[a-z0-9]+", excerpt.lower())[:20])
    basis = norm_title if len(norm_title) > 12 else norm_prefix
    return hashlib.sha256(basis.encode()).hexdigest()[:16]


class ReputationInvestigator:
    def __init__(self, search_fn: SearchFn | None = None):
        self.search_fn = search_fn

    async def investigate(
        self, req: CompanyRequest, web: WebsiteReport
    ) -> ReputationReport:
        report = ReputationReport(
            access_status="website_only",
            limitations=[
                "Login-gated social platforms and private reviews are not accessed; no individual employee profiling performed."
            ],
        )
        seen_urls: set[str] = set()
        for url in web.social_profiles:
            platform = _classify_platform(url) or "social"
            if url not in seen_urls:
                seen_urls.add(url)
                report.profiles.append(
                    SocialProfile(
                        platform=platform,
                        url=url,
                        origin="website_link",
                        identity_matched=True,
                    )
                )

        if self.search_fn is None:
            return report

        search_res = await self.search_fn(req)
        report.access_status = search_res.outcome.value
        if search_res.outcome != Outcome.OK:
            report.limitations.append(
                f"Bounded public search returned {search_res.outcome.value}."
            )
            return report

        seen_groups: set[str] = set()
        for src in search_res.sources:
            if not _matches_company(req.name, req.domain, src):
                report.excluded_collision_count += 1
                continue

            url_str = str(src.final_url)
            matched_platform = _classify_platform(url_str)
            if matched_platform and url_str not in seen_urls:
                seen_urls.add(url_str)
                report.profiles.append(
                    SocialProfile(
                        platform=matched_platform,
                        url=url_str,
                        origin="public_search",
                        identity_matched=True,
                    )
                )

            if report.headcount is None:
                hc_match = HEADCOUNT_RE.search(src.excerpt)
                if hc_match:
                    report.headcount = HeadcountObservation(
                        range_text=hc_match.group(1).strip(),
                        source_url=url_str,
                        observed_at=src.retrieved_at,
                    )

            group_hash = _syndication_hash(src.title, src.excerpt)
            if group_hash in seen_groups:
                report.syndicated_duplicate_count += 1
                continue
            seen_groups.add(group_hash)

            lower_text = f"{src.title} {src.excerpt}".lower()
            is_allegation = any(term in lower_text for term in ALLEGATION_TERMS)
            report.mentions.append(
                ReputationMention(
                    title=src.title,
                    url=url_str,
                    source_host=(urlparse(url_str).hostname or "").lower(),
                    excerpt=src.excerpt[:500],
                    is_allegation=is_allegation,
                    independent_group_hash=group_hash,
                    retrieved_at=src.retrieved_at if src.retrieved_at else datetime.now(UTC),
                )
            )

        report.independent_source_count = len(seen_groups)
        return report
