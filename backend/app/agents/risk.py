"""A5 Deterministic risk investigation rule engine."""

from datetime import UTC, datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.agents.legal import LegalReport
from app.agents.reputation import ReputationReport
from app.agents.website import WebsiteReport
from app.providers.llm.providers import EvidenceSnippet
from app.providers.registry.contracts import RegistryOutcome

RULE_VERSION = "1.0.0"


class RiskFlag(BaseModel):
    rule_id: str
    rule_version: str = RULE_VERSION
    severity: str  # critical | high | medium | low | info
    title: str
    explanation: str
    evidence_ids: list[UUID] = Field(default_factory=list)
    observed_at: datetime
    remediation: str
    escalate: bool = False


class RiskReport(BaseModel):
    flags: list[RiskFlag] = Field(default_factory=list)
    requires_escalation: bool = False
    sources_checked: list[str] = Field(default_factory=list)
    absence_note: str = (
        "Absence of warnings is limited strictly to the public sources checked; "
        "missing evidence never implies fraud."
    )


def _parse_iso_date(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        cleaned = raw.replace("Z", "+00:00")
        dt = datetime.fromisoformat(cleaned)
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except ValueError:
        return None


class RiskInvestigator:
    def investigate(
        self,
        web: WebsiteReport,
        legal: LegalReport,
        rep: ReputationReport,
        snippets: list[EvidenceSnippet],
    ) -> RiskReport:
        now = datetime.now(UTC)
        flags: list[RiskFlag] = []
        web_ids = [s.evidence_id for s in snippets if s.source_type.startswith("website_")][:2]
        reg_ids = [s.evidence_id for s in snippets if s.source_type == "registry_record"][:2]

        sources_checked: list[str] = []
        if web.website:
            sources_checked.append(f"website:{web.access_status}")
        for lookup in legal.lookups:
            sources_checked.append(f"{lookup.provider}:{lookup.outcome.value}")
        if legal.warning_check_status != "not_applicable":
            sources_checked.append(f"fca_warnings:{legal.warning_check_status}")
        sources_checked.append(f"reputation:{rep.access_status}")

        # 1. Exact entity match on official regulatory warning list
        for warning in legal.warnings:
            flags.append(
                RiskFlag(
                    rule_id="RISK-REG-WARN-001",
                    severity="critical",
                    title=f"Official regulatory warning matched ({warning.source})",
                    explanation=(
                        f"Exact entity name match '{warning.matched_name}' found on "
                        f"{warning.source}: {warning.title} ({warning.url})."
                    ),
                    evidence_ids=reg_ids,
                    observed_at=now,
                    remediation="Escalate to compliance/analyst review before any commercial engagement.",
                    escalate=True,
                )
            )

        # 2. Inactive/dissolved registry status
        inactive = [d for d in legal.discrepancies if d.startswith("registry_status_inactive:")]
        if inactive:
            flags.append(
                RiskFlag(
                    rule_id="RISK-REG-STATUS-002",
                    severity="high",
                    title="Inactive or dissolved official registry status",
                    explanation=f"Matched registry record reports non-active status ({inactive[0]}).",
                    evidence_ids=reg_ids,
                    observed_at=now,
                    remediation="Verify whether the lead operates under a successor or parent entity.",
                    escalate=False,
                )
            )

        # 3. Ambiguous registry identity
        if legal.overall_outcome == RegistryOutcome.AMBIGUOUS or legal.ambiguous:
            flags.append(
                RiskFlag(
                    rule_id="RISK-ID-AMBIG-003",
                    severity="medium",
                    title="Ambiguous company registry identity",
                    explanation="Multiple distinct registry candidates matched with similar confidence.",
                    evidence_ids=reg_ids,
                    observed_at=now,
                    remediation="Analyst should confirm exact registration number or jurisdiction.",
                    escalate=False,
                )
            )

        # 4. Material identity/country/name contradiction
        country_disc = [d for d in legal.discrepancies if d.startswith("country_mismatch:")]
        if web.contradictions or country_disc:
            details = [*web.contradictions, *country_disc]
            flags.append(
                RiskFlag(
                    rule_id="RISK-ID-CONFLICT-004",
                    severity="medium",
                    title="Inconsistent company identity details",
                    explanation="; ".join(details),
                    evidence_ids=web_ids + reg_ids,
                    observed_at=now,
                    remediation="Confirm trading name vs legal entity name and operating country.",
                    escalate=False,
                )
            )

        # 5. Website inaccessible or placeholder signals
        if web.website and web.access_status not in {"ok", "skipped"}:
            flags.append(
                RiskFlag(
                    rule_id="RISK-WEB-DOWN-005",
                    severity="low",
                    title="Submitted website could not be verified",
                    explanation=f"Website fetch returned '{web.access_status}'.",
                    evidence_ids=web_ids,
                    observed_at=now,
                    remediation="Confirm the company's active web URL with the lead.",
                    escalate=False,
                )
            )
        elif web.placeholder_signals:
            flags.append(
                RiskFlag(
                    rule_id="RISK-WEB-PLACEHOLDER-005B",
                    severity="low",
                    title="Website contains placeholder or unfinished copy",
                    explanation=f"Detected placeholder markers: {', '.join(web.placeholder_signals)}.",
                    evidence_ids=web_ids,
                    observed_at=now,
                    remediation="Verify whether the site is under active launch or staging.",
                    escalate=False,
                )
            )

        # 6. Informational: new domain (< 90 days)
        reg_dt = _parse_iso_date(web.rdap_registered_at)
        if reg_dt and (now - reg_dt).days < 90:
            flags.append(
                RiskFlag(
                    rule_id="RISK-WEB-NEWDOM-006",
                    severity="info",
                    title="Recently registered domain",
                    explanation=(
                        f"RDAP registration date is {web.rdap_registered_at} (< 90 days old). "
                        "Informational only; legitimate startups may have new domains."
                    ),
                    evidence_ids=web_ids,
                    observed_at=now,
                    remediation="No action required unless corroborated by other risk signals.",
                    escalate=False,
                )
            )

        # 7. Informational: missing social presence
        if not rep.profiles:
            flags.append(
                RiskFlag(
                    rule_id="RISK-SOC-NONE-007",
                    severity="info",
                    title="No public company social profiles discovered",
                    explanation="No linked or matched company social profiles were found in checked public sources.",
                    evidence_ids=web_ids,
                    observed_at=now,
                    remediation="Informational only; missing social presence does not imply risk.",
                    escalate=False,
                )
            )

        return RiskReport(
            flags=flags,
            requires_escalation=any(f.escalate for f in flags),
            sources_checked=sources_checked,
        )
