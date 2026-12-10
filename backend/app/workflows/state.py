"""Typed LangGraph state for bounded lead research."""

import operator
from typing import Annotated, Any, TypedDict


class ResearchState(TypedDict, total=False):
    job_id: str
    company_id: str
    company_name: str
    domain: str | None
    website: str | None
    country: str | None
    registration_number: str | None
    inquiry_summary: str | None
    cache_fresh: bool
    cancelled: bool
    supplemental_passes: int
    needs_supplemental: bool
    website_report: dict[str, Any] | None
    legal_report: dict[str, Any] | None
    reputation_report: dict[str, Any] | None
    snippets: list[dict[str, Any]]
    business_report: dict[str, Any] | None
    risk_report: dict[str, Any] | None
    opportunity_report: dict[str, Any] | None
    final_status: str
    errors: Annotated[list[str], operator.add]
