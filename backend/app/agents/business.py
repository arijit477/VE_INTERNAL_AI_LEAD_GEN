"""A4 Business activity and credibility specialist."""

import re
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.agents.legal import LegalReport
from app.agents.reputation import ReputationReport
from app.agents.website import WebsiteReport
from app.providers.contracts import CompanyRequest
from app.providers.llm.providers import (
    DisabledLLMProvider,
    EvidenceSnippet,
    LLMProvider,
    validate_citations,
)

TECH_SIGNALS = (
    "python",
    "typescript",
    "react",
    "aws",
    "azure",
    "gcp",
    "kubernetes",
    "docker",
    "postgres",
    "ai",
    "llm",
    "rag",
    "chatbot",
    "data engineering",
    "devops",
)
INDUSTRY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Software & SaaS": ("software", "saas", "platform", "cloud", "api", "app"),
    "FinTech & Financial Services": ("fintech", "payments", "banking", "finance", "lending"),
    "Healthcare & MedTech": ("healthcare", "medical", "clinical", "patient", "telehealth"),
    "E-Commerce & Retail": ("ecommerce", "retail", "storefront", "checkout", "marketplace"),
    "Professional & Consulting Services": ("consulting", "advisory", "agency", "outsourcing"),
}
B2B_KEYWORDS = ("enterprise", "b2b", "clients", "businesses", "teams", "saas", "organizations")
B2C_KEYWORDS = ("consumers", "shoppers", "b2c", "personal", "individuals")


class ExtractedClaim(BaseModel):
    subject_entity: str
    field: str
    normalized_value: str | None = None
    original_value: str | None = None
    status: str  # verified|corroborated|self_reported|inferred|conflicting|unverified|source_unavailable
    supporting_evidence_ids: list[UUID] = Field(default_factory=list)
    contradicting_evidence_ids: list[UUID] = Field(default_factory=list)
    rationale: str
    extraction_model: str = "deterministic-v1"


class BusinessActivityReport(BaseModel):
    industries: list[str] = Field(default_factory=list)
    business_model: str = "unknown"  # B2B | B2C | B2B2C | unknown
    offerings: list[str] = Field(default_factory=list)
    technology_signals: list[str] = Field(default_factory=list)
    geographic_footprint: list[str] = Field(default_factory=list)
    hiring_evidence: bool = False
    case_studies_present: bool = False
    claims: list[ExtractedClaim] = Field(default_factory=list)


LLMClient = LLMProvider


class BusinessActivityInvestigator:
    def __init__(self, llm: LLMClient | None = None):
        self.llm = llm or DisabledLLMProvider()

    async def investigate(
        self,
        req: CompanyRequest,
        web: WebsiteReport,
        legal: LegalReport,
        rep: ReputationReport,
        snippets: list[EvidenceSnippet],
    ) -> BusinessActivityReport:
        report = BusinessActivityReport()
        allowed_ids = {s.evidence_id for s in snippets}
        web_ids = [s.evidence_id for s in snippets if s.source_type.startswith("website_")]
        reg_ids = [s.evidence_id for s in snippets if s.source_type == "registry_record"]

        combined_text = " ".join(
            p.excerpt for p in web.pages if p.access_status == "ok"
        ).lower()

        for industry, keywords in INDUSTRY_KEYWORDS.items():
            if any(re.search(rf"\b{re.escape(kw)}\b", combined_text) for kw in keywords):
                report.industries.append(industry)

        has_b2b = any(kw in combined_text for kw in B2B_KEYWORDS)
        has_b2c = any(kw in combined_text for kw in B2C_KEYWORDS)
        if has_b2b and has_b2c:
            report.business_model = "B2B2C"
        elif has_b2b:
            report.business_model = "B2B"
        elif has_b2c:
            report.business_model = "B2C"

        for tech in TECH_SIGNALS:
            if re.search(rf"\b{re.escape(tech)}\b", combined_text):
                report.technology_signals.append(tech)

        if "careers" in combined_text or "hiring" in combined_text or "open roles" in combined_text:
            report.hiring_evidence = True
        if web.page_coverage.get("portfolio") == "ok" or "case study" in combined_text:
            report.case_studies_present = True

        for addr in web.business_addresses:
            if addr not in report.geographic_footprint:
                report.geographic_footprint.append(addr)
        if (
            legal.primary_record
            and legal.primary_record.registered_address
            and legal.primary_record.registered_address not in report.geographic_footprint
        ):
            report.geographic_footprint.append(legal.primary_record.registered_address)

        if legal.primary_record and reg_ids:
            report.claims.append(
                ExtractedClaim(
                    subject_entity=req.name,
                    field="legal_name",
                    normalized_value=legal.primary_record.legal_name,
                    original_value=legal.primary_record.legal_name,
                    status="verified",
                    supporting_evidence_ids=reg_ids[:1],
                    rationale=f"Matched in {legal.primary_record.provider} ({legal.primary_record.registration_number}).",
                )
            )
            if legal.primary_record.status:
                report.claims.append(
                    ExtractedClaim(
                        subject_entity=req.name,
                        field="registration_status",
                        normalized_value=legal.primary_record.status,
                        original_value=legal.primary_record.status,
                        status="verified",
                        supporting_evidence_ids=reg_ids[:1],
                        rationale=f"Official status reported by {legal.primary_record.provider}.",
                    )
                )

        if report.industries and web_ids:
            report.claims.append(
                ExtractedClaim(
                    subject_entity=req.name,
                    field="industry_classification",
                    normalized_value=", ".join(report.industries),
                    original_value=", ".join(report.industries),
                    status="self_reported",
                    supporting_evidence_ids=web_ids[:2],
                    rationale="Derived from company website content (self-reported).",
                )
            )

        if report.technology_signals and web_ids:
            report.claims.append(
                ExtractedClaim(
                    subject_entity=req.name,
                    field="technology_signals",
                    normalized_value=", ".join(report.technology_signals),
                    original_value=", ".join(report.technology_signals),
                    status="self_reported",
                    supporting_evidence_ids=web_ids[:2],
                    rationale="Public technology keywords observed on company website.",
                )
            )

        if web.contradictions and web_ids:
            report.claims.append(
                ExtractedClaim(
                    subject_entity=req.name,
                    field="brand_name_consistency",
                    normalized_value="conflicting",
                    original_value="; ".join(web.extracted_names[:3]),
                    status="conflicting",
                    contradicting_evidence_ids=web_ids[:1],
                    rationale="; ".join(web.contradictions),
                )
            )

        if rep.headcount:
            hc_ids = [s.evidence_id for s in snippets if s.url == rep.headcount.source_url]
            if hc_ids:
                report.claims.append(
                    ExtractedClaim(
                        subject_entity=req.name,
                        field="public_headcount_range",
                        normalized_value=rep.headcount.range_text,
                        original_value=rep.headcount.range_text,
                        status="self_reported",
                        supporting_evidence_ids=hc_ids[:1],
                        rationale=rep.headcount.limitation,
                    )
                )

        if self.llm.available() and snippets:
            await self._enrich_with_llm(req.name, snippets, allowed_ids, report)

        return report

    async def _enrich_with_llm(
        self,
        company_name: str,
        snippets: list[EvidenceSnippet],
        allowed_ids: set[UUID],
        report: BusinessActivityReport,
    ) -> None:
        schema: dict[str, object] = {
            "offerings": ["string"],
            "claims": [
                {
                    "field": "string",
                    "value": "string",
                    "status": "self_reported|corroborated|inferred",
                    "evidence_ids": ["uuid"],
                    "rationale": "string",
                }
            ],
        }
        raw = await self.llm.extract_from_snippets(snippets, schema)
        offerings = raw.get("offerings")
        if isinstance(offerings, list):
            for item in offerings[:8]:
                if isinstance(item, str) and item.strip() and item.strip() not in report.offerings:
                    report.offerings.append(item.strip()[:150])

        raw_claims: Any = raw.get("claims")
        if not isinstance(raw_claims, list):
            return
        for item in raw_claims[:10]:
            if not isinstance(item, dict):
                continue
            cited = validate_citations(
                [str(x) for x in item.get("evidence_ids", [])]
                if isinstance(item.get("evidence_ids"), list)
                else [],
                allowed_ids,
            )
            # Reject any LLM claim that lacks a valid DB/snippet evidence citation.
            if not cited:
                continue
            field = str(item.get("field", "")).strip()[:80]
            val = str(item.get("value", "")).strip()[:300]
            if not field or not val:
                continue
            status = str(item.get("status", "inferred")).strip()
            if status not in {"self_reported", "corroborated", "inferred"}:
                status = "inferred"
            model_used = str(getattr(self.llm, "last_used_name", self.llm.name))
            report.claims.append(
                ExtractedClaim(
                    subject_entity=company_name,
                    field=field,
                    normalized_value=val,
                    original_value=val,
                    status=status,
                    supporting_evidence_ids=cited,
                    rationale=str(item.get("rationale", "Extracted from cited evidence."))[:400],
                    extraction_model=model_used,
                )
            )
