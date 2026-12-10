from enum import StrEnum
from typing import Literal, Protocol
from uuid import UUID

from pydantic import AnyUrl, AwareDatetime, BaseModel, Field


class Outcome(StrEnum):
    OK = "ok"
    EMPTY = "empty"
    DISABLED = "disabled"
    BLOCKED = "blocked"
    QUOTA = "quota_exhausted"
    RATE = "rate_limited"
    TIMEOUT = "timeout"
    BUSY = "busy"
    UNAVAILABLE = "unavailable"
    INVALID = "invalid_response"


class Failure(Exception):
    def __init__(self, outcome: Outcome, cooldown: int = 0, spent: int | None = None):
        super().__init__(outcome.value)
        self.outcome = outcome
        self.cooldown = cooldown
        self.spent = spent


class Source(BaseModel):
    url: AnyUrl
    final_url: AnyUrl
    title: str = Field(max_length=300)
    excerpt: str = Field(max_length=4000)
    retrieved_at: AwareDatetime
    fields: dict[str, str] = Field(default_factory=dict, max_length=16)


class Result(BaseModel):
    outcome: Outcome
    sources: list[Source] = Field(default_factory=list, max_length=5)
    cached: bool = False


class CompanyRequest(BaseModel):
    job_id: UUID
    company_id: UUID
    name: str
    domain: str | None
    website: str | None


class Adapter(Protocol):
    name: str
    capability: str
    max_cost: int

    def available(self) -> bool: ...
    def cache_key(self, request: CompanyRequest) -> str: ...
    async def fetch(self, request: CompanyRequest) -> tuple[Result, int]: ...


class SearchProvider(Adapter, Protocol):
    capability: Literal["search"]


class CrawlProvider(Adapter, Protocol):
    capability: Literal["crawl"]


class DomainProvider(Adapter, Protocol):
    capability: Literal["domain"]


class RegistryProvider(Protocol):
    name: str
    capability: Literal["registry"]

    def available(self) -> bool: ...
    async def lookup(self, name: str, country: str, registration: str | None) -> Result: ...


class LLMProvider(Protocol):
    name: str
    capability: Literal["extraction"]

    def available(self) -> bool: ...
    async def extract(
        self, sources: list[Source], schema: dict[str, object]
    ) -> dict[str, object]: ...
