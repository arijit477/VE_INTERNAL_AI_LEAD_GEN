import asyncio
from uuid import uuid4

import httpx
from pydantic import HttpUrl
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.agents.legal import LegalInvestigator
from app.agents.website import TLSCertInfo, WebsiteInvestigator
from app.intake import LeadInput, ingest
from app.providers.contracts import CompanyRequest
from app.providers.network import PublicHTTP
from app.providers.registry.contracts import RegistryOutcome
from app.providers.registry.providers import (
    CompaniesHouseProvider,
    FcaWarningProvider,
    GleifProvider,
    RegistryRouter,
    SecEdgarProvider,
)
from app.services.evidence import InvestigationService
from app.services.identity import normalize_company_name
from app.settings import Settings

IP = "93.184.216.34"


async def noop_throttle(host: str, delay: float) -> None:
    return None


async def public_resolver(host: str) -> list[str]:
    return [IP]


async def ok_tls(host: str, ip: str, timeout: int = 5) -> TLSCertInfo:
    return TLSCertInfo(
        valid=True,
        subject=f"commonName={host}",
        issuer="commonName=TestCA",
        not_after="2027-01-01T00:00:00Z",
    )


def test_website_investigator_extracts_structure_and_signals() -> None:
    home_html = """<!doctype html>
    <html>
      <head>
        <title>Acme Engineering Ltd</title>
        <meta property="og:site_name" content="Acme Engineering" />
        <script type="application/ld+json">
          {
            "@context": "https://schema.org",
            "@type": "Organization",
            "name": "Acme Engineering",
            "legalName": "Acme Engineering Ltd",
            "email": "hello@acme-synth.example",
            "telephone": "+44 20 7946 0000",
            "address": {
              "streetAddress": "100 Fleet Street",
              "addressLocality": "London",
              "postalCode": "EC4A 2AB",
              "addressCountry": "GB"
            },
            "sameAs": ["https://www.linkedin.com/company/acme-synth"]
          }
        </script>
      </head>
      <body>
        <nav>
          <a href="/about">About Us</a>
          <a href="/services">Services</a>
          <a href="/contact">Contact</a>
          <a href="/legal/privacy">Privacy</a>
        </nav>
        <main>
          <p>We build cloud software. Coming soon: AI portal.</p>
          <a href="mailto:sales@acme-synth.example">Email Sales</a>
          <a href="https://github.com/acme-synth">GitHub</a>
        </main>
        <footer>© 2026 Acme Engineering Ltd</footer>
      </body>
    </html>"""

    async def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.headers.get("host") == "rdap.org":
            return httpx.Response(
                200,
                headers={"content-type": "application/rdap+json"},
                json={
                    "objectClassName": "domain",
                    "ldhName": "acme-synth.example",
                    "events": [
                        {
                            "eventAction": "registration",
                            "eventDate": "2020-05-01T00:00:00Z",
                        }
                    ],
                },
            )
        if path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        if path == "/sitemap.xml":
            return httpx.Response(
                200,
                headers={"content-type": "application/xml"},
                text="<urlset><url><loc>https://acme-synth.example/about</loc></url></urlset>",
            )
        if path == "/":
            return httpx.Response(
                200, headers={"content-type": "text/html"}, text=home_html
            )
        if path == "/about":
            return httpx.Response(
                200,
                headers={"content-type": "text/html"},
                text="<html><title>About</title><body>About Acme Engineering.</body></html>",
            )
        if path == "/services":
            return httpx.Response(
                404, headers={"content-type": "text/html"}, text="Not Found"
            )
        return httpx.Response(
            200,
            headers={"content-type": "text/html"},
            text="<html><title>Page</title><body>Acme Engineering page.</body></html>",
        )

    async def run() -> None:
        net = PublicHTTP(
            noop_throttle,
            timeout=5,
            resolver=public_resolver,
            transport=httpx.MockTransport(handler),
        )
        investigator = WebsiteInvestigator(net, tls_probe=ok_tls)
        req = CompanyRequest(
            job_id=uuid4(),
            company_id=uuid4(),
            name="Completely Different Corp",
            domain="acme-synth.example",
            website="https://acme-synth.example/",
        )
        report = await investigator.investigate(req)
        assert report.access_status == "ok"
        assert report.tls is not None and report.tls.valid is True
        assert report.rdap_registered_at == "2020-05-01T00:00:00Z"
        assert "Acme Engineering" in report.extracted_names
        assert "hello@acme-synth.example" in report.business_emails
        assert "sales@acme-synth.example" in report.business_emails
        assert "100 Fleet Street, London, EC4A 2AB, GB" in report.business_addresses
        assert "https://www.linkedin.com/company/acme-synth" in report.social_profiles
        assert "https://github.com/acme-synth" in report.social_profiles
        assert "coming soon" in report.placeholder_signals
        assert "https://acme-synth.example/services" in report.broken_links
        assert report.page_coverage["about"] == "ok"
        assert report.page_coverage["services"] == "empty"
        assert report.contradictions  # Submitted name shares no tokens
        assert "not proof of business credibility" in report.credibility_note

    asyncio.run(run())


def test_companies_house_unavailable_vs_not_found_and_found() -> None:
    async def run() -> None:
        # 1. Missing API key -> UNAVAILABLE (distinct from NOT_FOUND)
        ch_unconfigured = CompaniesHouseProvider(Settings())
        res_unavail = await ch_unconfigured.lookup("Acme Ltd", "GB", None)
        assert res_unavail.outcome == RegistryOutcome.UNAVAILABLE
        assert "not proof of unregistered" in (res_unavail.note or "")

        # 2. Configured API key -> FOUND with officers & historical aliases
        def ch_handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/company/12345678":
                return httpx.Response(
                    200,
                    json={
                        "company_number": "12345678",
                        "company_name": "ACME SYNTHETIC LTD",
                        "company_status": "active",
                        "date_of_creation": "2019-03-15",
                        "registered_office_address": {
                            "address_line_1": "10 Downing Way",
                            "locality": "London",
                            "postal_code": "SW1A 1AA",
                            "country": "United Kingdom",
                        },
                        "previous_company_names": [{"name": "ACME OLD LTD"}],
                    },
                )
            if request.url.path == "/company/12345678/officers":
                return httpx.Response(
                    200,
                    json={
                        "items": [
                            {
                                "name": "DOE, Jane",
                                "officer_role": "director",
                                "appointed_on": "2019-03-15",
                                "address": {"address_line_1": "PRIVATE HOME"},
                            }
                        ]
                    },
                )
            return httpx.Response(404)

        settings = Settings(companies_house_api_key="test-key")  # type: ignore[arg-type]
        ch = CompaniesHouseProvider(
            settings, transport=httpx.MockTransport(ch_handler)
        )
        res_found = await ch.lookup("Acme Synthetic", "GB", "12345678")
        assert res_found.outcome == RegistryOutcome.FOUND
        cand = res_found.candidates[0]
        assert cand.legal_name == "ACME SYNTHETIC LTD"
        assert "ACME OLD LTD" in cand.aliases
        assert len(cand.officers) == 1
        assert cand.officers[0].name == "DOE, Jane"
        assert "PRIVATE HOME" not in cand.model_dump_json()

        # 3. Unknown company -> NOT_FOUND
        res_missing = await ch.lookup("Missing", "GB", "99999999")
        assert res_missing.outcome == RegistryOutcome.NOT_FOUND

    asyncio.run(run())


def test_sec_edgar_and_gleif_and_router_countries() -> None:
    async def sec_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/files/company_tickers.json":
            return httpx.Response(
                200,
                json={"0": {"cik_str": 320193, "ticker": "SYNTH", "title": "SYNTHETIC CORP"}},
            )
        if request.url.path == "/submissions/CIK0000320193.json":
            return httpx.Response(
                200,
                json={
                    "name": "Synthetic Corp",
                    "sic": "7372",
                    "sicDescription": "Services-Prepackaged Software",
                    "stateOfIncorporation": "DE",
                    "formerNames": [{"name": "Synthetic Software Inc"}],
                    "addresses": {
                        "business": {
                            "street1": "100 Main St",
                            "city": "Austin",
                            "stateOrCountry": "TX",
                            "zipCode": "78701",
                        }
                    },
                },
            )
        return httpx.Response(404)

    async def gleif_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "549300SYNTHETIC00001",
                        "attributes": {
                            "entity": {
                                "legalName": {"name": "Synthetic Corp"},
                                "otherNames": [{"name": "SynthCo"}],
                                "status": "ACTIVE",
                                "creationDate": "2015-01-10T00:00:00Z",
                                "legalAddress": {
                                    "addressLines": ["100 Main St"],
                                    "city": "Austin",
                                    "country": "US",
                                },
                            },
                            "registration": {"status": "ISSUED"},
                        },
                    }
                ]
            },
        )

    async def run() -> None:
        settings = Settings()
        sec = SecEdgarProvider(settings, transport=httpx.MockTransport(sec_handler))
        gleif = GleifProvider(settings, transport=httpx.MockTransport(gleif_handler))
        router = RegistryRouter(settings, sec_edgar=sec, gleif=gleif)

        us_results, _, _ = await router.route("Synthetic Corp", "US", None)
        assert us_results[0].provider == "sec_edgar"
        assert us_results[0].outcome == RegistryOutcome.FOUND
        assert "Synthetic Software Inc" in us_results[0].candidates[0].aliases
        assert us_results[1].provider == "gleif"
        assert us_results[1].outcome == RegistryOutcome.FOUND

        # Unsupported national registry (e.g. DE) returns UNSUPPORTED, not NOT_FOUND
        de_results, _, _ = await router.route("Synthetic GmbH", "DE", None)
        assert de_results[0].outcome == RegistryOutcome.UNSUPPORTED
        assert "not proof of unregistered" in (de_results[0].note or "")

    asyncio.run(run())


def test_ambiguous_entity_matching_and_exact_warning_isolation() -> None:
    async def ch_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/search/companies":
            return httpx.Response(
                200,
                json={
                    "items": [
                        {"company_number": "11111111"},
                        {"company_number": "22222222"},
                    ]
                },
            )
        if request.url.path == "/company/11111111":
            return httpx.Response(
                200,
                json={
                    "company_number": "11111111",
                    "company_name": "NORTHSTAR DIGITAL LTD",
                    "company_status": "active",
                    "registered_office_address": {"country": "United Kingdom"},
                },
            )
        if request.url.path == "/company/22222222":
            return httpx.Response(
                200,
                json={
                    "company_number": "22222222",
                    "company_name": "NORTHSTAR DIGITAL LIMITED",
                    "company_status": "active",
                    "registered_office_address": {"country": "United Kingdom"},
                },
            )
        return httpx.Response(200, json={"items": []})

    async def fca_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json={
                "warnings": [
                    {
                        "name": "Northstar Capital Markets",
                        "title": "Unauthorised firm",
                        "url": "https://www.fca.org.uk/news/warnings/northstar-capital",
                    }
                ]
            },
        )

    async def gleif_empty(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": []})

    async def run() -> None:
        settings = Settings(companies_house_api_key="test-key")  # type: ignore[arg-type]
        router = RegistryRouter(
            settings,
            companies_house=CompaniesHouseProvider(
                settings, transport=httpx.MockTransport(ch_handler)
            ),
            gleif=GleifProvider(settings, transport=httpx.MockTransport(gleif_empty)),
            fca=FcaWarningProvider(settings, transport=httpx.MockTransport(fca_handler)),
        )
        investigator = LegalInvestigator(router)
        report = await investigator.investigate("Northstar Digital", "GB", None)
        assert report.overall_outcome == RegistryOutcome.AMBIGUOUS
        assert report.ambiguous is True
        assert report.primary_record is None
        # Warning for "Northstar Capital Markets" must NOT be attached to "Northstar Digital"
        assert report.warnings == []
        assert normalize_company_name("Northstar Digital Ltd") == "northstar digital"

    asyncio.run(run())


def test_investigation_persists_evidence_and_registry_records(isolated: None) -> None:
    async def run() -> None:
        settings = Settings(companies_house_api_key="test-key")  # type: ignore[arg-type]
        engine = create_async_engine(settings.database_url)
        try:
            async with engine.begin() as conn:
                receipt = await ingest(
                    conn,
                    LeadInput(
                        company_name="Synthetic UK Tech Ltd",
                        website=HttpUrl("https://synth-uk.example.org"),
                        country="GB",
                        registration_number="00001234",
                    ),
                    "test",
                    "phase4-persist",
                    None,
                )

            def web_handler(request: httpx.Request) -> httpx.Response:
                if request.headers.get("host") == "rdap.org":
                    return httpx.Response(404)
                if request.url.path == "/robots.txt":
                    return httpx.Response(200, text="User-agent: *\nAllow: /\n")
                if request.url.path == "/":
                    return httpx.Response(
                        200,
                        headers={"content-type": "text/html"},
                        text="<html><title>Synthetic UK Tech</title><body>Hello</body></html>",
                    )
                return httpx.Response(404)

            def ch_handler(request: httpx.Request) -> httpx.Response:
                if request.url.path == "/company/00001234":
                    return httpx.Response(
                        200,
                        json={
                            "company_number": "00001234",
                            "company_name": "SYNTHETIC UK TECH LTD",
                            "company_status": "active",
                            "date_of_creation": "2021-01-01",
                            "previous_company_names": [{"name": "SYNTHETIC LABS LTD"}],
                        },
                    )
                return httpx.Response(200, json={"items": []})

            def empty_json(request: httpx.Request) -> httpx.Response:
                return httpx.Response(200, json={"data": [], "warnings": []})

            net = PublicHTTP(
                noop_throttle,
                timeout=5,
                resolver=public_resolver,
                transport=httpx.MockTransport(web_handler),
            )
            router = RegistryRouter(
                settings,
                companies_house=CompaniesHouseProvider(
                    settings, transport=httpx.MockTransport(ch_handler)
                ),
                gleif=GleifProvider(settings, transport=httpx.MockTransport(empty_json)),
                fca=FcaWarningProvider(
                    settings, transport=httpx.MockTransport(empty_json)
                ),
            )
            service = InvestigationService(
                engine,
                settings,
                website_agent=WebsiteInvestigator(net, tls_probe=ok_tls),
                legal_agent=LegalInvestigator(router),
            )
            bundle = await service.run(receipt.job_id)
            assert bundle.website.access_status == "ok"
            assert bundle.legal.overall_outcome == RegistryOutcome.FOUND

            async with engine.connect() as conn:
                ev_count = await conn.scalar(
                    text("SELECT count(*) FROM evidence WHERE job_id=:j"),
                    {"j": receipt.job_id},
                )
                reg_count = await conn.scalar(
                    text("SELECT count(*) FROM registry_records WHERE job_id=:j"),
                    {"j": receipt.job_id},
                )
                alias_count = await conn.scalar(
                    text("SELECT count(*) FROM company_aliases WHERE company_id=:c"),
                    {"c": receipt.company_id},
                )
                run_count = await conn.scalar(
                    text("SELECT count(*) FROM agent_runs WHERE job_id=:j"),
                    {"j": receipt.job_id},
                )
            assert ev_count is not None and ev_count >= 2
            assert reg_count == 2  # companies_house + gleif
            assert alias_count is not None and alias_count >= 2
            assert run_count == 6
        finally:
            await engine.dispose()

    asyncio.run(run())
