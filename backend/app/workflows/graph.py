"""LangGraph bounded research workflow with fan-out/fan-in, cache reuse, and checkpointing."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import httpx
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from app.agents.business import BusinessActivityInvestigator, BusinessActivityReport
from app.agents.legal import LegalInvestigator, LegalReport
from app.agents.opportunity import OpportunityInvestigator, OpportunityReport
from app.agents.reputation import ReputationInvestigator, ReputationReport, SearchFn
from app.agents.risk import RiskInvestigator, RiskReport
from app.agents.website import WebsiteInvestigator, WebsiteReport
from app.integrations.crm.sandbox import enqueue_crm_callback
from app.providers.contracts import CompanyRequest, Failure
from app.providers.llm.providers import EvidenceSnippet, select_llm_provider
from app.providers.network import PublicHTTP
from app.providers.registry.contracts import RegistryOutcome
from app.providers.registry.providers import RegistryRouter
from app.services.evidence import InvestigationService, JobContext
from app.settings import Settings
from app.workflows.checkpointer import PostgresCheckpointSaver
from app.workflows.state import ResearchState

VALID_TRANSITIONS: dict[str, frozenset[str]] = {
    "RECEIVED": frozenset({"QUEUED", "CANCELLED", "FAILED"}),
    "QUEUED": frozenset({"RESOLVING", "CANCELLED", "FAILED"}),
    "RESOLVING": frozenset({"RESEARCHING", "VERIFYING", "NEEDS_REVIEW", "CANCELLED", "FAILED"}),
    "RESEARCHING": frozenset({"VERIFYING", "PARTIAL", "CANCELLED", "FAILED"}),
    "VERIFYING": frozenset({"SCORING", "COMPLETED", "PARTIAL", "NEEDS_REVIEW", "CANCELLED", "FAILED"}),
    "SCORING": frozenset({"REPORTING", "COMPLETED", "PARTIAL", "NEEDS_REVIEW", "CANCELLED", "FAILED"}),
    "REPORTING": frozenset({"COMPLETED", "PARTIAL", "NEEDS_REVIEW", "CANCELLED", "FAILED"}),
    "FAILED": frozenset({"QUEUED"}),
    "PARTIAL": frozenset({"QUEUED"}),
    "CANCELLED": frozenset({"QUEUED"}),
    "NEEDS_REVIEW": frozenset({"QUEUED", "COMPLETED"}),
    "COMPLETED": frozenset({"QUEUED"}),
}


class InvalidTransitionError(Exception):
    def __init__(self, current: str, target: str):
        super().__init__(f"Cannot transition research job from {current} to {target}")
        self.current = current
        self.target = target


async def transition_job(
    conn: AsyncConnection,
    job_id: UUID,
    target_status: str,
    event_kind: str,
    message: str,
    *,
    error_text: str | None = None,
) -> str:
    current = await conn.scalar(
        text("SELECT status FROM research_jobs WHERE id=:id FOR UPDATE"),
        {"id": job_id},
    )
    if current is None:
        raise ValueError("Unknown research job")
    current_str = str(current)
    allowed = VALID_TRANSITIONS.get(current_str, frozenset())
    if target_status not in allowed:
        raise InvalidTransitionError(current_str, target_status)

    extra = ""
    params: dict[str, Any] = {"id": job_id, "status": target_status}
    if target_status == "CANCELLED":
        extra = ", cancelled_at = now()"
    elif target_status in {"COMPLETED", "PARTIAL", "NEEDS_REVIEW"}:
        extra = ", completed_at = now()"
    elif target_status == "QUEUED":
        extra = ", retry_count = retry_count + 1, cancelled_at = NULL, completed_at = NULL, last_error = NULL"
    if error_text is not None:
        extra += ", last_error = :err"
        params["err"] = error_text[:500]

    await conn.execute(
        text(f"UPDATE research_jobs SET status = :status{extra} WHERE id = :id"),
        params,
    )
    await conn.execute(
        text("INSERT INTO research_events(job_id, kind, message) VALUES (:id, :kind, :msg)"),
        {"id": job_id, "kind": event_kind, "msg": message},
    )
    return target_status


class ResearchWorkflow:
    def __init__(
        self,
        engine: AsyncEngine,
        settings: Settings,
        *,
        website_agent: WebsiteInvestigator | None = None,
        legal_agent: LegalInvestigator | None = None,
        reputation_agent: ReputationInvestigator | None = None,
        supplemental_search_fn: SearchFn | None = None,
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
        self.supplemental_search_fn = supplemental_search_fn
        self.business_agent = business_agent or BusinessActivityInvestigator(
            select_llm_provider(settings)
        )
        self.risk_agent = risk_agent or RiskInvestigator()
        self.opportunity_agent = opportunity_agent or OpportunityInvestigator()
        self.persistence = InvestigationService(
            engine,
            settings,
            website_agent=self.website_agent,
            legal_agent=self.legal_agent,
            reputation_agent=self.reputation_agent,
            business_agent=self.business_agent,
            risk_agent=self.risk_agent,
            opportunity_agent=self.opportunity_agent,
        )
        self.checkpointer = PostgresCheckpointSaver(engine)
        self.graph = self._compile()

    async def _noop_throttle(self, host: str, delay: float) -> None:
        return None

    async def _is_cancelled(self, job_id: UUID) -> bool:
        async with self.engine.connect() as conn:
            status = await conn.scalar(
                text("SELECT status FROM research_jobs WHERE id=:id"),
                {"id": job_id},
            )
            return bool(status == "CANCELLED")

    def _compile(self) -> Any:
        builder: StateGraph[ResearchState] = StateGraph(ResearchState)
        builder.add_node("resolve_identity", self._resolve_identity)
        builder.add_node("reuse_evidence", self._reuse_evidence)
        builder.add_node("plan_research", self._plan_research)
        builder.add_node("run_website", self._run_website)
        builder.add_node("run_legal", self._run_legal)
        builder.add_node("run_reputation", self._run_reputation)
        builder.add_node("merge_evidence", self._merge_evidence)
        builder.add_node("supplemental_search", self._supplemental_search)
        builder.add_node("run_business", self._run_business)
        builder.add_node("run_risk", self._run_risk)
        builder.add_node("run_opportunity", self._run_opportunity)
        builder.add_node("finalize", self._finalize)

        builder.add_edge(START, "resolve_identity")
        builder.add_conditional_edges(
            "resolve_identity",
            self._route_after_resolve,
            {
                "cancelled": "finalize",
                "reuse": "reuse_evidence",
                "research": "plan_research",
            },
        )
        builder.add_edge("plan_research", "run_website")
        builder.add_edge("plan_research", "run_legal")
        builder.add_edge("plan_research", "run_reputation")
        builder.add_edge(["run_website", "run_legal", "run_reputation"], "merge_evidence")

        builder.add_conditional_edges(
            "merge_evidence",
            self._route_after_merge,
            {
                "cancelled": "finalize",
                "supplement": "supplemental_search",
                "analyze": "analysis_fanout",
            },
        )
        builder.add_node("analysis_fanout", self._analysis_fanout)
        builder.add_edge("reuse_evidence", "analysis_fanout")
        builder.add_edge("supplemental_search", "merge_evidence")

        builder.add_edge("analysis_fanout", "run_business")
        builder.add_edge("analysis_fanout", "run_risk")
        builder.add_edge("analysis_fanout", "run_opportunity")
        builder.add_edge(["run_business", "run_risk", "run_opportunity"], "finalize")
        builder.add_edge("finalize", END)

        return builder.compile(checkpointer=self.checkpointer)

    async def run(self, job_id: UUID) -> ResearchState:
        ctx = await self.persistence.load_job(job_id)
        config: RunnableConfig = {"configurable": {"thread_id": str(job_id)}}
        initial: ResearchState = {
            "job_id": str(ctx.job_id),
            "company_id": str(ctx.company_id),
            "company_name": ctx.name,
            "domain": ctx.domain,
            "website": ctx.website,
            "country": ctx.country,
            "registration_number": ctx.registration_number,
            "inquiry_summary": ctx.inquiry_summary,
            "supplemental_passes": 0,
            "errors": [],
        }
        result: ResearchState = await self.graph.ainvoke(initial, config=config)
        return result

    async def _resolve_identity(self, state: ResearchState) -> dict[str, Any]:
        job_id = UUID(state["job_id"])
        company_id = UUID(state["company_id"])
        if await self._is_cancelled(job_id):
            return {"cancelled": True, "final_status": "CANCELLED"}

        async with self.engine.begin() as conn:
            await transition_job(
                conn,
                job_id,
                "RESOLVING",
                "RESOLVING",
                f"Resolving identity and checking cached evidence for {state['company_name']}",
            )
            fresh_count = await conn.scalar(
                text(
                    """SELECT count(*) FROM evidence
                       WHERE company_id = :c AND expiry > now() AND access_status = 'ok'"""
                ),
                {"c": company_id},
            )
        return {"cancelled": False, "cache_fresh": bool(fresh_count and fresh_count > 0)}

    def _route_after_resolve(self, state: ResearchState) -> str:
        if state.get("cancelled"):
            return "cancelled"
        return "reuse" if state.get("cache_fresh") else "research"

    async def _reuse_evidence(self, state: ResearchState) -> dict[str, Any]:
        job_id = UUID(state["job_id"])
        company_id = UUID(state["company_id"])
        async with self.engine.begin() as conn:
            await transition_job(
                conn,
                job_id,
                "VERIFYING",
                "EVIDENCE_REUSED",
                "Reusing fresh company evidence from cache; regenerating lead analysis",
            )
            rows = (
                await conn.execute(
                    text(
                        """SELECT id, source_type, final_url, title, bounded_excerpt
                           FROM evidence
                           WHERE company_id = :c AND expiry > now() AND access_status = 'ok'
                           ORDER BY retrieval_time DESC LIMIT 20"""
                    ),
                    {"c": company_id},
                )
            ).mappings()
            snippets = [
                EvidenceSnippet(
                    evidence_id=r["id"],
                    source_type=r["source_type"],
                    url=r["final_url"],
                    title=r["title"],
                    excerpt=r["bounded_excerpt"],
                ).model_dump(mode="json")
                for r in rows
            ]
        return {
            "snippets": snippets,
            "website_report": WebsiteReport(
                domain=state.get("domain"),
                website=state.get("website"),
                access_status="ok",
            ).model_dump(mode="json"),
            "legal_report": LegalReport(
                overall_outcome=RegistryOutcome.UNSUPPORTED
            ).model_dump(mode="json"),
            "reputation_report": ReputationReport(
                access_status="website_only"
            ).model_dump(mode="json"),
        }

    async def _plan_research(self, state: ResearchState) -> dict[str, Any]:
        job_id = UUID(state["job_id"])
        async with self.engine.begin() as conn:
            await transition_job(
                conn,
                job_id,
                "RESEARCHING",
                "RESEARCHING",
                "Running parallel website, legal registry, and reputation checks",
            )
        return {}

    async def _run_website(self, state: ResearchState) -> dict[str, Any]:
        if await self._is_cancelled(UUID(state["job_id"])):
            return {"cancelled": True}
        req = CompanyRequest(
            job_id=UUID(state["job_id"]),
            company_id=UUID(state["company_id"]),
            name=state["company_name"],
            domain=state.get("domain"),
            website=state.get("website"),
        )
        try:
            rep = await self.website_agent.investigate(req)
            return {"website_report": rep.model_dump(mode="json")}
        except (httpx.HTTPError, Failure, ValueError, RuntimeError, OSError) as exc:
            return {
                "website_report": WebsiteReport(
                    domain=req.domain, website=req.website, access_status="unavailable"
                ).model_dump(mode="json"),
                "errors": [f"website:{type(exc).__name__}"],
            }

    async def _run_legal(self, state: ResearchState) -> dict[str, Any]:
        if await self._is_cancelled(UUID(state["job_id"])):
            return {"cancelled": True}
        try:
            rep = await self.legal_agent.investigate(
                company_name=state["company_name"],
                country=state.get("country"),
                registration_number=state.get("registration_number"),
                website_names=[],
            )
            return {"legal_report": rep.model_dump(mode="json")}
        except (httpx.HTTPError, Failure, ValueError, RuntimeError, OSError) as exc:
            return {
                "legal_report": LegalReport(
                    overall_outcome=RegistryOutcome.UNAVAILABLE
                ).model_dump(mode="json"),
                "errors": [f"legal:{type(exc).__name__}"],
            }

    async def _run_reputation(self, state: ResearchState) -> dict[str, Any]:
        if await self._is_cancelled(UUID(state["job_id"])):
            return {"cancelled": True}
        req = CompanyRequest(
            job_id=UUID(state["job_id"]),
            company_id=UUID(state["company_id"]),
            name=state["company_name"],
            domain=state.get("domain"),
            website=state.get("website"),
        )
        try:
            rep = await self.reputation_agent.investigate(
                req, WebsiteReport(access_status="ok")
            )
            return {"reputation_report": rep.model_dump(mode="json")}
        except (httpx.HTTPError, Failure, ValueError, RuntimeError, OSError) as exc:
            return {
                "reputation_report": ReputationReport(
                    access_status="unavailable"
                ).model_dump(mode="json"),
                "errors": [f"reputation:{type(exc).__name__}"],
            }

    async def _merge_evidence(self, state: ResearchState) -> dict[str, Any]:
        job_id = UUID(state["job_id"])
        if state.get("cancelled") or await self._is_cancelled(job_id):
            return {"cancelled": True, "final_status": "CANCELLED"}

        web = WebsiteReport.model_validate(
            state.get("website_report") or {"access_status": "skipped"}
        )
        legal = LegalReport.model_validate(
            state.get("legal_report")
            or {"overall_outcome": RegistryOutcome.UNSUPPORTED}
        )
        rep = ReputationReport.model_validate(
            state.get("reputation_report") or {"access_status": "website_only"}
        )

        # Merge website-discovered social profiles into reputation if not already present.
        known_urls = {p.url for p in rep.profiles}
        for url in web.social_profiles:
            if url not in known_urls:
                known_urls.add(url)
                rep.profiles.append(
                    {"platform": "social", "url": url, "origin": "website_link", "identity_matched": True}  # type: ignore[arg-type]
                )

        ctx = JobContext(
            job_id=job_id,
            company_id=UUID(state["company_id"]),
            name=state["company_name"],
            domain=state.get("domain"),
            website=state.get("website"),
            country=state.get("country"),
            registration_number=state.get("registration_number"),
            inquiry_summary=state.get("inquiry_summary"),
        )

        async with self.engine.begin() as conn:
            if state.get("supplemental_passes", 0) == 0:
                await transition_job(
                    conn,
                    job_id,
                    "VERIFYING",
                    "VERIFYING",
                    "Merging and persisting collected evidence",
                )
            snippets = await self.persistence._persist_collection(
                conn, ctx, web, legal, rep
            )

        needs_supp = (
            self.supplemental_search_fn is not None
            and state.get("supplemental_passes", 0) < 1
            and rep.independent_source_count == 0
        )
        return {
            "reputation_report": rep.model_dump(mode="json"),
            "snippets": [s.model_dump(mode="json") for s in snippets],
            "needs_supplemental": needs_supp,
        }

    def _route_after_merge(self, state: ResearchState) -> str:
        if state.get("cancelled"):
            return "cancelled"
        if state.get("needs_supplemental") and state.get("supplemental_passes", 0) < 1:
            return "supplement"
        return "analyze"

    async def _supplemental_search(self, state: ResearchState) -> dict[str, Any]:
        passes = state.get("supplemental_passes", 0) + 1
        if self.supplemental_search_fn is None:
            return {"supplemental_passes": passes, "needs_supplemental": False}
        req = CompanyRequest(
            job_id=UUID(state["job_id"]),
            company_id=UUID(state["company_id"]),
            name=state["company_name"],
            domain=state.get("domain"),
            website=state.get("website"),
        )
        web = WebsiteReport.model_validate(
            state.get("website_report") or {"access_status": "ok"}
        )
        rep = await ReputationInvestigator(self.supplemental_search_fn).investigate(
            req, web
        )
        async with self.engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO research_events(job_id, kind, message) VALUES (:id, 'SUPPLEMENTAL_PASS', 'Executed bounded supplemental search pass')"
                ),
                {"id": UUID(state["job_id"])},
            )
        return {
            "reputation_report": rep.model_dump(mode="json"),
            "supplemental_passes": passes,
            "needs_supplemental": False,
        }

    async def _analysis_fanout(self, state: ResearchState) -> dict[str, Any]:
        return {}

    async def _run_business(self, state: ResearchState) -> dict[str, Any]:
        req = CompanyRequest(
            job_id=UUID(state["job_id"]),
            company_id=UUID(state["company_id"]),
            name=state["company_name"],
            domain=state.get("domain"),
            website=state.get("website"),
        )
        web = WebsiteReport.model_validate(
            state.get("website_report") or {"access_status": "skipped"}
        )
        legal = LegalReport.model_validate(
            state.get("legal_report")
            or {"overall_outcome": RegistryOutcome.UNSUPPORTED}
        )
        rep = ReputationReport.model_validate(
            state.get("reputation_report") or {"access_status": "website_only"}
        )
        snippets = [EvidenceSnippet.model_validate(s) for s in state.get("snippets", [])]
        biz = await self.business_agent.investigate(req, web, legal, rep, snippets)
        return {"business_report": biz.model_dump(mode="json")}

    async def _run_risk(self, state: ResearchState) -> dict[str, Any]:
        web = WebsiteReport.model_validate(
            state.get("website_report") or {"access_status": "skipped"}
        )
        legal = LegalReport.model_validate(
            state.get("legal_report")
            or {"overall_outcome": RegistryOutcome.UNSUPPORTED}
        )
        rep = ReputationReport.model_validate(
            state.get("reputation_report") or {"access_status": "website_only"}
        )
        snippets = [EvidenceSnippet.model_validate(s) for s in state.get("snippets", [])]
        risk = self.risk_agent.investigate(web, legal, rep, snippets)
        return {"risk_report": risk.model_dump(mode="json")}

    async def _run_opportunity(self, state: ResearchState) -> dict[str, Any]:
        web = WebsiteReport.model_validate(
            state.get("website_report") or {"access_status": "skipped"}
        )
        snippets = [EvidenceSnippet.model_validate(s) for s in state.get("snippets", [])]
        biz = BusinessActivityReport()
        opp = self.opportunity_agent.investigate(
            state.get("inquiry_summary"), web, biz, snippets
        )
        return {"opportunity_report": opp.model_dump(mode="json")}

    async def _finalize(self, state: ResearchState) -> dict[str, Any]:
        job_id = UUID(state["job_id"])
        if state.get("cancelled") or await self._is_cancelled(job_id):
            if not await self._is_cancelled(job_id):
                async with self.engine.begin() as conn:
                    await transition_job(
                        conn,
                        job_id,
                        "CANCELLED",
                        "CANCELLED",
                        "Research job cancelled",
                    )
            return {"final_status": "CANCELLED"}

        web = WebsiteReport.model_validate(
            state.get("website_report") or {"access_status": "skipped"}
        )
        legal = LegalReport.model_validate(
            state.get("legal_report")
            or {"overall_outcome": RegistryOutcome.UNSUPPORTED}
        )
        rep = ReputationReport.model_validate(
            state.get("reputation_report") or {"access_status": "website_only"}
        )
        biz = BusinessActivityReport.model_validate(state.get("business_report") or {})
        risk = RiskReport.model_validate(state.get("risk_report") or {})
        opp = OpportunityReport.model_validate(state.get("opportunity_report") or {})

        snippets = [EvidenceSnippet.model_validate(s) for s in state.get("snippets", [])]
        ctx = JobContext(
            job_id=job_id,
            company_id=UUID(state["company_id"]),
            name=state["company_name"],
            domain=state.get("domain"),
            website=state.get("website"),
            country=state.get("country"),
            registration_number=state.get("registration_number"),
            inquiry_summary=state.get("inquiry_summary"),
        )
        async with self.engine.begin() as conn:
            await self.persistence._persist_analysis(
                conn,
                ctx,
                web,
                legal,
                rep,
                biz,
                risk,
                opp,
                datetime.now(UTC),
            )
            await transition_job(
                conn,
                job_id,
                "SCORING",
                "SCORING",
                "Computing deterministic scores and routing",
            )
            _, report_id, scorecard = await self.persistence.persist_scorecard_and_report(
                conn,
                ctx,
                web,
                legal,
                rep,
                biz,
                risk,
                opp,
                snippets,
            )
            await enqueue_crm_callback(conn, self.settings, job_id, report_id)
            await transition_job(
                conn,
                job_id,
                "REPORTING",
                "REPORTING",
                "Generated versioned report",
            )
            if legal.ambiguous or risk.requires_escalation or scorecard.routing == "escalation":
                final_status = "NEEDS_REVIEW"
            elif state.get("errors") or (
                web.website and web.access_status not in {"ok", "skipped"}
            ):
                final_status = "PARTIAL"
            else:
                final_status = "COMPLETED"
            await transition_job(
                conn,
                job_id,
                final_status,
                final_status,
                f"Research workflow finished with status {final_status} (routing={scorecard.routing})",
            )
        return {"final_status": final_status}
