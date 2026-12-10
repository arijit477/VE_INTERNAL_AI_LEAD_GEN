"""Registry adapters (Companies House, SEC EDGAR, GLEIF LEI, FCA) and country router."""

import re
from datetime import UTC, datetime
from typing import Any

import httpx

from app.providers.registry.contracts import (
    RegistryAdapter,
    RegistryCandidate,
    RegistryLookupResult,
    RegistryOfficer,
    RegistryOutcome,
    RegistryWarning,
)
from app.settings import Settings

EU_COUNTRIES = frozenset(
    {
        "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE",
        "GR", "HU", "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT",
        "RO", "SK", "SI", "ES", "SE",
    }
)
EXTENDED_UNSUPPORTED = EU_COUNTRIES | frozenset({"CA", "IN", "AU"})


def _now() -> datetime:
    return datetime.now(UTC)


def _join_address(parts: list[str | None]) -> str | None:
    cleaned = [p.strip() for p in parts if p and p.strip()]
    return ", ".join(cleaned)[:300] if cleaned else None


def _norm(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", value.lower()))


class CompaniesHouseProvider:
    name = "companies_house"
    supported_countries = frozenset({"GB", "UK"})

    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.settings = settings
        self.transport = transport

    def available(self) -> bool:
        return bool(self.settings.companies_house_api_key.get_secret_value().strip())

    async def lookup(
        self, name: str, country: str | None, registration: str | None
    ) -> RegistryLookupResult:
        now = _now()
        if not self.available():
            return RegistryLookupResult(
                provider=self.name,
                country="GB",
                outcome=RegistryOutcome.UNAVAILABLE,
                note="Companies House API key is not configured; registry unavailable (not proof of unregistered business).",
                retrieved_at=now,
            )

        key = self.settings.companies_house_api_key.get_secret_value().strip()
        timeout = self.settings.provider_timeout_seconds
        try:
            async with httpx.AsyncClient(
                base_url="https://api.company-information.service.gov.uk",
                auth=(key, ""),
                timeout=timeout,
                transport=self.transport,
            ) as client:
                numbers: list[str] = []
                if registration:
                    numbers = [registration.strip().upper()]
                else:
                    search_resp = await client.get(
                        "/search/companies",
                        params={"q": name, "items_per_page": 5},
                    )
                    if search_resp.status_code == 429:
                        return RegistryLookupResult(
                            provider=self.name,
                            country="GB",
                            outcome=RegistryOutcome.RATE_LIMITED,
                            retrieved_at=now,
                        )
                    if search_resp.status_code in (401, 403) or search_resp.status_code >= 500:
                        return RegistryLookupResult(
                            provider=self.name,
                            country="GB",
                            outcome=RegistryOutcome.UNAVAILABLE,
                            retrieved_at=now,
                        )
                    if search_resp.status_code == 404:
                        return RegistryLookupResult(
                            provider=self.name,
                            country="GB",
                            outcome=RegistryOutcome.NOT_FOUND,
                            retrieved_at=now,
                        )
                    search_resp.raise_for_status()
                    items = search_resp.json().get("items", [])
                    for item in items[:3]:
                        num = item.get("company_number")
                        if isinstance(num, str) and num.strip():
                            numbers.append(num.strip())

                if not numbers:
                    return RegistryLookupResult(
                        provider=self.name,
                        country="GB",
                        outcome=RegistryOutcome.NOT_FOUND,
                        retrieved_at=now,
                    )

                candidates: list[RegistryCandidate] = []
                for idx, number in enumerate(numbers):
                    prof_resp = await client.get(f"/company/{number}")
                    if prof_resp.status_code == 404:
                        continue
                    if prof_resp.status_code == 429:
                        return RegistryLookupResult(
                            provider=self.name,
                            country="GB",
                            outcome=RegistryOutcome.RATE_LIMITED,
                            retrieved_at=now,
                        )
                    if prof_resp.status_code >= 500 or prof_resp.status_code in (401, 403):
                        return RegistryLookupResult(
                            provider=self.name,
                            country="GB",
                            outcome=RegistryOutcome.UNAVAILABLE,
                            retrieved_at=now,
                        )
                    prof_resp.raise_for_status()
                    data: dict[str, Any] = prof_resp.json()
                    officers: list[RegistryOfficer] = []
                    if idx == 0:
                        officers = await self._fetch_officers(client, number)
                    candidates.append(self._parse_profile(data, officers, now))

                if not candidates:
                    return RegistryLookupResult(
                        provider=self.name,
                        country="GB",
                        outcome=RegistryOutcome.NOT_FOUND,
                        retrieved_at=now,
                    )
                outcome = (
                    RegistryOutcome.FOUND
                    if len(candidates) == 1
                    else RegistryOutcome.AMBIGUOUS
                )
                return RegistryLookupResult(
                    provider=self.name,
                    country="GB",
                    outcome=outcome,
                    candidates=candidates,
                    retrieved_at=now,
                )
        except (httpx.HTTPError, ValueError):
            return RegistryLookupResult(
                provider=self.name,
                country="GB",
                outcome=RegistryOutcome.UNAVAILABLE,
                retrieved_at=now,
            )

    async def _fetch_officers(
        self, client: httpx.AsyncClient, number: str
    ) -> list[RegistryOfficer]:
        try:
            resp = await client.get(
                f"/company/{number}/officers", params={"items_per_page": 10}
            )
            if resp.status_code != 200:
                return []
            items = resp.json().get("items", [])
            officers: list[RegistryOfficer] = []
            for item in items:
                if not isinstance(item, dict) or not item.get("name"):
                    continue
                # Omit home addresses and personal DOBs; retain only public corporate role.
                officers.append(
                    RegistryOfficer(
                        name=str(item["name"]),
                        role=str(item["officer_role"]) if item.get("officer_role") else None,
                        appointed_on=(
                            str(item["appointed_on"]) if item.get("appointed_on") else None
                        ),
                        resigned_on=(
                            str(item["resigned_on"]) if item.get("resigned_on") else None
                        ),
                    )
                )
            return officers
        except (httpx.HTTPError, ValueError):
            return []

    def _parse_profile(
        self,
        data: dict[str, Any],
        officers: list[RegistryOfficer],
        now: datetime,
    ) -> RegistryCandidate:
        number = str(data.get("company_number", ""))
        addr = data.get("registered_office_address") or {}
        formatted_addr = _join_address(
            [
                addr.get("address_line_1"),
                addr.get("address_line_2"),
                addr.get("locality"),
                addr.get("region"),
                addr.get("postal_code"),
                addr.get("country"),
            ]
        )
        aliases = [
            str(prev["name"])
            for prev in data.get("previous_company_names", [])
            if isinstance(prev, dict) and prev.get("name")
        ]
        return RegistryCandidate(
            provider=self.name,
            country="GB",
            registration_number=number,
            legal_name=str(data.get("company_name", "")),
            aliases=aliases,
            status=str(data["company_status"]) if data.get("company_status") else None,
            incorporation_date=(
                str(data["date_of_creation"]) if data.get("date_of_creation") else None
            ),
            registered_address=formatted_addr,
            officers=officers,
            source_url=f"https://find-and-update.company-information.service.gov.uk/company/{number}",
            retrieved_at=now,
            raw_summary={
                "type": data.get("type"),
                "sic_codes": data.get("sic_codes", []),
                "jurisdiction": data.get("jurisdiction"),
            },
        )


class SecEdgarProvider:
    name = "sec_edgar"
    supported_countries = frozenset({"US"})

    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.settings = settings
        self.transport = transport

    def available(self) -> bool:
        return True

    async def lookup(
        self, name: str, country: str | None, registration: str | None
    ) -> RegistryLookupResult:
        now = _now()
        headers = {"User-Agent": self.settings.sec_user_agent}
        timeout = self.settings.provider_timeout_seconds
        note = "SEC EDGAR covers SEC filers only; US state corporate registries are separate."
        try:
            async with httpx.AsyncClient(
                headers=headers,
                timeout=timeout,
                transport=self.transport,
            ) as client:
                ciks: list[str] = []
                if registration and registration.strip().isdigit():
                    ciks = [registration.strip().zfill(10)]
                else:
                    tickers_resp = await client.get(
                        "https://www.sec.gov/files/company_tickers.json"
                    )
                    if tickers_resp.status_code == 429:
                        return RegistryLookupResult(
                            provider=self.name,
                            country="US",
                            outcome=RegistryOutcome.RATE_LIMITED,
                            note=note,
                            retrieved_at=now,
                        )
                    if tickers_resp.status_code >= 500:
                        return RegistryLookupResult(
                            provider=self.name,
                            country="US",
                            outcome=RegistryOutcome.UNAVAILABLE,
                            note=note,
                            retrieved_at=now,
                        )
                    tickers_resp.raise_for_status()
                    target_norm = _norm(name)
                    target_tokens = set(target_norm.split())
                    raw_map: dict[str, dict[str, Any]] = tickers_resp.json()
                    scored: list[tuple[int, str]] = []
                    for entry in raw_map.values():
                        title = str(entry.get("title", ""))
                        cik_val = entry.get("cik_str")
                        if not title or cik_val is None:
                            continue
                        title_norm = _norm(title)
                        if title_norm == target_norm:
                            scored.append((100, str(cik_val).zfill(10)))
                        elif target_tokens and target_tokens.issubset(
                            set(title_norm.split())
                        ):
                            scored.append((50, str(cik_val).zfill(10)))
                    scored.sort(key=lambda pair: pair[0], reverse=True)
                    ciks = [cik for _, cik in scored[:3]]

                if not ciks:
                    return RegistryLookupResult(
                        provider=self.name,
                        country="US",
                        outcome=RegistryOutcome.NOT_FOUND,
                        note=note,
                        retrieved_at=now,
                    )

                candidates: list[RegistryCandidate] = []
                for cik in ciks:
                    sub_resp = await client.get(
                        f"https://data.sec.gov/submissions/CIK{cik}.json"
                    )
                    if sub_resp.status_code == 404:
                        continue
                    if sub_resp.status_code == 429:
                        return RegistryLookupResult(
                            provider=self.name,
                            country="US",
                            outcome=RegistryOutcome.RATE_LIMITED,
                            note=note,
                            retrieved_at=now,
                        )
                    if sub_resp.status_code >= 500:
                        return RegistryLookupResult(
                            provider=self.name,
                            country="US",
                            outcome=RegistryOutcome.UNAVAILABLE,
                            note=note,
                            retrieved_at=now,
                        )
                    sub_resp.raise_for_status()
                    candidates.append(self._parse_submission(cik, sub_resp.json(), now))

                if not candidates:
                    return RegistryLookupResult(
                        provider=self.name,
                        country="US",
                        outcome=RegistryOutcome.NOT_FOUND,
                        note=note,
                        retrieved_at=now,
                    )
                outcome = (
                    RegistryOutcome.FOUND
                    if len(candidates) == 1
                    else RegistryOutcome.AMBIGUOUS
                )
                return RegistryLookupResult(
                    provider=self.name,
                    country="US",
                    outcome=outcome,
                    candidates=candidates,
                    note=note,
                    retrieved_at=now,
                )
        except (httpx.HTTPError, ValueError):
            return RegistryLookupResult(
                provider=self.name,
                country="US",
                outcome=RegistryOutcome.UNAVAILABLE,
                note=note,
                retrieved_at=now,
            )

    def _parse_submission(
        self, cik: str, data: dict[str, Any], now: datetime
    ) -> RegistryCandidate:
        addr = (data.get("addresses") or {}).get("business") or {}
        formatted_addr = _join_address(
            [
                addr.get("street1"),
                addr.get("street2"),
                addr.get("city"),
                addr.get("stateOrCountry"),
                addr.get("zipCode"),
            ]
        )
        aliases = [
            str(item["name"])
            for item in data.get("formerNames", [])
            if isinstance(item, dict) and item.get("name")
        ]
        return RegistryCandidate(
            provider=self.name,
            country="US",
            registration_number=cik,
            legal_name=str(data.get("name", "")),
            aliases=aliases,
            status="sec_filer",
            registered_address=formatted_addr,
            source_url=f"https://www.sec.gov/edgar/browse/?CIK={cik}",
            retrieved_at=now,
            raw_summary={
                "sic": data.get("sic"),
                "sicDescription": data.get("sicDescription"),
                "stateOfIncorporation": data.get("stateOfIncorporation"),
                "tickers": data.get("tickers", []),
            },
        )


class GleifProvider:
    name = "gleif"
    supported_countries: frozenset[str] = frozenset()

    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.settings = settings
        self.transport = transport

    def available(self) -> bool:
        return True

    async def lookup(
        self, name: str, country: str | None, registration: str | None
    ) -> RegistryLookupResult:
        now = _now()
        note = "GLEIF covers entities with a Legal Entity Identifier (LEI) only."
        timeout = self.settings.provider_timeout_seconds
        try:
            async with httpx.AsyncClient(
                base_url="https://api.gleif.org/api/v1",
                timeout=timeout,
                transport=self.transport,
            ) as client:
                if registration and re.fullmatch(r"[A-Za-z0-9]{20}", registration.strip()):
                    lei = registration.strip().upper()
                    resp = await client.get(f"/lei-records/{lei}")
                    if resp.status_code == 404:
                        return RegistryLookupResult(
                            provider=self.name,
                            country=country,
                            outcome=RegistryOutcome.NOT_FOUND,
                            note=note,
                            retrieved_at=now,
                        )
                    if resp.status_code == 429:
                        return RegistryLookupResult(
                            provider=self.name,
                            country=country,
                            outcome=RegistryOutcome.RATE_LIMITED,
                            note=note,
                            retrieved_at=now,
                        )
                    if resp.status_code >= 500:
                        return RegistryLookupResult(
                            provider=self.name,
                            country=country,
                            outcome=RegistryOutcome.UNAVAILABLE,
                            note=note,
                            retrieved_at=now,
                        )
                    resp.raise_for_status()
                    records = [resp.json().get("data")]
                else:
                    params: dict[str, str | int] = {
                        "filter[entity.legalName]": name,
                        "page[size]": 5,
                    }
                    if country:
                        params["filter[entity.legalAddress.country]"] = country.upper()
                    resp = await client.get("/lei-records", params=params)
                    if resp.status_code == 429:
                        return RegistryLookupResult(
                            provider=self.name,
                            country=country,
                            outcome=RegistryOutcome.RATE_LIMITED,
                            note=note,
                            retrieved_at=now,
                        )
                    if resp.status_code >= 500:
                        return RegistryLookupResult(
                            provider=self.name,
                            country=country,
                            outcome=RegistryOutcome.UNAVAILABLE,
                            note=note,
                            retrieved_at=now,
                        )
                    resp.raise_for_status()
                    records = resp.json().get("data", [])

                candidates = [
                    self._parse_record(rec, now)
                    for rec in records
                    if isinstance(rec, dict) and rec.get("id")
                ]
                if not candidates:
                    return RegistryLookupResult(
                        provider=self.name,
                        country=country,
                        outcome=RegistryOutcome.NOT_FOUND,
                        note=note,
                        retrieved_at=now,
                    )
                outcome = (
                    RegistryOutcome.FOUND
                    if len(candidates) == 1
                    else RegistryOutcome.AMBIGUOUS
                )
                return RegistryLookupResult(
                    provider=self.name,
                    country=country,
                    outcome=outcome,
                    candidates=candidates[:3],
                    note=note,
                    retrieved_at=now,
                )
        except (httpx.HTTPError, ValueError):
            return RegistryLookupResult(
                provider=self.name,
                country=country,
                outcome=RegistryOutcome.UNAVAILABLE,
                note=note,
                retrieved_at=now,
            )

    def _parse_record(self, rec: dict[str, Any], now: datetime) -> RegistryCandidate:
        lei = str(rec.get("id", ""))
        attrs = rec.get("attributes") or {}
        entity = attrs.get("entity") or {}
        legal_name = str((entity.get("legalName") or {}).get("name", ""))
        aliases = [
            str(other["name"])
            for other in entity.get("otherNames", [])
            if isinstance(other, dict) and other.get("name")
        ]
        addr = entity.get("legalAddress") or {}
        lines = addr.get("addressLines") or []
        formatted_addr = _join_address(
            [
                *(str(line) for line in lines[:2]),
                addr.get("city"),
                addr.get("region"),
                addr.get("postalCode"),
                addr.get("country"),
            ]
        )
        reg = attrs.get("registration") or {}
        return RegistryCandidate(
            provider=self.name,
            country=str(addr["country"]) if addr.get("country") else None,
            registration_number=lei,
            legal_name=legal_name,
            aliases=aliases,
            status=str(entity["status"]) if entity.get("status") else None,
            incorporation_date=(
                str(entity["creationDate"])[:10]
                if entity.get("creationDate")
                else (
                    str(reg["initialRegistrationDate"])[:10]
                    if reg.get("initialRegistrationDate")
                    else None
                )
            ),
            registered_address=formatted_addr,
            source_url=f"https://search.gleif.org/#/record/{lei}",
            retrieved_at=now,
            raw_summary={
                "registration_status": reg.get("status"),
                "jurisdiction": entity.get("jurisdiction"),
            },
        )


class FcaWarningProvider:
    """UK FCA unauthorised firms warning list check."""

    name = "fca_warnings"

    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.settings = settings
        self.transport = transport

    async def check(self, name: str) -> tuple[str, list[RegistryWarning]]:
        try:
            async with httpx.AsyncClient(
                timeout=self.settings.provider_timeout_seconds,
                transport=self.transport,
            ) as client:
                resp = await client.get(
                    "https://www.fca.org.uk/consumers/warning-list-unauthorised-firms",
                    params={"search": name, "format": "json"},
                )
                if resp.status_code == 429:
                    return RegistryOutcome.RATE_LIMITED.value, []
                if resp.status_code >= 500 or resp.status_code in (401, 403, 404):
                    return RegistryOutcome.UNAVAILABLE.value, []
                if "json" not in resp.headers.get("content-type", "").lower():
                    return RegistryOutcome.UNAVAILABLE.value, []
                items = resp.json().get("warnings", [])
                warnings: list[RegistryWarning] = []
                for item in items[:5]:
                    if not isinstance(item, dict) or not item.get("name"):
                        continue
                    warnings.append(
                        RegistryWarning(
                            source=self.name,
                            title=str(item.get("title", "FCA Warning List entry")),
                            url=str(
                                item.get(
                                    "url",
                                    "https://www.fca.org.uk/consumers/warning-list-unauthorised-firms",
                                )
                            ),
                            published_at=(
                                str(item["published_at"])
                                if item.get("published_at")
                                else None
                            ),
                            matched_name=str(item["name"]),
                        )
                    )
                return RegistryOutcome.FOUND.value if warnings else RegistryOutcome.NOT_FOUND.value, warnings
        except (httpx.HTTPError, ValueError):
            return RegistryOutcome.UNAVAILABLE.value, []


class RegistryRouter:
    def __init__(
        self,
        settings: Settings,
        companies_house: RegistryAdapter | None = None,
        sec_edgar: RegistryAdapter | None = None,
        gleif: RegistryAdapter | None = None,
        fca: FcaWarningProvider | None = None,
    ):
        self.companies_house = companies_house or CompaniesHouseProvider(settings)
        self.sec_edgar = sec_edgar or SecEdgarProvider(settings)
        self.gleif = gleif or GleifProvider(settings)
        self.fca = fca or FcaWarningProvider(settings)

    async def route(
        self, name: str, country: str | None, registration: str | None
    ) -> tuple[list[RegistryLookupResult], list[RegistryWarning], str]:
        code = country.upper() if country else None
        results: list[RegistryLookupResult] = []
        warnings: list[RegistryWarning] = []
        warning_status = "not_applicable"

        if code in {"GB", "UK"}:
            results.append(await self.companies_house.lookup(name, "GB", registration))
            warning_status, warnings = await self.fca.check(name)
        elif code == "US":
            results.append(await self.sec_edgar.lookup(name, "US", registration))
        elif code in EXTENDED_UNSUPPORTED:
            results.append(
                RegistryLookupResult(
                    provider=f"national_registry_{code.lower()}",
                    country=code,
                    outcome=RegistryOutcome.UNSUPPORTED,
                    note=f"No unauthenticated free national registry adapter is configured for {code}; unsupported is not proof of unregistered business.",
                    retrieved_at=_now(),
                )
            )
        else:
            results.append(
                RegistryLookupResult(
                    provider="national_registry",
                    country=code,
                    outcome=RegistryOutcome.UNSUPPORTED,
                    note="Country unknown or unsupported for national registry lookup; checking supplementary GLEIF LEI only.",
                    retrieved_at=_now(),
                )
            )

        results.append(await self.gleif.lookup(name, code, registration))
        return results, warnings, warning_status
