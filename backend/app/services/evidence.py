"""Persistence and orchestration for Phase 4-5 specialist investigations."""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from app.agents.business import BusinessActivityInvestigator, BusinessActivityReport
from app.agents.legal import LegalInvestigator, LegalReport
from app.agents.opportunity import OpportunityInvestigator, OpportunityReport
from app.agents.reputation import ReputationInvestigator, ReputationReport
from app.agents.risk import RiskInvestigator, RiskReport
from app.agents.website import WebsiteInvestigator, WebsiteReport
from app.providers.contracts import CompanyRequest
from app.providers.llm.providers import EvidenceSnippet, select_llm_provider
from app.providers.network import PublicHTTP
from app.providers.registry.providers import RegistryRouter
from app.services.identity import assess_registry_match, normalize_company_name
from app.services.reports import build_report, render_markdown
from app.services.scoring import ScorecardResult, compute_scorecard
from app.settings import Settings


class JobContext(BaseModel):
    job_id: UUID
    company_id: UUID
    name: str
    domain: str | None
    website: str | None
    country: str | None
    registration_number: str | None
    inquiry_summary: str | None = None


class InvestigationBundle(BaseModel):
    website: WebsiteReport
    legal: LegalReport
    reputation: ReputationReport
    business: BusinessActivityReport
    risk: RiskReport
    opportunity: OpportunityReport


class InvestigationService:
    def __init__(
        self,
        engine: AsyncEngine,
        settings: Settings,
        website_agent: WebsiteInvestigator | None = None,
        legal_agent: LegalInvestigator | None = None,
        reputation_agent: ReputationInvestigator | None = None,
        business_agent: BusinessActivityInvestigator | None = None,
        risk_agent: RiskInvestigator | None = None,
        opportunity_agent: OpportunityInvestigator | None = None,
    ):
        self.engine = engine
        self.settings = settings
        if website_agent is None:
            net = PublicHTTP(self._noop_throttle, settings.provider_timeout_seconds)
            website_agent = WebsiteInvestigator(net)
        self.website_agent = website_agent
        self.legal_agent = legal_agent or LegalInvestigator(RegistryRouter(settings))
        self.reputation_agent = reputation_agent or ReputationInvestigator()
        self.business_agent = business_agent or BusinessActivityInvestigator(
            select_llm_provider(settings)
        )
        self.risk_agent = risk_agent or RiskInvestigator()
        self.opportunity_agent = opportunity_agent or OpportunityInvestigator()

    async def _noop_throttle(self, host: str, delay: float) -> None:
        return None

    async def load_job(self, job_id: UUID) -> JobContext:
        async with self.engine.connect() as conn:
            row = (
                (
                    await conn.execute(
                        text(
                            """SELECT j.id AS job_id, c.id AS company_id, c.name, c.domain,
                                      l.website, COALESCE(l.country, c.country) AS country,
                                      l.registration_number, l.inquiry_summary
                               FROM research_jobs j
                               JOIN leads l ON l.id = j.lead_id
                               JOIN companies c ON c.id = l.company_id
                               WHERE j.id = :job"""
                        ),
                        {"job": job_id},
                    )
                )
                .mappings()
                .first()
            )
        if not row:
            raise ValueError("Unknown research job")
        return JobContext.model_validate(row)

    async def run(self, job_id: UUID) -> InvestigationBundle:
        ctx = await self.load_job(job_id)
        started = datetime.now(UTC)
        req = CompanyRequest(
            job_id=ctx.job_id,
            company_id=ctx.company_id,
            name=ctx.name,
            domain=ctx.domain,
            website=ctx.website,
        )
        web_report = await self.website_agent.investigate(req)
        legal_report = await self.legal_agent.investigate(
            company_name=ctx.name,
            country=ctx.country,
            registration_number=ctx.registration_number,
            website_names=web_report.extracted_names,
        )
        rep_report = await self.reputation_agent.investigate(req, web_report)

        async with self.engine.begin() as conn:
            snippets = await self._persist_collection(
                conn, ctx, web_report, legal_report, rep_report
            )

        biz_report = await self.business_agent.investigate(
            req, web_report, legal_report, rep_report, snippets
        )
        risk_report = self.risk_agent.investigate(
            web_report, legal_report, rep_report, snippets
        )
        opp_report = self.opportunity_agent.investigate(
            ctx.inquiry_summary, web_report, biz_report, snippets
        )

        async with self.engine.begin() as conn:
            await self._persist_analysis(
                conn,
                ctx,
                web_report,
                legal_report,
                rep_report,
                biz_report,
                risk_report,
                opp_report,
                started,
            )

        return InvestigationBundle(
            website=web_report,
            legal=legal_report,
            reputation=rep_report,
            business=biz_report,
            risk=risk_report,
            opportunity=opp_report,
        )

    async def _persist_collection(
        self,
        conn: AsyncConnection,
        ctx: JobContext,
        web: WebsiteReport,
        legal: LegalReport,
        rep: ReputationReport,
    ) -> list[EvidenceSnippet]:
        now = datetime.now(UTC)
        web_expiry = now + timedelta(days=self.settings.website_cache_days)
        reg_expiry = now + timedelta(days=self.settings.registry_cache_days)
        rep_expiry = now + timedelta(days=self.settings.reputation_cache_days)
        snippets: list[EvidenceSnippet] = []

        for page in web.pages:
            ev_id = uuid4()
            quality = "medium" if page.access_status == "ok" else "low"
            source_type = f"website_{page.category}"
            title = page.title or f"Website {page.category}"
            await conn.execute(
                text(
                    """INSERT INTO evidence (
                        id, job_id, company_id, provider, source_url, final_url, source_type,
                        title, retrieval_time, content_hash, bounded_excerpt, structured_fields,
                        entity_match_confidence, quality, access_status, expiry
                    ) VALUES (
                        :id, :job, :company, 'website', :url, :final_url, :source_type,
                        :title, :retrieved_at, :hash, :excerpt, CAST(:fields AS jsonb),
                        NULL, :quality, :access, :expiry
                    )"""
                ),
                {
                    "id": ev_id,
                    "job": ctx.job_id,
                    "company": ctx.company_id,
                    "url": page.url,
                    "final_url": page.final_url,
                    "source_type": source_type,
                    "title": title,
                    "retrieved_at": page.retrieved_at,
                    "hash": page.content_hash,
                    "excerpt": page.excerpt[:4000],
                    "fields": json.dumps({"http_status": page.status}),
                    "quality": quality,
                    "access": page.access_status,
                    "expiry": web_expiry,
                },
            )
            if page.access_status == "ok" and page.excerpt:
                snippets.append(
                    EvidenceSnippet(
                        evidence_id=ev_id,
                        source_type=source_type,
                        url=page.final_url,
                        title=title,
                        excerpt=page.excerpt[:4000],
                    )
                )

        for alias in web.extracted_names:
            await self._insert_alias(conn, ctx.company_id, alias, "website")

        for lookup in legal.lookups:
            assessment = assess_registry_match(
                ctx.name,
                ctx.country,
                ctx.registration_number,
                web.extracted_names,
                lookup,
            )
            cand = assessment.matched_candidate or (
                lookup.candidates[0] if lookup.candidates else None
            )
            await conn.execute(
                text(
                    """INSERT INTO registry_records (
                        id, job_id, company_id, provider, country, outcome,
                        registration_number, legal_name, status, incorporation_date,
                        registered_address, officers, warnings, source_url,
                        retrieved_at, match_confidence, match_reasons, raw_summary
                    ) VALUES (
                        :id, :job, :company, :provider, :country, :outcome,
                        :reg_num, :legal_name, :status, :inc_date,
                        :address, CAST(:officers AS jsonb), CAST(:warnings AS jsonb), :source_url,
                        :retrieved_at, :confidence, CAST(:reasons AS jsonb), CAST(:raw AS jsonb)
                    )"""
                ),
                {
                    "id": uuid4(),
                    "job": ctx.job_id,
                    "company": ctx.company_id,
                    "provider": lookup.provider,
                    "country": lookup.country,
                    "outcome": lookup.outcome.value,
                    "reg_num": cand.registration_number if cand else None,
                    "legal_name": cand.legal_name if cand else None,
                    "status": cand.status if cand else None,
                    "inc_date": cand.incorporation_date if cand else None,
                    "address": cand.registered_address if cand else None,
                    "officers": json.dumps(
                        [o.model_dump(mode="json") for o in (cand.officers if cand else [])]
                    ),
                    "warnings": json.dumps(
                        [w.model_dump(mode="json") for w in legal.warnings]
                    ),
                    "source_url": cand.source_url if cand else None,
                    "retrieved_at": lookup.retrieved_at,
                    "confidence": assessment.confidence,
                    "reasons": json.dumps(assessment.reasons),
                    "raw": json.dumps(cand.raw_summary if cand else {"note": lookup.note}),
                },
            )
            if cand:
                await self._insert_alias(conn, ctx.company_id, cand.legal_name, "registry")
                for alias in cand.aliases:
                    await self._insert_alias(conn, ctx.company_id, alias, "registry")
                ev_id = uuid4()
                excerpt = f"{cand.legal_name} ({cand.registration_number}) status={cand.status or 'unknown'}"
                title = f"{lookup.provider} record: {cand.legal_name}"
                await conn.execute(
                    text(
                        """INSERT INTO evidence (
                            id, job_id, company_id, provider, source_url, final_url, source_type,
                            title, retrieval_time, content_hash, bounded_excerpt, structured_fields,
                            entity_match_confidence, quality, access_status, expiry
                        ) VALUES (
                            :id, :job, :company, :provider, :url, :url, 'registry_record',
                            :title, :retrieved_at, :hash, :excerpt, CAST(:fields AS jsonb),
                            :confidence, 'high', :access, :expiry
                        )"""
                    ),
                    {
                        "id": ev_id,
                        "job": ctx.job_id,
                        "company": ctx.company_id,
                        "provider": lookup.provider,
                        "url": cand.source_url,
                        "title": title,
                        "retrieved_at": cand.retrieved_at,
                        "hash": hashlib.sha256(excerpt.encode()).hexdigest(),
                        "excerpt": excerpt,
                        "fields": json.dumps(
                            {
                                "registration_number": cand.registration_number,
                                "status": cand.status,
                                "incorporation_date": cand.incorporation_date,
                            }
                        ),
                        "confidence": assessment.confidence,
                        "access": lookup.outcome.value,
                        "expiry": reg_expiry,
                    },
                )
                snippets.append(
                    EvidenceSnippet(
                        evidence_id=ev_id,
                        source_type="registry_record",
                        url=cand.source_url,
                        title=title,
                        excerpt=excerpt,
                    )
                )

        for mention in rep.mentions:
            ev_id = uuid4()
            await conn.execute(
                text(
                    """INSERT INTO evidence (
                        id, job_id, company_id, provider, source_url, final_url, source_type,
                        title, retrieval_time, content_hash, bounded_excerpt, structured_fields,
                        entity_match_confidence, quality, access_status, expiry
                    ) VALUES (
                        :id, :job, :company, 'reputation_search', :url, :url, 'reputation_mention',
                        :title, :retrieved_at, :hash, :excerpt, CAST(:fields AS jsonb),
                        NULL, 'medium', 'ok', :expiry
                    )"""
                ),
                {
                    "id": ev_id,
                    "job": ctx.job_id,
                    "company": ctx.company_id,
                    "url": mention.url,
                    "title": mention.title[:300],
                    "retrieved_at": mention.retrieved_at,
                    "hash": hashlib.sha256(mention.excerpt.encode()).hexdigest(),
                    "excerpt": mention.excerpt,
                    "fields": json.dumps(
                        {
                            "is_allegation": mention.is_allegation,
                            "group_hash": mention.independent_group_hash,
                        }
                    ),
                    "expiry": rep_expiry,
                },
            )
            snippets.append(
                EvidenceSnippet(
                    evidence_id=ev_id,
                    source_type="reputation_mention",
                    url=mention.url,
                    title=mention.title[:300],
                    excerpt=mention.excerpt,
                )
            )

        return snippets

    async def _persist_analysis(
        self,
        conn: AsyncConnection,
        ctx: JobContext,
        web: WebsiteReport,
        legal: LegalReport,
        rep: ReputationReport,
        biz: BusinessActivityReport,
        risk: RiskReport,
        opp: OpportunityReport,
        started: datetime,
    ) -> None:
        now = datetime.now(UTC)

        for claim in biz.claims:
            claim_id = uuid4()
            await conn.execute(
                text(
                    """INSERT INTO claims (
                        id, job_id, company_id, subject_entity, field, normalized_value,
                        original_value, status, rationale, extraction_model
                    ) VALUES (
                        :id, :job, :company, :subject, :field, :norm, :orig, :status, :rationale, :model
                    )"""
                ),
                {
                    "id": claim_id,
                    "job": ctx.job_id,
                    "company": ctx.company_id,
                    "subject": claim.subject_entity,
                    "field": claim.field,
                    "norm": claim.normalized_value,
                    "orig": claim.original_value,
                    "status": claim.status,
                    "rationale": claim.rationale,
                    "model": claim.extraction_model,
                },
            )
            for ev_id in claim.supporting_evidence_ids:
                await conn.execute(
                    text(
                        """INSERT INTO claim_evidence (claim_id, evidence_id, relation)
                           VALUES (:claim, :ev, 'support') ON CONFLICT DO NOTHING"""
                    ),
                    {"claim": claim_id, "ev": ev_id},
                )
            for ev_id in claim.contradicting_evidence_ids:
                await conn.execute(
                    text(
                        """INSERT INTO claim_evidence (claim_id, evidence_id, relation)
                           VALUES (:claim, :ev, 'contradict') ON CONFLICT DO NOTHING"""
                    ),
                    {"claim": claim_id, "ev": ev_id},
                )

        for flag in risk.flags:
            await conn.execute(
                text(
                    """INSERT INTO risk_flags (
                        id, job_id, company_id, rule_id, rule_version, severity, title,
                        explanation, evidence_ids, observed_at, remediation, escalate
                    ) VALUES (
                        :id, :job, :company, :rule_id, :rule_ver, :severity, :title,
                        :explanation, CAST(:ev_ids AS jsonb), :observed_at, :remediation, :escalate
                    )"""
                ),
                {
                    "id": uuid4(),
                    "job": ctx.job_id,
                    "company": ctx.company_id,
                    "rule_id": flag.rule_id,
                    "rule_ver": flag.rule_version,
                    "severity": flag.severity,
                    "title": flag.title,
                    "explanation": flag.explanation,
                    "ev_ids": json.dumps([str(x) for x in flag.evidence_ids]),
                    "observed_at": flag.observed_at,
                    "remediation": flag.remediation,
                    "escalate": flag.escalate,
                },
            )

        for item in opp.opportunities:
            await conn.execute(
                text(
                    """INSERT INTO opportunities (
                        id, job_id, company_id, service_slug, service_name, priority,
                        is_explicit_need, rationale, discovery_questions, evidence_ids, uncertainty
                    ) VALUES (
                        :id, :job, :company, :slug, :name, :priority,
                        :explicit, :rationale, CAST(:questions AS jsonb),
                        CAST(:ev_ids AS jsonb), :uncertainty
                    )"""
                ),
                {
                    "id": uuid4(),
                    "job": ctx.job_id,
                    "company": ctx.company_id,
                    "slug": item.service_slug,
                    "name": item.service_name,
                    "priority": item.priority,
                    "explicit": item.is_explicit_need,
                    "rationale": item.rationale,
                    "questions": json.dumps(item.discovery_questions),
                    "ev_ids": json.dumps([str(x) for x in item.evidence_ids]),
                    "uncertainty": item.uncertainty,
                },
            )

        runs = (
            (
                "website_domain",
                "completed" if web.access_status == "ok" else "partial",
                web.model_dump(mode="json"),
            ),
            (
                "business_legal",
                "completed"
                if legal.overall_outcome.value in {"FOUND", "NOT_FOUND"}
                else "partial",
                legal.model_dump(mode="json"),
            ),
            (
                "reputation",
                "completed" if rep.access_status in {"ok", "website_only"} else "partial",
                rep.model_dump(mode="json"),
            ),
            ("business_activity", "completed", biz.model_dump(mode="json")),
            ("risk_investigation", "completed", risk.model_dump(mode="json")),
            ("lead_potential", "completed", opp.model_dump(mode="json")),
        )
        for agent_name, status, payload in runs:
            await conn.execute(
                text(
                    """INSERT INTO agent_runs (id, job_id, agent_name, status, output, started_at, completed_at)
                       VALUES (:id, :job, :name, :status, CAST(:output AS jsonb), :started, :completed)"""
                ),
                {
                    "id": uuid4(),
                    "job": ctx.job_id,
                    "name": agent_name,
                    "status": status,
                    "output": json.dumps(payload),
                    "started": started,
                    "completed": now,
                },
            )

    async def persist_scorecard_and_report(
        self,
        conn: AsyncConnection,
        ctx: JobContext,
        web: WebsiteReport,
        legal: LegalReport,
        rep: ReputationReport,
        biz: BusinessActivityReport,
        risk: RiskReport,
        opp: OpportunityReport,
        snippets: list[EvidenceSnippet],
    ) -> tuple[UUID, UUID, ScorecardResult]:
        scorecard = compute_scorecard(web, legal, rep, biz, risk, opp)
        report_doc = build_report(
            job_id=ctx.job_id,
            company_id=ctx.company_id,
            company_name=ctx.name,
            web=web,
            legal=legal,
            rep=rep,
            biz=biz,
            risk=risk,
            opp=opp,
            scorecard=scorecard,
            snippets=snippets,
        )
        markdown = render_markdown(report_doc)
        next_ver = int(
            await conn.scalar(
                text(
                    "SELECT COALESCE(MAX(version), 0) + 1 FROM scorecards WHERE company_id = :c"
                ),
                {"c": ctx.company_id},
            )
            or 1
        )
        scorecard_id = uuid4()
        report_id = uuid4()
        await conn.execute(
            text(
                """INSERT INTO scorecards (
                    id, job_id, company_id, version, scoring_version,
                    verification_score, risk_score, opportunity_score,
                    coverage_ratio, routing, rationale
                ) VALUES (
                    :id, :job, :company, :ver, :sver,
                    :vscore, :rscore, :oscore,
                    :cov, :routing, CAST(:rationale AS jsonb)
                )"""
            ),
            {
                "id": scorecard_id,
                "job": ctx.job_id,
                "company": ctx.company_id,
                "ver": next_ver,
                "sver": scorecard.scoring_version,
                "vscore": scorecard.verification_score,
                "rscore": scorecard.risk_score,
                "oscore": scorecard.opportunity_score,
                "cov": scorecard.coverage_ratio,
                "routing": scorecard.routing,
                "rationale": json.dumps(scorecard.model_dump(mode="json")),
            },
        )
        await conn.execute(
            text(
                """INSERT INTO reports (
                    id, job_id, company_id, scorecard_id, version, report_version, payload, markdown
                ) VALUES (
                    :id, :job, :company, :sc, :ver, :rver, CAST(:payload AS jsonb), :md
                )"""
            ),
            {
                "id": report_id,
                "job": ctx.job_id,
                "company": ctx.company_id,
                "sc": scorecard_id,
                "ver": next_ver,
                "rver": report_doc.report_version,
                "payload": json.dumps(report_doc.model_dump(mode="json")),
                "md": markdown,
            },
        )
        return scorecard_id, report_id, scorecard

    async def _insert_alias(
        self, conn: AsyncConnection, company_id: UUID, alias: str, source_type: str
    ) -> None:
        norm = normalize_company_name(alias)
        if not norm:
            return
        await conn.execute(
            text(
                """INSERT INTO company_aliases (id, company_id, alias, normalized_alias, source_type)
                   VALUES (:id, :company, :alias, :norm, :source)
                   ON CONFLICT (company_id, normalized_alias, source_type) DO NOTHING"""
            ),
            {
                "id": uuid4(),
                "company": company_id,
                "alias": alias[:200],
                "norm": norm[:200],
                "source": source_type,
            },
        )
