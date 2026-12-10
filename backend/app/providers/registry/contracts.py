"""Contracts for A2 business registration and regulatory warning providers."""

from datetime import datetime
from enum import StrEnum
from typing import Any, Protocol

from pydantic import BaseModel, Field


class RegistryOutcome(StrEnum):
    FOUND = "FOUND"
    NOT_FOUND = "NOT_FOUND"
    AMBIGUOUS = "AMBIGUOUS"
    UNAVAILABLE = "UNAVAILABLE"
    UNSUPPORTED = "UNSUPPORTED"
    RATE_LIMITED = "RATE_LIMITED"


class RegistryOfficer(BaseModel):
    name: str
    role: str | None = None
    appointed_on: str | None = None
    resigned_on: str | None = None


class RegistryWarning(BaseModel):
    source: str
    title: str
    url: str
    published_at: str | None = None
    matched_name: str


class RegistryCandidate(BaseModel):
    provider: str
    country: str | None = None
    registration_number: str
    legal_name: str
    aliases: list[str] = Field(default_factory=list)
    status: str | None = None
    incorporation_date: str | None = None
    registered_address: str | None = None
    officers: list[RegistryOfficer] = Field(default_factory=list)
    warnings: list[RegistryWarning] = Field(default_factory=list)
    source_url: str
    retrieved_at: datetime
    raw_summary: dict[str, Any] = Field(default_factory=dict)


class RegistryLookupResult(BaseModel):
    provider: str
    country: str | None = None
    outcome: RegistryOutcome
    candidates: list[RegistryCandidate] = Field(default_factory=list)
    note: str | None = None
    retrieved_at: datetime


class RegistryAdapter(Protocol):
    name: str
    supported_countries: frozenset[str]

    def available(self) -> bool: ...

    async def lookup(
        self, name: str, country: str | None, registration: str | None
    ) -> RegistryLookupResult: ...
