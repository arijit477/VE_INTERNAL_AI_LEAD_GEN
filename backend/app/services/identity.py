"""Deterministic entity resolution and registry candidate matching."""

import re

from pydantic import BaseModel, Field

from app.providers.registry.contracts import (
    RegistryCandidate,
    RegistryLookupResult,
    RegistryOutcome,
    RegistryWarning,
)

LEGAL_SUFFIXES = frozenset(
    {
        "inc",
        "incorporated",
        "llc",
        "ltd",
        "limited",
        "corp",
        "corporation",
        "plc",
        "co",
        "company",
        "gmbh",
        "ag",
        "sa",
        "sas",
        "sarl",
        "bv",
        "nv",
        "pty",
        "llp",
        "lp",
    }
)
INACTIVE_STATUSES = frozenset(
    {"dissolved", "liquidation", "struck-off", "inactive", "closed", "receivership"}
)


def normalize_company_name(name: str) -> str:
    tokens = re.findall(r"[a-z0-9]+", name.lower())
    stripped = [t for t in tokens if t not in LEGAL_SUFFIXES]
    return " ".join(stripped) if stripped else " ".join(tokens)


def _norm_country(country: str | None) -> str | None:
    if not country:
        return None
    code = country.strip().upper()
    return "GB" if code == "UK" else code


class MatchAssessment(BaseModel):
    confidence: float = 0.0
    is_ambiguous: bool = False
    reasons: list[str] = Field(default_factory=list)
    matched_candidate: RegistryCandidate | None = None
    discrepancies: list[str] = Field(default_factory=list)


def score_candidate(
    company_name: str,
    country: str | None,
    registration_number: str | None,
    website_names: list[str],
    candidate: RegistryCandidate,
) -> tuple[float, list[str], list[str]]:
    score = 0.0
    reasons: list[str] = []
    discrepancies: list[str] = []

    if (
        registration_number
        and candidate.registration_number.strip().upper()
        == registration_number.strip().upper()
    ):
        score += 0.70
        reasons.append("exact_registration_number")

    target_norm = normalize_company_name(company_name)
    cand_norm = normalize_company_name(candidate.legal_name)
    alias_norms = {normalize_company_name(a) for a in candidate.aliases if a.strip()}

    if target_norm and cand_norm == target_norm:
        score += 0.45
        reasons.append("exact_normalized_name")
    elif target_norm and target_norm in alias_norms:
        score += 0.35
        reasons.append("historical_alias_match")
    else:
        t_tokens = set(target_norm.split())
        c_tokens = set(cand_norm.split())
        if t_tokens and c_tokens:
            overlap = len(t_tokens & c_tokens) / max(len(t_tokens), len(c_tokens))
            if overlap >= 0.75:
                score += 0.25
                reasons.append("high_token_overlap")
            elif overlap >= 0.4:
                score += 0.10
                reasons.append("partial_token_overlap")

    web_norms = {normalize_company_name(w) for w in website_names if w.strip()}
    if cand_norm and cand_norm in web_norms:
        score += 0.15
        reasons.append("website_name_corroboration")

    req_country = _norm_country(country)
    cand_country = _norm_country(candidate.country)
    if req_country and cand_country:
        if req_country == cand_country:
            score += 0.15
            reasons.append("country_match")
        else:
            score -= 0.20
            discrepancies.append(
                f"country_mismatch:submitted={req_country},registry={cand_country}"
            )

    if candidate.status:
        status_lower = candidate.status.strip().lower()
        if any(flag in status_lower for flag in INACTIVE_STATUSES):
            discrepancies.append(f"registry_status_inactive:{candidate.status}")
        elif status_lower in {"active", "issued", "sec_filer"}:
            score += 0.05

    return max(0.0, min(1.0, round(score, 3))), reasons, discrepancies


def assess_registry_match(
    company_name: str,
    country: str | None,
    registration_number: str | None,
    website_names: list[str],
    result: RegistryLookupResult,
) -> MatchAssessment:
    if not result.candidates:
        return MatchAssessment(
            confidence=0.0,
            is_ambiguous=(result.outcome == RegistryOutcome.AMBIGUOUS),
            reasons=[f"outcome_{result.outcome.value.lower()}"],
        )

    scored: list[tuple[float, list[str], list[str], RegistryCandidate]] = []
    for cand in result.candidates:
        conf, reasons, discrepancies = score_candidate(
            company_name, country, registration_number, website_names, cand
        )
        scored.append((conf, reasons, discrepancies, cand))

    scored.sort(key=lambda item: item[0], reverse=True)
    top_conf, top_reasons, top_disc, top_cand = scored[0]

    is_ambiguous = False
    if len(scored) >= 2:
        second_conf, _, _, second_cand = scored[1]
        if (
            top_conf >= 0.45
            and second_conf >= 0.45
            and (top_conf - second_conf) <= 0.15
            and top_cand.registration_number != second_cand.registration_number
        ):
            is_ambiguous = True
            top_reasons = [*top_reasons, "multiple_similar_candidates"]
            top_disc = [
                *top_disc,
                f"ambiguous_entity_collision:{top_cand.registration_number}_vs_{second_cand.registration_number}",
            ]

    if top_conf < 0.45:
        return MatchAssessment(
            confidence=top_conf,
            is_ambiguous=is_ambiguous,
            reasons=[*top_reasons, "below_match_threshold"],
            matched_candidate=None,
            discrepancies=top_disc,
        )

    return MatchAssessment(
        confidence=top_conf,
        is_ambiguous=is_ambiguous,
        reasons=top_reasons,
        matched_candidate=None if is_ambiguous else top_cand,
        discrepancies=top_disc,
    )


def match_warning(
    company_name: str, legal_name: str | None, warning: RegistryWarning
) -> bool:
    """Require exact normalized name match before attributing an official warning."""
    w_norm = normalize_company_name(warning.matched_name)
    if not w_norm:
        return False
    targets = {normalize_company_name(company_name)}
    if legal_name:
        targets.add(normalize_company_name(legal_name))
    return w_norm in targets
