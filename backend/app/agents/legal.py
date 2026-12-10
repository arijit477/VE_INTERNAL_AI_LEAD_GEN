"""A2 Business registration and legal investigation specialist."""

from pydantic import BaseModel, Field

from app.providers.registry.contracts import (
    RegistryCandidate,
    RegistryLookupResult,
    RegistryOutcome,
    RegistryWarning,
)
from app.providers.registry.providers import RegistryRouter
from app.services.identity import assess_registry_match, match_warning


class LegalReport(BaseModel):
    overall_outcome: RegistryOutcome
    primary_record: RegistryCandidate | None = None
    match_confidence: float = 0.0
    match_reasons: list[str] = Field(default_factory=list)
    ambiguous: bool = False
    discrepancies: list[str] = Field(default_factory=list)
    warnings: list[RegistryWarning] = Field(default_factory=list)
    warning_check_status: str = "not_applicable"
    lookups: list[RegistryLookupResult] = Field(default_factory=list)
    coverage_notes: list[str] = Field(default_factory=list)


class LegalInvestigator:
    def __init__(self, router: RegistryRouter):
        self.router = router

    async def investigate(
        self,
        company_name: str,
        country: str | None,
        registration_number: str | None,
        website_names: list[str] | None = None,
    ) -> LegalReport:
        lookups, raw_warnings, warning_status = await self.router.route(
            company_name, country, registration_number
        )
        names = website_names or []
        best_conf = 0.0
        best_candidate: RegistryCandidate | None = None
        best_reasons: list[str] = []
        discrepancies: list[str] = []
        ambiguous = False
        coverage_notes: list[str] = []

        for lookup in lookups:
            if lookup.note:
                coverage_notes.append(f"{lookup.provider}: {lookup.note}")
            assessment = assess_registry_match(
                company_name, country, registration_number, names, lookup
            )
            discrepancies.extend(assessment.discrepancies)
            if assessment.is_ambiguous:
                ambiguous = True
                if assessment.confidence >= best_conf:
                    best_conf = assessment.confidence
                    best_reasons = assessment.reasons
            elif assessment.matched_candidate and assessment.confidence > best_conf:
                best_conf = assessment.confidence
                best_candidate = assessment.matched_candidate
                best_reasons = assessment.reasons

        legal_name = best_candidate.legal_name if best_candidate else None
        matched_warnings = [
            w for w in raw_warnings if match_warning(company_name, legal_name, w)
        ]

        if ambiguous:
            overall = RegistryOutcome.AMBIGUOUS
        elif best_candidate is not None:
            overall = RegistryOutcome.FOUND
        else:
            outcomes = [res.outcome for res in lookups]
            if RegistryOutcome.RATE_LIMITED in outcomes:
                overall = RegistryOutcome.RATE_LIMITED
            elif RegistryOutcome.NOT_FOUND in outcomes and outcomes[0] == RegistryOutcome.NOT_FOUND:
                overall = RegistryOutcome.NOT_FOUND
            elif RegistryOutcome.UNAVAILABLE in outcomes:
                overall = RegistryOutcome.UNAVAILABLE
            elif RegistryOutcome.NOT_FOUND in outcomes:
                overall = RegistryOutcome.NOT_FOUND
            else:
                overall = RegistryOutcome.UNSUPPORTED

        return LegalReport(
            overall_outcome=overall,
            primary_record=best_candidate,
            match_confidence=best_conf,
            match_reasons=best_reasons,
            ambiguous=ambiguous,
            discrepancies=list(dict.fromkeys(discrepancies)),
            warnings=matched_warnings,
            warning_check_status=warning_status,
            lookups=lookups,
            coverage_notes=coverage_notes,
        )
