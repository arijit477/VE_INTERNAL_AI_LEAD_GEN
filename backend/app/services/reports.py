"""Structured JSON report builder with escaped Markdown and ReportLab PDF export."""

import html
from datetime import UTC, datetime
from io import BytesIO
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field
from reportlab.lib import colors  # type: ignore[import-untyped]
from reportlab.lib.pagesizes import LETTER  # type: ignore[import-untyped]
from reportlab.lib.styles import getSampleStyleSheet  # type: ignore[import-untyped]
from reportlab.platypus import (  # type: ignore[import-untyped]
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.agents.business import BusinessActivityReport
from app.agents.legal import LegalReport
from app.agents.opportunity import OpportunityReport
from app.agents.reputation import ReputationReport
from app.agents.risk import RiskReport
from app.agents.website import WebsiteReport
from app.providers.llm.providers import EvidenceSnippet
from app.services.scoring import ScorecardResult

REPORT_VERSION = "1.0.0"


class ReferenceEntry(BaseModel):
    evidence_id: UUID
    source_type: str
    url: str
    title: str


class ReportDocument(BaseModel):
    report_version: str = REPORT_VERSION
    generated_at: datetime
    job_id: UUID
    company_id: UUID
    company_name: str
    executive_summary: str
    identity_and_registry: dict[str, Any]
    domain_and_website: dict[str, Any]
    reputation: dict[str, Any]
    business_model: dict[str, Any]
    warning_signs: dict[str, Any]
    opportunities: dict[str, Any]
    scores_and_rationale: ScorecardResult
    recommendation: dict[str, str]
    source_coverage_gaps: list[str] = Field(default_factory=list)
    reference_index: list[ReferenceEntry] = Field(default_factory=list)


def _escape(value: object) -> str:
    return html.escape(str(value), quote=True)


def build_report(
    *,
    job_id: UUID,
    company_id: UUID,
    company_name: str,
    web: WebsiteReport,
    legal: LegalReport,
    rep: ReputationReport,
    biz: BusinessActivityReport,
    risk: RiskReport,
    opp: OpportunityReport,
    scorecard: ScorecardResult,
    snippets: list[EvidenceSnippet],
) -> ReportDocument:
    allowed = {s.evidence_id for s in snippets}
    # Enforce citation integrity across all report sections.
    cleaned_claims = []
    for claim in biz.claims:
        c = claim.model_copy(
            update={
                "supporting_evidence_ids": [
                    eid for eid in claim.supporting_evidence_ids if eid in allowed
                ],
                "contradicting_evidence_ids": [
                    eid for eid in claim.contradicting_evidence_ids if eid in allowed
                ],
            }
        )
        cleaned_claims.append(c.model_dump(mode="json"))

    cleaned_flags = []
    for flag in risk.flags:
        f = flag.model_copy(
            update={"evidence_ids": [eid for eid in flag.evidence_ids if eid in allowed]}
        )
        cleaned_flags.append(f.model_dump(mode="json"))

    cleaned_opps = []
    for item in opp.opportunities:
        o = item.model_copy(
            update={"evidence_ids": [eid for eid in item.evidence_ids if eid in allowed]}
        )
        cleaned_opps.append(o.model_dump(mode="json"))

    ver_txt = (
        f"{scorecard.verification_score}/100"
        if scorecard.verification_score is not None
        else "unknown"
    )
    risk_txt = (
        f"{scorecard.risk_score}/100" if scorecard.risk_score is not None else "unknown"
    )
    opp_txt = (
        f"{scorecard.opportunity_score}/100"
        if scorecard.opportunity_score is not None
        else "unknown"
    )
    exec_summary = (
        f"{company_name}: registry outcome={legal.overall_outcome.value}, "
        f"website={web.access_status}, verification={ver_txt}, risk={risk_txt}, "
        f"opportunity={opp_txt}, routing={scorecard.routing}. "
        "Decision support only; estimates and hypotheses are labeled separately from verified facts."
    )

    primary = legal.primary_record
    return ReportDocument(
        generated_at=datetime.now(UTC),
        job_id=job_id,
        company_id=company_id,
        company_name=company_name,
        executive_summary=exec_summary,
        identity_and_registry={
            "overall_outcome": legal.overall_outcome.value,
            "legal_name": primary.legal_name if primary else None,
            "registration_number": primary.registration_number if primary else None,
            "status": primary.status if primary else None,
            "match_confidence": legal.match_confidence,
            "discrepancies": legal.discrepancies,
            "coverage_notes": legal.coverage_notes,
        },
        domain_and_website={
            "domain": web.domain,
            "website": web.website,
            "access_status": web.access_status,
            "tls_valid": web.tls.valid if web.tls else None,
            "rdap_registered_at": web.rdap_registered_at,
            "page_coverage": web.page_coverage,
            "placeholder_signals": web.placeholder_signals,
            "broken_links": web.broken_links,
            "credibility_note": web.credibility_note,
        },
        reputation={
            "access_status": rep.access_status,
            "profiles": [p.model_dump(mode="json") for p in rep.profiles],
            "headcount": rep.headcount.model_dump(mode="json") if rep.headcount else None,
            "independent_source_count": rep.independent_source_count,
            "syndicated_duplicate_count": rep.syndicated_duplicate_count,
            "limitations": rep.limitations,
        },
        business_model={
            "industries": biz.industries,
            "business_model": biz.business_model,
            "technology_signals": biz.technology_signals,
            "geographic_footprint": biz.geographic_footprint,
            "claims": cleaned_claims,
        },
        warning_signs={
            "requires_escalation": risk.requires_escalation,
            "flags": cleaned_flags,
            "absence_note": risk.absence_note,
        },
        opportunities={
            "items": cleaned_opps,
            "disclaimer": opp.disclaimer,
        },
        scores_and_rationale=scorecard,
        recommendation={
            "routing": scorecard.routing,
            "reason": scorecard.routing_reason,
        },
        source_coverage_gaps=scorecard.coverage_gaps,
        reference_index=[
            ReferenceEntry(
                evidence_id=s.evidence_id,
                source_type=s.source_type,
                url=s.url,
                title=s.title,
            )
            for s in snippets
        ],
    )


def render_markdown(doc: ReportDocument) -> str:
    sc = doc.scores_and_rationale
    lines = [
        f"# VE Intelligence Report: {_escape(doc.company_name)}",
        "",
        f"- **Report version**: `{doc.report_version}` (Scoring `{sc.scoring_version}`)",
        f"- **Generated at**: {doc.generated_at.isoformat()}",
        f"- **Job ID**: `{doc.job_id}`",
        "",
        "## 1. Executive Summary",
        _escape(doc.executive_summary),
        "",
        "## 2. Identity & Legal Registry",
        f"- Outcome: `{_escape(doc.identity_and_registry.get('overall_outcome'))}`",
        f"- Legal Name: {_escape(doc.identity_and_registry.get('legal_name') or 'Unknown')}",
        f"- Registration Number: {_escape(doc.identity_and_registry.get('registration_number') or 'Unknown')}",
        f"- Match Confidence: {doc.identity_and_registry.get('match_confidence')}",
        "",
        "## 3. Domain & Website",
        f"- Website: {_escape(doc.domain_and_website.get('website') or 'None')}",
        f"- Access Status: `{_escape(doc.domain_and_website.get('access_status'))}`",
        f"- RDAP Registered: {_escape(doc.domain_and_website.get('rdap_registered_at') or 'Unknown')}",
        f"- Note: {_escape(doc.domain_and_website.get('credibility_note'))}",
        "",
        "## 4. Online Reputation",
        f"- Profiles discovered: {len(doc.reputation.get('profiles', []))}",
        f"- Independent sources: {doc.reputation.get('independent_source_count', 0)}",
        "",
        "## 5. Business Model & Claims",
        f"- Business Model: {_escape(doc.business_model.get('business_model'))}",
        f"- Industries: {_escape(', '.join(doc.business_model.get('industries', [])) or 'Unknown')}",
    ]
    for claim in doc.business_model.get("claims", []):
        cites = ", ".join(str(x) for x in claim.get("supporting_evidence_ids", []))
        lines.append(
            f"  - [{_escape(claim['status'])}] **{_escape(claim['field'])}**: "
            f"{_escape(claim['normalized_value'])} (evidence: `{cites or 'none'}`)"
        )

    lines.extend(["", "## 6. Warning Signs"])
    for flag in doc.warning_signs.get("flags", []):
        lines.append(
            f"- [{_escape(flag['severity']).upper()}] `{_escape(flag['rule_id'])}`: "
            f"{_escape(flag['title'])} — {_escape(flag['explanation'])}"
        )
    lines.append(f"- {_escape(doc.warning_signs.get('absence_note'))}")

    lines.extend(["", "## 7. VE Service Opportunities"])
    for item in doc.opportunities.get("items", []):
        kind = "Explicit Need" if item.get("is_explicit_need") else "Hypothesis"
        lines.append(
            f"- [{kind} | {_escape(item['priority'])}] **{_escape(item['service_name'])}**: "
            f"{_escape(item['rationale'])}"
        )

    lines.extend(
        [
            "",
            "## 8. Three Scores & Rationale",
            f"- Verification Confidence: {sc.verification_score if sc.verification_score is not None else 'Unknown'}",
            f"- Risk Score: {sc.risk_score if sc.risk_score is not None else 'Unknown'}",
            f"- Opportunity Score: {sc.opportunity_score if sc.opportunity_score is not None else 'Unknown'}",
            f"- Coverage Ratio: {sc.coverage_ratio}",
            "",
            "## 9. Recommendation",
            f"- Routing: `{_escape(doc.recommendation['routing'])}` — {_escape(doc.recommendation['reason'])}",
            "",
            "## 10. Source Coverage Gaps",
        ]
    )
    if doc.source_coverage_gaps:
        for gap in doc.source_coverage_gaps:
            lines.append(f"- {_escape(gap)}")
    else:
        lines.append("- None")

    lines.extend(["", "## 11. Reference Index"])
    for ref in doc.reference_index:
        lines.append(
            f"- `{ref.evidence_id}` [{_escape(ref.source_type)}] {_escape(ref.title)} — {_escape(ref.url)}"
        )
    return "\n".join(lines) + "\n"


def render_pdf(doc: ReportDocument) -> bytes:
    buf = BytesIO()
    pdf = SimpleDocTemplate(
        buf,
        pagesize=LETTER,
        leftMargin=48,
        rightMargin=48,
        topMargin=48,
        bottomMargin=48,
        title=f"VE Intelligence Report - {doc.company_name}",
    )
    styles = getSampleStyleSheet()
    story: list[Any] = [
        Paragraph(
            f"VE Intelligence Report: {_escape(doc.company_name)}", styles["Title"]
        ),
        Paragraph(
            f"Report v{doc.report_version} | Scoring v{doc.scores_and_rationale.scoring_version} | "
            f"Generated {doc.generated_at.strftime('%Y-%m-%d %H:%M UTC')}",
            styles["Normal"],
        ),
        Spacer(1, 12),
        Paragraph("Executive Summary", styles["Heading2"]),
        Paragraph(_escape(doc.executive_summary), styles["Normal"]),
        Spacer(1, 10),
        Paragraph("Scores & Routing", styles["Heading2"]),
    ]

    sc = doc.scores_and_rationale
    score_rows = [
        ["Metric", "Value", "Notes"],
        [
            "Verification Confidence",
            str(sc.verification_score) if sc.verification_score is not None else "Unknown",
            f"Coverage {int(sc.coverage_ratio * 100)}%",
        ],
        [
            "Risk Score",
            str(sc.risk_score) if sc.risk_score is not None else "Unknown",
            f"{len(doc.warning_signs.get('flags', []))} flag(s)",
        ],
        [
            "Opportunity Score",
            str(sc.opportunity_score) if sc.opportunity_score is not None else "Unknown",
            f"{len(doc.opportunities.get('items', []))} service match(es)",
        ],
        ["Routing", _escape(sc.routing), _escape(sc.routing_reason)],
    ]
    score_table = Table(score_rows, colWidths=[150, 100, 260])
    score_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    story.extend([score_table, Spacer(1, 12)])

    story.append(Paragraph("Identity & Registry", styles["Heading2"]))
    story.append(
        Paragraph(
            f"Outcome: {_escape(doc.identity_and_registry.get('overall_outcome'))} | "
            f"Legal Name: {_escape(doc.identity_and_registry.get('legal_name') or 'Unknown')} | "
            f"Reg #: {_escape(doc.identity_and_registry.get('registration_number') or 'Unknown')}",
            styles["Normal"],
        )
    )
    story.append(Spacer(1, 10))

    story.append(Paragraph("Warning Signs", styles["Heading2"]))
    flags = doc.warning_signs.get("flags", [])
    if flags:
        for flag in flags:
            story.append(
                Paragraph(
                    f"[{_escape(flag['severity']).upper()}] {_escape(flag['rule_id'])}: "
                    f"{_escape(flag['title'])} — {_escape(flag['explanation'])}",
                    styles["Normal"],
                )
            )
    else:
        story.append(Paragraph("No risk flags recorded.", styles["Normal"]))
    story.append(Spacer(1, 10))

    story.append(Paragraph("VE Service Opportunities", styles["Heading2"]))
    opps = doc.opportunities.get("items", [])
    if opps:
        for item in opps:
            kind = "Explicit" if item.get("is_explicit_need") else "Hypothesis"
            story.append(
                Paragraph(
                    f"[{kind} | {_escape(item['priority'])}] {_escape(item['service_name'])}: "
                    f"{_escape(item['rationale'])}",
                    styles["Normal"],
                )
            )
    else:
        story.append(Paragraph("No service opportunities identified.", styles["Normal"]))
    story.append(Spacer(1, 10))

    story.append(Paragraph("Reference Index", styles["Heading2"]))
    for ref in doc.reference_index:
        story.append(
            Paragraph(
                f"{ref.evidence_id} [{_escape(ref.source_type)}] {_escape(ref.title)} ({_escape(ref.url)})",
                styles["Normal"],
            )
        )

    def _page_number(canvas: Any, _doc: Any) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.drawRightString(564, 24, f"Page {canvas.getPageNumber()}")
        canvas.restoreState()

    pdf.build(story, onFirstPage=_page_number, onLaterPages=_page_number)
    return buf.getvalue()
