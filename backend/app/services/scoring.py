"""Deterministic, versioned, explainable scoring and lead routing."""

from pydantic import BaseModel, Field

from app.agents.business import BusinessActivityReport
from app.agents.legal import LegalReport
from app.agents.opportunity import OpportunityReport
from app.agents.reputation import ReputationReport
from app.agents.risk import RiskReport
from app.agents.website import WebsiteReport
from app.providers.registry.contracts import RegistryOutcome

SCORING_VERSION = "1.0.0"

RULE_WEIGHTS: dict[str, float] = {
    "RISK-REG-WARN-001": 70.0,
    "RISK-REG-STATUS-002": 45.0,
    "RISK-ID-CONFLICT-004": 35.0,
    "RISK-ID-AMBIG-003": 30.0,
    "RISK-WEB-DOWN-005": 15.0,
    "RISK-WEB-PLACEHOLDER-005B": 15.0,
    "RISK-WEB-NEWDOM-006": 10.0,
    "RISK-SOC-NONE-007": 0.0,
}


class ScoringThresholds(BaseModel):
    escalation_risk: float = 60.0
    review_risk: float = 25.0
    review_verification: float = 80.0
    priority_opportunity: float = 80.0
    min_coverage_for_risk: float = 0.25
    min_coverage_for_opportunity: float = 0.25


class ScoreFactor(BaseModel):
    name: str
    weight: float
    value: float | None
    note: str


class ScorecardResult(BaseModel):
    scoring_version: str = SCORING_VERSION
    verification_score: float | None
    risk_score: float | None
    opportunity_score: float | None
    coverage_ratio: float
    routing: str  # escalation | review | priority_lead | normal_qualification
    routing_reason: str
    verification_factors: list[ScoreFactor] = Field(default_factory=list)
    risk_factors: list[ScoreFactor] = Field(default_factory=list)
    opportunity_factors: list[ScoreFactor] = Field(default_factory=list)
    coverage_gaps: list[str] = Field(default_factory=list)


def compute_scorecard(
    web: WebsiteReport,
    legal: LegalReport,
    rep: ReputationReport,
    biz: BusinessActivityReport,
    risk: RiskReport,
    opp: OpportunityReport,
    thresholds: ScoringThresholds | None = None,
) -> ScorecardResult:
    cfg = thresholds or ScoringThresholds()

    gaps: list[str] = []
    covered = 0
    if web.access_status == "ok":
        covered += 1
    else:
        gaps.append(f"Website coverage incomplete ({web.access_status})")

    if legal.overall_outcome in {RegistryOutcome.FOUND, RegistryOutcome.NOT_FOUND}:
        covered += 1
    else:
        gaps.append(f"Registry coverage incomplete ({legal.overall_outcome.value})")

    if rep.access_status == "ok" or rep.profiles:
        covered += 1
    else:
        gaps.append(f"Online reputation coverage limited ({rep.access_status})")

    if biz.claims or biz.industries:
        covered += 1
    else:
        gaps.append("Business activity signals sparse")

    coverage_ratio = round(covered / 4.0, 2)

    # 1. Verification confidence (35% identity, 25% coverage, 25% source quality, 15% consistency)
    if covered == 0:
        verification_score: float | None = None
        ver_factors: list[ScoreFactor] = [
            ScoreFactor(
                name="insufficient_coverage",
                weight=1.0,
                value=None,
                note="No verified sources available to compute verification confidence.",
            )
        ]
    else:
        if legal.overall_outcome == RegistryOutcome.FOUND:
            identity_val = round(legal.match_confidence * 100.0, 1)
        elif legal.overall_outcome == RegistryOutcome.NOT_FOUND:
            identity_val = 50.0
        elif legal.overall_outcome == RegistryOutcome.AMBIGUOUS:
            identity_val = 20.0
        else:
            identity_val = 35.0 if web.access_status == "ok" else 10.0

        cov_val = round(coverage_ratio * 100.0, 1)

        if legal.overall_outcome == RegistryOutcome.FOUND and web.access_status == "ok":
            qual_val = 100.0
        elif legal.overall_outcome == RegistryOutcome.FOUND or web.access_status == "ok":
            qual_val = 70.0
        else:
            qual_val = 30.0

        cons_val = 100.0
        if web.contradictions:
            cons_val -= 35.0
        if legal.discrepancies:
            cons_val -= 35.0
        if legal.ambiguous:
            cons_val -= 30.0
        cons_val = max(0.0, cons_val)

        ver_factors = [
            ScoreFactor(
                name="identity",
                weight=0.35,
                value=identity_val,
                note=f"Registry outcome={legal.overall_outcome.value}, confidence={legal.match_confidence}",
            ),
            ScoreFactor(
                name="evidence_coverage",
                weight=0.25,
                value=cov_val,
                note=f"{covered}/4 evidence pillars covered",
            ),
            ScoreFactor(
                name="source_quality",
                weight=0.25,
                value=qual_val,
                note="Official registry + live website weighted highest",
            ),
            ScoreFactor(
                name="consistency",
                weight=0.15,
                value=cons_val,
                note="Penalized for contradictions, discrepancies, or ambiguity",
            ),
        ]
        verification_score = round(
            sum(f.weight * (f.value or 0.0) for f in ver_factors), 1
        )

    # 2. Risk score (capped weighted substantiated flags; deduplicated by rule_id)
    seen_rules: dict[str, float] = {}
    for flag in risk.flags:
        w = RULE_WEIGHTS.get(flag.rule_id, 10.0)
        if flag.rule_id not in seen_rules or w > seen_rules[flag.rule_id]:
            seen_rules[flag.rule_id] = w

    has_material_flag = any(
        f.severity in {"critical", "high", "medium"} for f in risk.flags
    )
    if coverage_ratio < cfg.min_coverage_for_risk and not has_material_flag:
        risk_score: float | None = None
        risk_factors = [
            ScoreFactor(
                name="insufficient_coverage",
                weight=1.0,
                value=None,
                note="Coverage too low to score risk; unknown risk remains null.",
            )
        ]
    else:
        risk_score = min(100.0, round(sum(seen_rules.values()), 1))
        risk_factors = [
            ScoreFactor(
                name=rule_id,
                weight=1.0,
                value=weight,
                note=f"Substantiated rule {rule_id}",
            )
            for rule_id, weight in seen_rules.items()
        ]

    # 3. Opportunity score (30% alignment, 25% demand, 15% maturity, 15% potential, 15% tech)
    explicit_count = sum(1 for o in opp.opportunities if o.is_explicit_need)
    inferred_count = sum(1 for o in opp.opportunities if not o.is_explicit_need)
    if coverage_ratio < cfg.min_coverage_for_opportunity and explicit_count == 0:
        opportunity_score: float | None = None
        opp_factors = [
            ScoreFactor(
                name="insufficient_coverage",
                weight=1.0,
                value=None,
                note="Insufficient company evidence and no explicit inquiry alignment.",
            )
        ]
    else:
        if explicit_count > 0:
            align_val = 100.0
        elif inferred_count >= 2:
            align_val = 75.0
        elif inferred_count == 1:
            align_val = 45.0
        else:
            align_val = 10.0

        if explicit_count > 0 and (biz.hiring_evidence or biz.case_studies_present):
            demand_val = 100.0
        elif explicit_count > 0:
            demand_val = 80.0
        elif biz.hiring_evidence or biz.case_studies_present:
            demand_val = 55.0
        else:
            demand_val = 20.0

        if legal.overall_outcome == RegistryOutcome.FOUND and web.access_status == "ok":
            maturity_val = 90.0
        elif web.access_status == "ok":
            maturity_val = 65.0
        else:
            maturity_val = 25.0

        if biz.business_model in {"B2B", "B2B2C"} and len(opp.opportunities) >= 2:
            potential_val = 90.0
        elif opp.opportunities:
            potential_val = 60.0
        else:
            potential_val = 25.0

        tech_val = float(min(100, len(biz.technology_signals) * 25))

        opp_factors = [
            ScoreFactor(
                name="service_alignment",
                weight=0.30,
                value=align_val,
                note=f"{explicit_count} explicit, {inferred_count} hypothesis services",
            ),
            ScoreFactor(
                name="evidence_of_demand",
                weight=0.25,
                value=demand_val,
                note=f"hiring={biz.hiring_evidence}, case_studies={biz.case_studies_present}",
            ),
            ScoreFactor(
                name="business_maturity",
                weight=0.15,
                value=maturity_val,
                note="Derived from registry and website presence",
            ),
            ScoreFactor(
                name="long_term_potential",
                weight=0.15,
                value=potential_val,
                note=f"business_model={biz.business_model}",
            ),
            ScoreFactor(
                name="technology_requirements",
                weight=0.15,
                value=tech_val,
                note=f"{len(biz.technology_signals)} public technology signals",
            ),
        ]
        opportunity_score = round(
            sum(f.weight * (f.value or 0.0) for f in opp_factors), 1
        )

    # 4. Deterministic routing
    if risk.requires_escalation or (
        risk_score is not None and risk_score >= cfg.escalation_risk
    ):
        routing = "escalation"
        reason = "Critical official warning or high substantiated risk requires escalation."
    elif (
        (risk_score is not None and risk_score >= cfg.review_risk)
        or legal.ambiguous
        or (verification_score is None or verification_score < cfg.review_verification)
    ):
        routing = "review"
        reason = "Elevated risk, ambiguous identity, or verification confidence below threshold."
    elif (
        risk_score is not None
        and risk_score < cfg.review_risk
        and opportunity_score is not None
        and opportunity_score >= cfg.priority_opportunity
    ):
        routing = "priority_lead"
        reason = "Low observed risk with high service opportunity alignment."
    else:
        routing = "normal_qualification"
        reason = "Standard qualification workflow."

    return ScorecardResult(
        verification_score=verification_score,
        risk_score=risk_score,
        opportunity_score=opportunity_score,
        coverage_ratio=coverage_ratio,
        routing=routing,
        routing_reason=reason,
        verification_factors=ver_factors,
        risk_factors=risk_factors,
        opportunity_factors=opp_factors,
        coverage_gaps=gaps,
    )
