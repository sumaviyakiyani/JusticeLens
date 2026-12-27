import httpx
from types import SimpleNamespace

from app.services import legal_search
from app.services.legal_search import (
    TavilyLegalSearchProvider,
    _extract_document,
    build_live_query,
    get_live_legal_search_provider,
)


def _response(status_code, payload):
    request = httpx.Request("POST", "https://api.tavily.com/search")
    return httpx.Response(status_code, json=payload, request=request)


def test_tavily_search_prioritizes_selected_and_federal_official_domains():
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs))
        return _response(200, {"results": [{
            "title": "Punjab Industrial and Commercial Employment Standing Orders Ordinance",
            "url": "https://punjablaws.punjab.gov.pk/en/show_article/test",
            "content": "Official text passage",
            "score": 0.9,
        }]})

    result = TavilyLegalSearchProvider(
        "test-key",
        post=post,
        document_extractor=lambda *args: {
            "text": "Official text passage",
            "limit": None,
        },
    ).search(
        "termination notice",
        "Punjab",
    )

    assert result["status"] == "success"
    assert calls[0][0] == "https://api.tavily.com/search"
    assert calls[0][1]["json"]["api_key"] == "test-key"
    assert calls[0][1]["json"]["include_domains"] == [
        "pakistancode.gov.pk",
        "punjablaws.punjab.gov.pk",
        "law.punjab.gov.pk",
    ]
    source = result["sources"][0]
    assert source["source_type"] == "live_web"
    assert source["jurisdiction"] == "Punjab"
    assert source["source_url"].startswith("https://punjablaws.punjab.gov.pk/")
    assert source["verification_status"] == "unverified"
    assert source["retrieval_date"]
    assert "test-key" not in str(result)
    assert "Gazette amendment repeal current status" in calls[1][1]["json"]["query"]


def test_tavily_search_handles_missing_key_without_calling_api():
    calls = []

    def post(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("Tavily must not be called without a key")

    result = TavilyLegalSearchProvider("", post=post).search("test", "Sindh")

    assert result["status"] == "unavailable"
    assert calls == []
    assert result["sources"] == []


def test_tavily_search_handles_timeout():
    def post(*args, **kwargs):
        raise httpx.ReadTimeout("timed out")

    result = TavilyLegalSearchProvider("test-key", post=post).search("test", "KP")

    assert result["status"] == "timeout"
    assert result["sources"] == []


def test_tavily_search_handles_rate_limit():
    def post(*args, **kwargs):
        return _response(429, {"detail": "rate limited"})

    result = TavilyLegalSearchProvider("test-key", post=post).search("test", "Balochistan")

    assert result["status"] == "rate_limited"
    assert result["sources"] == []


def test_tavily_search_handles_api_error():
    def post(*args, **kwargs):
        return _response(500, {"detail": "server error"})

    result = TavilyLegalSearchProvider("test-key", post=post).search("test", "ICT")

    assert result["status"] == "error"
    assert result["sources"] == []


def test_live_provider_reads_tavily_key_from_backend_settings(monkeypatch):
    monkeypatch.setattr(
        legal_search,
        "get_settings",
        lambda: SimpleNamespace(tavily_api_key="test-key"),
    )

    provider = get_live_legal_search_provider()

    assert isinstance(provider, TavilyLegalSearchProvider)
    assert provider.api_key == "test-key"


def test_live_query_adds_employment_duration_and_legal_terminology():
    query = build_live_query(
        "I am a permanent employee in Punjab and worked for 5 years. My employer dismissed me without notice.",
        "Punjab",
    )

    assert "permanent employee" in query
    assert "5 years" in query
    assert "Punjab" in query
    assert "Standing Orders" in query
    assert "termination notice" in query


def test_relevant_legislation_outranks_unrelated_manual():
    def post(url, **kwargs):
        if "Gazette amendment" in kwargs["json"]["query"]:
            return _response(200, {"results": []})
        return _response(200, {"results": [
            {
                "title": "Punjab Human Resource Manual",
                "url": "https://punjablaws.punjab.gov.pk/hr-manual",
                "content": "Departmental human resource policy",
                "score": 0.99,
            },
            {
                "title": "Punjab Industrial and Commercial Employment (Standing Orders) Ordinance",
                "url": "https://punjablaws.punjab.gov.pk/standing-orders",
                "content": "Termination of employment and notice provisions",
                "score": 0.75,
            },
        ]})

    result = TavilyLegalSearchProvider(
        "test-key",
        post=post,
        document_extractor=lambda *args: {"text": "", "limit": "Document unavailable"},
    ).search("termination notice permanent employee", "Punjab")

    assert result["sources"][0]["title"].startswith("Punjab Industrial")
    assert result["sources"][0]["document_type"] == "legislation"
    assert all("manual" not in source["title"].casefold() for source in result["sources"])


def test_irrelevant_departmental_result_is_rejected():
    def post(url, **kwargs):
        if "Gazette amendment" in kwargs["json"]["query"]:
            return _response(200, {"results": []})
        return _response(200, {"results": [{
            "title": "Punjab University Education Rules and Human Resource Manual",
            "url": "https://punjablaws.punjab.gov.pk/education-manual",
            "content": "University staff and education regulations",
            "score": 0.99,
        }]})

    result = TavilyLegalSearchProvider(
        "test-key",
        post=post,
        document_extractor=lambda *args: {"text": "", "limit": "Document unavailable"},
    ).search("termination notice", "Punjab")

    assert result["status"] == "no_results"
    assert result["sources"] == []


def test_pdf_text_extraction_and_exact_provision_verification(monkeypatch):
    calls = []

    def get(url, **kwargs):
        calls.append((url, kwargs))
        request = httpx.Request("GET", url)
        return httpx.Response(200, content=b"%PDF-test", request=request)

    monkeypatch.setattr(
        "app.services.legal_search.detect_kind",
        lambda data: "pdf",
    )
    monkeypatch.setattr(
        "app.services.legal_search.extract",
        lambda data, kind: SimpleNamespace(
            text="12. Termination of employment. A permanent workman shall receive notice.",
            warnings=[],
        ),
    )

    extracted = _extract_document(
        "https://punjablaws.punjab.gov.pk/uploads/standing-orders.pdf",
        get=get,
    )

    assert extracted["text"].startswith("12. Termination")
    assert calls[0][0].endswith("standing-orders.pdf")

    def post(url, **kwargs):
        if "Gazette amendment" in kwargs["json"]["query"]:
            return _response(200, {"results": []})
        return _response(200, {"results": [{
            "title": "Industrial and Commercial Employment Standing Orders",
            "url": "https://punjablaws.punjab.gov.pk/standing-orders.pdf",
            "content": "Tavily summary",
            "score": 0.9,
        }]})

    result = TavilyLegalSearchProvider(
        "test-key",
        post=post,
        document_extractor=lambda *args: extracted,
    ).search("Standing Orders termination notice", "Punjab")

    source = result["sources"][0]
    assert source["exact_provision"] == "Standing Order 12"
    assert "Termination of employment" in source["supporting_passage"]
    assert source["extraction_status"] == "extracted"


def test_amendment_status_remains_unverified_and_no_provision_is_fabricated():
    def post(url, **kwargs):
        if "Gazette amendment" in kwargs["json"]["query"]:
            return _response(200, {"results": []})
        return _response(200, {"results": [{
            "title": "Punjab Industrial and Commercial Employment Act",
            "url": "https://punjablaws.punjab.gov.pk/employment-act",
            "content": "Termination rules are discussed.",
            "score": 0.9,
        }]})

    result = TavilyLegalSearchProvider(
        "test-key",
        post=post,
        document_extractor=lambda *args: {
            "text": "A general discussion of termination rules without a numbered provision.",
            "limit": None,
        },
    ).search("termination notice", "Punjab")

    source = result["sources"][0]
    assert source["verification_status"] == "unverified"
    assert source["amendment_status"] == "unverified"
    assert source["repeal_status"] == "unverified"
    assert source["exact_provision"] is None
    assert source["supporting_passage"] is None


def test_non_employment_query_is_not_steered_to_employment_law():
    from app.services.legal_search import build_status_query

    question = "My landlord has not returned my deposit."
    for query in (build_live_query(question, "Sindh"), build_status_query(question, "Sindh")):
        assert "Standing Orders" not in query and "wages" not in query


def test_identifiers_are_removed_before_live_search():
    from app.services.legal_search import redact_identifiers

    text = redact_identifiers("CNIC 35202-1234567-1, phone 0300-1234567, mail a.b@example.com, section 12 of 1968")
    for secret in ("35202", "1234567", "example.com"):
        assert secret not in text
    assert "section 12 of 1968" in text
