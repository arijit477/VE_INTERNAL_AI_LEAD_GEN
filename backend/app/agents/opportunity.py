"""A6 VE service-fit and lead opportunity specialist."""

import re
from uuid import UUID

from pydantic import BaseModel, Field

from app.agents.business import BusinessActivityReport
from app.agents.website import WebsiteReport
from app.providers.llm.providers import EvidenceSnippet


class CatalogueService(BaseModel):
    slug: str
    name: str
    description: str
    keywords: list[str]
    question: str


DEFAULT_VE_CATALOGUE: list[CatalogueService] = [
    CatalogueService(
        slug="dedicated-developers",
        name="Dedicated Developers",
        description="Full-time embedded software engineers",
        keywords=["software", "engineering", "developer", "backend", "frontend", "fullstack", "api"],
        question="Which core engineering backlogs or product roadmaps need dedicated capacity?",
    ),
    CatalogueService(
        slug="staff-augmentation",
        name="Staff Augmentation",
        description="Flexible technical talent scaling",
        keywords=["hiring", "scaling", "team", "staff", "augmentation", "capacity", "careers"],
        question="Are you looking to augment existing internal squads or build a standalone pod?",
    ),
    CatalogueService(
        slug="ai-agents-chatbots",
        name="AI Agents & Chatbots",
        description="Conversational AI and autonomous agent workflows",
        keywords=["ai", "agent", "chatbot", "llm", "assistant", "support", "copilot"],
        question="Which customer or internal workflows are candidates for AI agent automation?",
    ),
    CatalogueService(
        slug="rag-document-automation",
        name="RAG & Document Automation",
        description="Knowledge retrieval and document processing pipelines",
        keywords=["rag", "document", "pdf", "ocr", "knowledge", "search", "compliance"],
        question="What volume and format of documents or knowledge bases need automated retrieval?",
    ),
    CatalogueService(
        slug="web-mobile-development",
        name="Web & Mobile Development",
        description="Modern web applications and iOS/Android apps",
        keywords=["web", "mobile", "react", "ios", "android", "portal", "ecommerce", "app"],
        question="Are there upcoming web portal or mobile app releases requiring dedicated delivery?",
    ),
    CatalogueService(
        slug="qa-testing",
        name="QA & Test Automation",
        description="Automated testing, reliability and QA engineering",
        keywords=["qa", "testing", "automation", "playwright", "selenium", "quality"],
        question="How is regression and end-to-end testing currently handled before releases?",
    ),
    CatalogueService(
        slug="cloud-devops",
        name="Cloud & DevOps",
        description="Cloud infrastructure, CI/CD, Kubernetes and SRE",
        keywords=["cloud", "aws", "gcp", "azure", "devops", "kubernetes", "docker", "sre"],
        question="What cloud reliability, CI/CD, or infrastructure modernization goals are prioritized?",
    ),
    CatalogueService(
        slug="analytics-bi",
        name="Analytics & BI",
        description="Business intelligence dashboards and reporting",
        keywords=["analytics", "bi", "dashboard", "reporting", "tableau", "powerbi"],
        question="Which executive or operational reporting gaps are slowing down decisions?",
    ),
    CatalogueService(
        slug="data-engineering",
        name="Data Engineering",
        description="ETL/ELT pipelines, warehousing and data platforms",
        keywords=["data", "etl", "elt", "warehouse", "spark", "bigquery", "snowflake", "pipeline"],
        question="What source systems need reliable ingestion into your analytics warehouse?",
    ),
    CatalogueService(
        slug="rpa",
        name="Robotic Process Automation",
        description="Workflow and back-office process automation",
        keywords=["rpa", "automation", "workflow", "erp", "invoice", "backoffice"],
        question="Which repetitive back-office or ERP workflows are still handled manually?",
    ),
    CatalogueService(
        slug="virtual-assistants",
        name="Virtual Assistants",
        description="Dedicated remote operations and admin support",
        keywords=["assistant", "operations", "admin", "scheduling", "crm", "back-office"],
        question="Would dedicated remote operations or administrative support free up core leadership?",
    ),
]


class ServiceOpportunity(BaseModel):
    service_slug: str
    service_name: str
    priority: str  # high | medium | low
    is_explicit_need: bool
    rationale: str
    discovery_questions: list[str] = Field(default_factory=list)
    evidence_ids: list[UUID] = Field(default_factory=list)
    uncertainty: str = (
        "Budget, purchasing authority, outsourcing intent, and contract length "
        "are unconfirmed and must be validated in discovery."
    )


class OpportunityReport(BaseModel):
    opportunities: list[ServiceOpportunity] = Field(default_factory=list)
    disclaimer: str = (
        "Sales hypotheses are separate from credibility judgments and do not assume "
        "budget, purchasing authority, or outsourcing intent."
    )


def _match_keywords(text: str, keywords: list[str]) -> list[str]:
    lowered = text.lower()
    return [
        kw
        for kw in keywords
        if re.search(rf"\b{re.escape(kw.lower())}\b", lowered)
    ]


class OpportunityInvestigator:
    def __init__(self, catalogue: list[CatalogueService] | None = None):
        self.catalogue = catalogue or DEFAULT_VE_CATALOGUE

    def investigate(
        self,
        inquiry_summary: str | None,
        web: WebsiteReport,
        business: BusinessActivityReport,
        snippets: list[EvidenceSnippet],
    ) -> OpportunityReport:
        inquiry_text = inquiry_summary or ""
        web_text = " ".join(
            [
                *(p.excerpt for p in web.pages if p.access_status == "ok"),
                *business.technology_signals,
                *business.industries,
                *business.offerings,
            ]
        )
        web_ids = [s.evidence_id for s in snippets if s.source_type.startswith("website_")][:2]

        opportunities: list[ServiceOpportunity] = []
        for svc in self.catalogue:
            explicit_hits = _match_keywords(inquiry_text, svc.keywords)
            inferred_hits = _match_keywords(web_text, svc.keywords)

            if explicit_hits:
                opportunities.append(
                    ServiceOpportunity(
                        service_slug=svc.slug,
                        service_name=svc.name,
                        priority="high",
                        is_explicit_need=True,
                        rationale=(
                            f"Explicit inbound inquiry alignment on keywords: {', '.join(explicit_hits[:4])}."
                        ),
                        discovery_questions=[svc.question],
                        evidence_ids=web_ids,
                    )
                )
            elif len(inferred_hits) >= 2 or (
                svc.slug == "staff-augmentation" and business.hiring_evidence
            ):
                reason = (
                    "Hypothesis: public hiring signals suggest potential team scaling needs."
                    if svc.slug == "staff-augmentation" and business.hiring_evidence and not inferred_hits
                    else f"Hypothesis: public website/tech signals mention {', '.join(inferred_hits[:4])}."
                )
                opportunities.append(
                    ServiceOpportunity(
                        service_slug=svc.slug,
                        service_name=svc.name,
                        priority="medium" if len(inferred_hits) >= 2 else "low",
                        is_explicit_need=False,
                        rationale=reason,
                        discovery_questions=[svc.question],
                        evidence_ids=web_ids,
                    )
                )

        opportunities.sort(
            key=lambda item: (
                0 if item.is_explicit_need else 1,
                {"high": 0, "medium": 1, "low": 2}.get(item.priority, 3),
            )
        )
        return OpportunityReport(opportunities=opportunities[:6])
