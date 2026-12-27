from datetime import date
import re
from typing import Protocol
from urllib.parse import urljoin, urlparse

import httpx

from ..config import get_settings
from ..extraction import ExtractionError, detect_kind, extract


Jurisdiction = str


OFFICIAL_PORTALS = {
    "Federal": {
        "name": "Pakistan Code",
        "url": "https://pakistancode.gov.pk/",
        "capability": "Official federal law portal; public search API capability was not identified.",
    },
    "Punjab": {
        "name": "Punjab Laws Portal",
        "url": "https://punjablaws.punjab.gov.pk/",
        "capability": "Advance search by title, keyword, law number, department, category and year.",
    },
    "Sindh": {
        "name": "Law Department, Government of Sindh",
        "url": "https://www.sindhlaws.gov.pk/",
        "capability": "Official gazette browsing by assembly tenure; public search API capability was not identified.",
    },
    "KP": {
        "name": "KP Code",
        "url": "https://kpcode.kp.gov.pk/",
        "capability": "Official KP law portal; public search API capability was not identified.",
    },
    "Balochistan": {
        "name": "Government of Balochistan - Departments Acts",
        "url": "https://balochistan.gov.pk/departments-acts/",
        "capability": "Official acts/rules listing and document download links; public search API capability was not identified.",
    },
    "ICT": {
        "name": "ICT Administration",
        "url": "https://ictadministration.gov.pk/",
        "capability": "Official ICT government portal; legal act search capability was not identified.",
    },
}

OFFICIAL_DOMAINS = {
    "Federal": ["pakistancode.gov.pk"],
    "Punjab": ["punjablaws.punjab.gov.pk", "law.punjab.gov.pk"],
    "Sindh": ["sindhlaws.gov.pk"],
    "KP": ["kpcode.kp.gov.pk"],
    "Balochistan": ["balochistan.gov.pk"],
    "ICT": ["ictadministration.gov.pk"],
}

MAX_LIVE_DOCUMENT_BYTES = 25 * 1024 * 1024
MAX_DOCUMENT_REDIRECTS = 3
RANK_THRESHOLD = 0.35
EMPLOYMENT_TOPIC = re.compile(
    r"\b(?:employ\w*|workman|workers?|wages?|salary|dismiss\w*|fired|job|labou?r|standing orders?|resign\w*|gratuity)\b", re.I
)
_PERSONAL_IDENTIFIERS = [
    re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),  # email
    re.compile(r"\bPK\d{2}[ ]?[A-Z]{4}(?:[ ]?\d){16}\b", re.I),  # IBAN
    re.compile(r"\b\d{5}[- ]?\d{7}[- ]?\d\b"),  # CNIC
    re.compile(r"(?<!\d)(?:\+92|0092|0)[- ]?3\d{2}[- ]?\d{7}(?!\d)"),  # mobile
]


def redact_identifiers(text: str) -> str:
    """Strip common identifiers before text leaves for the search provider. Names and addresses are NOT detected."""
    for pattern in _PERSONAL_IDENTIFIERS:
        text = pattern.sub("[removed]", text)
    return text


class LegalSearchProvider(Protocol):
    def search(self, query: str, jurisdiction: Jurisdiction) -> dict:
        ...


class UnavailableLegalSearchProvider:
    def search(self, query: str, jurisdiction: Jurisdiction) -> dict:
        del query
        return {
            "status": "unavailable",
            "message": "Live legal research is unavailable because no configured search provider is connected.",
            "sources": [],
            "official_portals": official_portals(jurisdiction),
        }


class TavilyLegalSearchProvider:
    def __init__(
        self,
        api_key: str,
        post=httpx.post,
        get=httpx.get,
        document_extractor=None,
    ):
        self.api_key = api_key.strip()
        self.post = post
        self.get = get
        self.document_extractor = document_extractor or _extract_document

    def search(self, query: str, jurisdiction: Jurisdiction) -> dict:
        if not self.api_key:
            return {
                "status": "unavailable",
                "message": "Live legal research is unavailable because TAVILY_API_KEY is not configured.",
                "sources": [],
                "official_portals": official_portals(jurisdiction),
            }

        query = redact_identifiers(query)
        domains = _search_domains(jurisdiction)
        primary_query = build_live_query(query, jurisdiction)
        status_query = build_status_query(query, jurisdiction)
        primary = self._tavily_results(primary_query, domains, jurisdiction)
        status = self._tavily_results(status_query, domains, jurisdiction)
        if primary["status"] == "error" and status["status"] == "error":
            return _error_result(
                "error",
                "Live legal research is temporarily unavailable.",
                jurisdiction,
            )
        if primary["status"] == "rate_limited" and status["status"] == "rate_limited":
            return _error_result(
                "rate_limited",
                "Live legal research is rate limited. Please try again later.",
                jurisdiction,
            )
        if primary["status"] == "timeout" and status["status"] == "timeout":
            return _error_result(
                "timeout",
                "Live legal research timed out. Please try again.",
                jurisdiction,
            )

        retrieved_on = date.today().isoformat()
        candidates = primary["results"] + status["results"]
        ranked = []
        seen_urls = set()
        for result in candidates:
            if not isinstance(result, dict):
                continue
            url = result.get("url")
            if not isinstance(url, str) or not url:
                continue
            normalized_url = url.rstrip("/").casefold()
            if normalized_url in seen_urls:
                continue
            seen_urls.add(normalized_url)
            rank_score = _relevance_score(result, query, jurisdiction)
            if rank_score < RANK_THRESHOLD:
                continue
            source_jurisdiction = _source_jurisdiction(url, jurisdiction)
            source = {
                "source_type": "live_web",
                "title": result.get("title") or url,
                "source_url": url,
                "jurisdiction": source_jurisdiction,
                "official_source_name": _source_name(url),
                "retrieval_date": retrieved_on,
                "verification_status": "unverified",
                "amendment_status": "unverified",
                "repeal_status": "unverified",
                "status_note": "Current amendment and repeal status were not independently confirmed.",
                "passage": result.get("content") or "",
                "score": result.get("score"),
                "rank_score": round(rank_score, 4),
                "document_type": _document_type(result),
                "extraction_status": "not_attempted",
                "extraction_limit": None,
                "exact_provision": None,
                "supporting_passage": None,
            }
            extracted = self.document_extractor(url, self.get)
            if extracted["text"]:
                source["passage"] = extracted["text"][:6000]
                source["extraction_status"] = "extracted"
                source["extraction_limit"] = extracted.get("limit")
                verified = _verify_provision(extracted["text"], query)
                source["exact_provision"] = verified["provision"]
                source["supporting_passage"] = verified["passage"]
            else:
                source["extraction_status"] = "unavailable"
                source["extraction_limit"] = extracted.get("limit")
            ranked.append(source)

        sources = sorted(ranked, key=lambda x: x["rank_score"], reverse=True)[:5]
        return {
            "status": "success" if sources else "no_results",
            "message": "Live web sources were retrieved. Their legal status is unverified.",
            "sources": sources,
            "official_portals": official_portals(jurisdiction),
            "search_query": primary_query,
        }

    def _tavily_results(self, query, domains, jurisdiction):
        try:
            response = self.post(
                "https://api.tavily.com/search",
                json={
                    "api_key": self.api_key,
                    "query": query,
                    "search_depth": "advanced",
                    "include_domains": domains,
                    "include_answer": False,
                    "include_raw_content": False,
                    "max_results": 5,
                },
                timeout=15.0,
            )
        except httpx.TimeoutException:
            return {"status": "timeout", "results": []}
        except httpx.HTTPError:
            return {"status": "error", "results": []}
        if response.status_code == 429:
            return {"status": "rate_limited", "results": []}
        if not response.is_success:
            return {"status": "error", "results": []}
        try:
            payload = response.json()
            results = payload.get("results", [])
            if not isinstance(results, list):
                raise ValueError
        except (AttributeError, ValueError, TypeError):
            return {"status": "error", "results": []}
        return {"status": "success", "results": results}


def _error_result(status: str, message: str, jurisdiction: Jurisdiction) -> dict:
    return {
        "status": status,
        "message": message,
        "sources": [],
        "official_portals": official_portals(jurisdiction),
    }


def _search_domains(jurisdiction: Jurisdiction) -> list[str]:
    domains = OFFICIAL_DOMAINS["Federal"] + OFFICIAL_DOMAINS[jurisdiction]
    return list(dict.fromkeys(domains))


def build_live_query(query: str, jurisdiction: Jurisdiction) -> str:
    text = " ".join(query.split())
    lower = text.casefold()
    context = []
    employment_terms = [
        "permanent employee", "permanent workman", "temporary employee",
        "contract worker", "shop employee", "domestic worker", "home-based worker",
        "government employee", "private employee",
    ]
    context.extend(term for term in employment_terms if term in lower)
    duration = re.search(
        r"\b(?:\d+\s*(?:years?|months?|days?)|(?:one|two|three|four|five|six|seven|eight|nine|ten)\s+(?:years?|months?|days?))\b",
        lower,
    )
    if duration:
        context.append(duration.group())
    legal_terms = [
        "termination", "dismissal", "notice", "wages", "wage",
        "standing orders", "industrial and commercial employment",
    ]
    context.extend(term for term in legal_terms if term in lower)
    context_text = " ".join(dict.fromkeys(context))
    if not EMPLOYMENT_TOPIC.search(text):
        return f"{text} {jurisdiction} Pakistan applicable legislation act ordinance current law"
    return (
        f"{text} {jurisdiction} Pakistan applicable legislation act ordinance "
        f"Industrial and Commercial Employment Standing Orders {context_text} "
        "termination notice wages current law"
    ).strip()


def build_status_query(query: str, jurisdiction: Jurisdiction) -> str:
    status_query = f"{jurisdiction} Pakistan official Gazette amendment repeal current status {query}"
    if EMPLOYMENT_TOPIC.search(query):
        status_query += " Industrial and Commercial Employment Standing Orders"
    return status_query


def _relevance_score(result: dict, query: str, jurisdiction: Jurisdiction) -> float:
    title = str(result.get("title") or "").casefold()
    content = str(result.get("content") or "").casefold()
    url = str(result.get("url") or "").casefold()
    text = f"{title} {content} {url}"
    query_lower = query.casefold()
    score = float(result.get("score") or 0.5) * 0.45
    legislation = any(
        term in text
        for term in (" act ", " ordinance ", " standing orders ", " labour code ", " labor code ")
    )
    if legislation:
        score += 0.35
    unrelated = any(
        term in text
        for term in (
            "human resource manual", "hr manual", "education rules",
            "departmental manual", "institutional regulations", "service regulations",
            "service rules", "university", "college",
        )
    )
    if unrelated and not legislation:
        score -= 0.55
    legal_terms = (
        "termination", "dismissal", "notice", "wages", "employment",
        "workman", "employee", "standing orders",
    )
    score += min(0.2, sum(0.04 for term in legal_terms if term in text and term in query_lower))
    if "standing orders" in text and "standing orders" in query_lower:
        score += 0.2
    if jurisdiction.casefold() in text:
        score += 0.12
    if _source_jurisdiction(url, jurisdiction) == "Federal":
        score += 0.08
    if not legislation and not any(term in text for term in legal_terms):
        score -= 0.25
    return max(0.0, min(1.0, score))


def _document_type(result: dict) -> str:
    text = f"{result.get('title') or ''} {result.get('url') or ''}".casefold()
    if any(term in text for term in (" act ", " ordinance ", " standing orders ", " labour code ", " labor code ")):
        return "legislation"
    if any(term in text for term in ("manual", "human resource", "education", "service rules", "service regulations")):
        return "institutional_manual"
    return "unknown"


def _verify_provision(text: str, query: str) -> dict:
    lower = text.casefold()
    explicit_section = re.search(r"\b(?:section|s\.?)\s*(\d+[a-z]?)\b", query.casefold())
    provision = None
    if explicit_section:
        number = explicit_section.group(1)
        pattern = re.compile(
            rf"(?im)(?:section\s*)?{re.escape(number)}\s*[.)-]\s*[^\n]{{0,180}}",
        )
        match = pattern.search(text)
        if match:
            provision = f"Section {number}"
            return {"provision": provision, "passage": _passage(text, match.start(), match.end())}
    if "standing orders" in query.casefold() or "industrial and commercial employment" in query.casefold():
        match = re.search(
            r"(?i)(?:standing\s+order\s*)?12\s*[.)-]\s*termination\s+of\s+employment",
            text,
        )
        if match:
            return {
                "provision": "Standing Order 12",
                "passage": _passage(text, match.start(), match.end()),
            }
    if "standing order 12" in lower:
        match = re.search(r"(?i)standing\s+order\s*12", text)
        if match:
            return {
                "provision": "Standing Order 12",
                "passage": _passage(text, match.start(), match.end()),
            }
    return {"provision": None, "passage": None}


def _passage(text: str, start: int, end: int) -> str:
    before = max(0, start - 180)
    after = min(len(text), end + 900)
    return " ".join(text[before:after].split())


def _extract_document(url: str, get=httpx.get) -> dict:
    if not _is_official_url(url):
        return {"text": "", "limit": "The URL is not an official government source."}
    current = url
    try:
        for _ in range(MAX_DOCUMENT_REDIRECTS + 1):
            response = get(current, timeout=15.0, follow_redirects=False)
            if response.status_code in (301, 302, 303, 307, 308):
                location = response.headers.get("location")
                if not location:
                    return {"text": "", "limit": "The document redirect did not include a destination."}
                current = urljoin(current, location)
                if not _is_official_url(current):
                    return {"text": "", "limit": "The document redirected outside an official government domain."}
                continue
            if not response.is_success:
                return {"text": "", "limit": f"The document returned HTTP {response.status_code}."}
            data = response.content
            if len(data) > MAX_LIVE_DOCUMENT_BYTES:
                return {"text": "", "limit": "The document exceeds the 25 MB extraction limit."}
            kind = detect_kind(data)
            if kind not in ("pdf", "docx"):
                return {"text": "", "limit": "The document is not a PDF or DOCX file."}
            extracted = extract(data, kind)
            text = extracted.text.strip()
            if not text:
                return {"text": "", "limit": "No readable text was found in the document."}
            return {"text": text, "limit": "; ".join(extracted.warnings) or None}
        return {"text": "", "limit": "The document redirected too many times."}
    except (ExtractionError, httpx.HTTPError, OSError, ValueError):
        return {"text": "", "limit": "The document could not be opened or extracted."}


def _is_official_url(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.username or parsed.password:
        return False
    host = (parsed.hostname or "").lower()
    domains = [domain for values in OFFICIAL_DOMAINS.values() for domain in values]
    return _host_matches(host, domains)


def _source_jurisdiction(url: str, selected: Jurisdiction) -> str:
    host = (urlparse(url).hostname or "").lower()
    if _host_matches(host, OFFICIAL_DOMAINS["Federal"]):
        return "Federal"
    if _host_matches(host, OFFICIAL_DOMAINS[selected]):
        return selected
    return "Other"


def _source_name(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    for jurisdiction, domains in OFFICIAL_DOMAINS.items():
        if _host_matches(host, domains):
            return OFFICIAL_PORTALS[jurisdiction]["name"]
    return "Official government source"


def _host_matches(host: str, domains: list[str]) -> bool:
    return any(host == domain or host.endswith("." + domain) for domain in domains)


def official_portals(jurisdiction: Jurisdiction) -> list[dict]:
    names = ["Federal", jurisdiction] if jurisdiction != "ICT" else ["Federal", "ICT"]
    return [
        {
            "jurisdiction": name,
            "name": OFFICIAL_PORTALS[name]["name"],
            "url": OFFICIAL_PORTALS[name]["url"],
            "capability": OFFICIAL_PORTALS[name]["capability"],
        }
        for name in names
    ]


def get_live_legal_search_provider() -> LegalSearchProvider:
    api_key = get_settings().tavily_api_key
    if not api_key or not api_key.strip():
        return UnavailableLegalSearchProvider()
    return TavilyLegalSearchProvider(api_key)
