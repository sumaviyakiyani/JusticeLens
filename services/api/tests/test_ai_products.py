import zipfile, io
import pytest
from app.routers.contracts import Clause, ContractAnalysis
from app.routers.fraud import Entity, FraudAnalysis, Indicator
from app.routers.rights import Draft, RightItem, RightsReply
from app.routers.cases import Why, WhyAll
from . import samples

CONTRACT = "1. Rent is Rs 50,000 monthly.\n2. The Landlord may terminate this agreement at any time without notice and keep the full deposit.\n3. Tenant pays a penalty of Rs 500,000 for late payment."


def upload(client, h, data, name="c.docx"):
    r = client.post("/api/documents/upload", files={"file": (name, data)}, headers=h); assert r.status_code == 201, r.text
    return r.json()["id"]


def contract_script(llm):
    llm.script[ContractAnalysis] = ContractAnalysis(
        contract_type="Tenancy", summary="A rental agreement.", overall_risk="high", overall_rationale="One-sided termination.", missing_or_unclear=["No repair duties"],
        clauses=[Clause(title="Termination without notice", category="termination", finding_type="commercial_risk", affected_party="Tenant", severity="high", explanation="Landlord can end it instantly.",
                        suggested_wording="Either party may terminate with 30 days written notice.",
                        evidence_quote="The Landlord may terminate this agreement at any time without notice and keep the full deposit."),
                 Clause(title="Made-up clause", category="x", finding_type="ambiguous_drafting", affected_party="Unclear from the agreement", severity="low", explanation="n/a", suggested_wording="n/a", evidence_quote="This sentence does not exist anywhere in the contract.")])


def test_contract_analysis_end_to_end(client, consenting, fakes, corpus):
    contract_script(fakes)
    doc = upload(client, consenting, samples.docx_text(CONTRACT))
    r = client.post("/api/contracts/analyze", json={"document_id": doc}, headers=consenting); assert r.status_code == 200, r.text
    res = r.json()["result"]
    assert "jurisdiction" not in res
    assert "legal_coverage" not in res
    assert "<document>" in fakes.calls[0]["messages"][0]["content"] and "keep the full deposit" in fakes.calls[0]["messages"][0]["content"]
    from app.routers.contracts import CONTRACT_ANALYSIS_MAX_TOKENS
    assert fakes.calls[0]["max_tokens"] == CONTRACT_ANALYSIS_MAX_TOKENS
    assert len(res["clauses"]) == 1
    real = res["clauses"][0]
    assert real["evidence_verified"] is True and real["page"] == 1
    assert real["affected_party"] == "Unclear from the agreement"
    assert real["affected_party_reason"] and real["severity_rationale"]
    assert real["draft_context"] == "Optional negotiation wording"
    assert real["related_source_ids"] == []
    assert "related_sources" not in res
    assert real["verified_legal_concern"].startswith("This is a contract-wording")
    assert not any("omitted because" in x or "pipeline" in x for x in res["limitations"])
    assert res["overall_risk"] == "high"
    assert "Termination without notice" in res["overall_rationale"]
    rep = client.get(f"/api/reports/{r.json()['id']}", headers=consenting)
    assert rep.status_code == 200 and "wordprocessingml" in rep.headers["content-type"]
    assert "Termination without notice" in zipfile.ZipFile(io.BytesIO(rep.content)).read("word/document.xml").decode()
    report_text = zipfile.ZipFile(io.BytesIO(rep.content)).read("word/document.xml").decode()
    assert "What should I clarify or change?" in report_text
    assert "omitted because" not in report_text
    report_json = client.get(f"/api/reports/{r.json()['id']}?format=json", headers=consenting).json()["result"]
    assert report_json["overall_risk"] == res["overall_risk"]
    assert [c["title"] for c in report_json["clauses"]] == [c["title"] for c in res["clauses"]]
    with zipfile.ZipFile(io.BytesIO(rep.content)) as archive:
        footer_text = " ".join(
            archive.read(name).decode()
            for name in archive.namelist()
            if name.startswith("word/footer")
        )
    assert "JusticeLens explains contract wording" in footer_text


def test_contract_without_legal_corpus_says_so(client, consenting, fakes, empty_corpus):
    contract_script(fakes)
    res = client.post("/api/contracts/analyze", json={"document_id": upload(client, consenting, samples.docx_text(CONTRACT))}, headers=consenting).json()["result"]
    assert all(c["related_source_ids"] == [] for c in res["clauses"])
    assert "related_sources" not in res


def test_analysis_requires_consent_and_ownership(client, alice, bob, fakes):
    contract_script(fakes)
    doc = upload(client, alice, samples.docx_text(CONTRACT))
    assert client.post("/api/contracts/analyze", json={"document_id": doc}, headers=alice).json()["detail"] == "consent_required"
    client.put("/api/auth/consent", json={"ai_consent": True}, headers=bob)
    assert client.post("/api/contracts/analyze", json={"document_id": doc}, headers=bob).status_code == 404
    assert fakes.calls == []
    client.put("/api/auth/consent", json={"ai_consent": True}, headers=alice)
    aid = client.post("/api/contracts/analyze", json={"document_id": doc}, headers=alice).json()["id"]
    assert client.get(f"/api/reports/{aid}", headers=bob).status_code == 404


def test_unreadable_document_not_sent_to_ai(client, consenting, fakes):
    doc = upload(client, consenting, samples.blank_png(), "b.png")
    assert client.post("/api/contracts/analyze", json={"document_id": doc}, headers=consenting).status_code == 422 and fakes.calls == []


def test_local_embedder_is_selected_by_default(monkeypatch, tmp_path):
    from app.ai import _local_embedder_future, get_embedder
    from app.config import get_settings

    class Marker:
        def embed(self, texts, task="RETRIEVAL_DOCUMENT"):
            return [[1.0] * 768 for _ in texts]

    marker = Marker()
    created = []
    monkeypatch.setenv("EMBEDDING_PROVIDER", "local")
    monkeypatch.setenv("LOCAL_EMBEDDING_MODEL", "test-local-model")
    monkeypatch.setenv("HUGGINGFACE_CACHE_DIR", str(tmp_path))
    get_settings.cache_clear()
    monkeypatch.setattr("app.ai.LocalEmbedder", lambda *args: created.append(args) or marker)
    try:
        embedder = get_embedder()
        assert created == []
        embedder.preload()
        future = _local_embedder_future("test-local-model", 768, str(tmp_path))
        assert future.result(timeout=2) is marker
        assert embedder.embed(["a query"]) == [[1.0] * 768]
        assert get_embedder().embed(["another query"]) == [[1.0] * 768]
        assert len(created) == 1
    finally:
        get_settings.cache_clear()


def test_local_embedder_failure_is_cached(monkeypatch, tmp_path):
    import pytest
    from app.ai import AIError, LazyLocalEmbedder, _local_embedder_future

    attempts = []

    def fail_to_load(*args):
        attempts.append(args)
        raise AIError("Could not load local embedding model 'test-failed-model': OSError.")

    monkeypatch.setattr("app.ai._create_local_embedder", fail_to_load)
    embedder = LazyLocalEmbedder("test-failed-model", 768, str(tmp_path))
    embedder.preload()
    future = _local_embedder_future(embedder.model_name, embedder.dim, embedder.cache_dir)
    with pytest.raises(AIError, match="OSError"):
        future.result(timeout=2)
    with pytest.raises(AIError, match="OSError"):
        embedder.embed(["question"])
    assert len(attempts) == 1


def test_local_embedder_loading_does_not_block_requests(monkeypatch, tmp_path):
    import time
    from threading import Event
    import pytest
    from app.ai import AIError, LazyLocalEmbedder, _local_embedder_future

    started = Event()
    release = Event()

    class Marker:
        def embed(self, texts, task="RETRIEVAL_DOCUMENT"):
            return [[1.0] * 768 for _ in texts]

    def slow_load(*args):
        started.set()
        release.wait(timeout=2)
        return Marker()

    monkeypatch.setattr("app.ai._create_local_embedder", slow_load)
    embedder = LazyLocalEmbedder("test-slow-model", 768, str(tmp_path))
    start = time.monotonic()
    try:
        with pytest.raises(AIError, match="still loading"):
            embedder.embed(["question"])
        assert time.monotonic() - start < 1
        assert started.wait(timeout=1)
    finally:
        release.set()
    future = _local_embedder_future(embedder.model_name, embedder.dim, embedder.cache_dir)
    future.result(timeout=2)
    assert embedder.embed(["question"]) == [[1.0] * 768]


def test_local_embedder_never_downloads_during_loading(monkeypatch, tmp_path):
    import sys
    from types import SimpleNamespace
    from app.ai import LocalEmbedder

    arguments = []

    class SentenceTransformer:
        def __init__(self, model_name, **kwargs):
            arguments.append((model_name, kwargs))

        def get_embedding_dimension(self):
            return 768

    monkeypatch.setitem(sys.modules, "sentence_transformers", SimpleNamespace(SentenceTransformer=SentenceTransformer))
    LocalEmbedder("cached-model", 768, str(tmp_path))
    assert arguments == [("cached-model", {"cache_folder": str(tmp_path), "local_files_only": True})]


def test_groq_bad_request_logs_detail_without_leaking_it_to_user(monkeypatch):
    import httpx
    import pytest
    from app.ai import AIError, GroqLLM

    def bad_request(*args, **kwargs):
        return httpx.Response(
            400,
            json={"error": {"message": "response_format json_schema is invalid", "organization": "org-secret"}},
            request=httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions"),
        )

    monkeypatch.setattr("app.ai.httpx.post", bad_request)
    llm = object.__new__(GroqLLM)
    llm.key, llm.model = "not-a-real-key", "test-model"

    with pytest.raises(AIError, match="structured-response request") as error:
        llm.structured("system", [{"role": "user", "content": "test"}], ContractAnalysis)

    assert "org-secret" not in str(error.value)
    assert "response_format" not in str(error.value)


def test_groq_request_timeout_is_clear(monkeypatch):
    import httpx
    import pytest
    from app.ai import AIError, GROQ_REQUEST_TIMEOUT_SECONDS, GroqLLM

    def timeout(*args, **kwargs):
        assert kwargs["timeout"].read == GROQ_REQUEST_TIMEOUT_SECONDS
        raise httpx.ReadTimeout("read timed out")

    monkeypatch.setattr("app.ai.httpx.post", timeout)
    llm = object.__new__(GroqLLM)
    llm.key, llm.model = "test-key", "test-model"
    with pytest.raises(AIError, match="timed out after 60 seconds"):
        llm.structured("system", [{"role": "user", "content": "test"}], ContractAnalysis)


def test_groq_timeout_returns_clear_api_error(client, consenting, monkeypatch):
    import httpx
    from app.ai import get_llm
    from app.config import get_settings
    from app.main import app

    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setenv("GROQ_MODEL", "test-model")
    get_settings.cache_clear()

    def timeout(*args, **kwargs):
        raise httpx.ReadTimeout("read timed out")

    monkeypatch.setattr("app.ai.httpx.post", timeout)
    app.dependency_overrides.pop(get_llm, None)
    try:
        doc = upload(client, consenting, samples.docx_text(CONTRACT))
        response = client.post("/api/contracts/analyze", json={"document_id": doc}, headers=consenting)
        assert response.status_code == 503
        assert "timed out after 60 seconds" in response.json()["detail"]
    finally:
        app.dependency_overrides.pop(get_llm, None)
        get_settings.cache_clear()


def test_contract_analysis_preserves_ocr_uncertainty(client, consenting, fakes):
    contract_script(fakes)
    doc = upload(client, consenting, samples.scanned_pdf(), "synthetic-scan.pdf")
    details = client.get(f"/api/documents/{doc}", headers=consenting).json()
    assert details["ocr_used"] is True
    assert any("OCR can contain mistakes" in warning for warning in details["warnings"])

    response = client.post("/api/contracts/analyze", json={"document_id": doc}, headers=consenting)
    assert response.status_code == 200, response.text
    assert any("OCR can contain mistakes" in note for note in response.json()["result"]["limitations"])


def test_nonrefundable_recommendation_cannot_repeat_failure_outcome():
    from app.routers.contracts import NON_REFUNDABLE, _review_refund_wording

    clause = Clause(
        title="Non-refundable payments",
        category="Payment Terms",
        finding_type="missing_protection",
        affected_party="Client",
        severity="high",
        evidence_quote="All payments are described as non-refundable, including where the project is not completed, except where the Developer chooses otherwise in writing.",
        explanation="The Client may lose payments even if the Developer fails to deliver.",
        suggested_wording="Payments are non-refundable only if the Developer fails to deliver the agreed deliverables within the agreed schedule; otherwise, payments are non-refundable.",
    )
    bad_suggestions = [
        clause.suggested_wording,
        "All payments are non\u2011refundable only if the Developer fails to deliver the website in accordance with the agreed scope and schedule. In such event, the Client shall be entitled to a refund of the portion of the fee corresponding to the undelivered work, subject to a written agreement between the Parties.",
    ]
    for affected_party in ("Client", "Unclear from the agreement"):
        for bad_suggestion in bad_suggestions:
            wording, note = _review_refund_wording(
                clause.model_copy(update={"affected_party": affected_party, "suggested_wording": bad_suggestion})
            )
            assert "proportionate refund" in wording
            assert "undelivered work" in wording
            assert not NON_REFUNDABLE.search(wording)
            assert note and "contradicting the finding" in note


def test_refund_wording_not_rewritten_when_affected_party_is_unclear():
    from app.routers.contracts import _review_refund_wording

    clause = Clause(
        title="Refunds",
        category="Payment Terms",
        finding_type="missing_protection",
        affected_party="Unclear from the agreement",
        severity="medium",
        evidence_quote="All payments are non-refundable if the Developer fails to deliver the project.",
        explanation="The agreement does not identify which party bears the loss.",
        suggested_wording="The parties should agree a refund process for undelivered work.",
    )
    assert _review_refund_wording(clause) == (clause.suggested_wording, None)


def test_optional_adr_omission_is_not_a_legal_finding():
    from app.routers.contracts import _is_optional_dispute_method_only

    clause = Clause(
        title="Dispute Resolution",
        category="Dispute Resolution",
        finding_type="enforceability_concern",
        affected_party="Client",
        severity="high",
        evidence_quote="The Agreement does not identify a mediation or arbitration procedure.",
        explanation="No mediation or arbitration is offered, forcing the client to go straight to litigation.",
        suggested_wording="The parties may consider mediation.",
    )
    assert _is_optional_dispute_method_only(clause)
    venue = clause.model_copy(update={"explanation": "The exclusive jurisdiction in Lahore may impose a travel burden on the out-of-city party."})
    assert not _is_optional_dispute_method_only(venue)


def test_broad_preexisting_ip_license_is_not_flagged_only_for_retained_ownership():
    from app.routers.contracts import _is_preexisting_ip_ownership_only

    clause = Clause(
        title="Intellectual Property License",
        category="Intellectual Property",
        finding_type="commercial_risk",
        affected_party="Client",
        severity="medium",
        evidence_quote="Developer retains ownership of pre-existing tools and grants Client a perpetual, worldwide, non-exclusive licence to use those items as incorporated in the website.",
        explanation="The client receives only a licence to use pre-existing components, not ownership.",
        suggested_wording="Transfer ownership of everything.",
    )
    assert _is_preexisting_ip_ownership_only(clause)


def test_agreed_additional_fee_is_not_described_as_unlimited_unilateral_charging():
    from app.routers.contracts import _normalize_additional_work_finding, _review_clause_wording

    clause = Clause(
        title="Additional Work Fees",
        category="Additional Work/Fees",
        finding_type="commercial_risk",
        affected_party="Client",
        severity="high",
        evidence_quote="Any additional work will be charged at a rate agreed by email; no maximum additional fee is specified.",
        explanation="The client could be charged unlimited fees.",
        suggested_wording="Total additional fees will not exceed 20% of the original project fee.",
    )
    wording, note = _review_clause_wording(clause, clause.evidence_quote)
    assert "agreed by email" not in wording
    assert "written change order" in wording
    assert "20%" not in wording
    finding = clause.model_dump()
    _normalize_additional_work_finding(finding, clause)
    assert finding["title"] == "Uncapped Additional Work Costs"
    assert finding["finding_type"] == "commercial_risk"
    assert "neither party has a unilateral right" in finding["explanation"]
    assert "could be charged unlimited fees" not in finding["explanation"]
    assert "mutually approve" in finding["explanation"]
    assert "no maximum additional fee is specified" in finding["not_specified"]


def test_additional_work_finding_is_restored_from_exact_contract_text(client, consenting, fakes):
    quote = "Any additional work will be charged at a rate agreed by email; no maximum additional fee is specified."
    fakes.script[ContractAnalysis] = ContractAnalysis(
        contract_type="Website development agreement",
        summary="Additional work terms.",
        overall_risk="low",
        overall_rationale="No major findings.",
        clauses=[],
        missing_or_unclear=[],
    )
    doc_id = upload(client, consenting, samples.docx_text(quote), "additional-work.docx")
    response = client.post("/api/contracts/analyze", json={"document_id": doc_id}, headers=consenting)
    assert response.status_code == 200, response.text
    result = response.json()["result"]
    assert len(result["clauses"]) == 1
    finding = result["clauses"][0]
    assert finding["title"] == "Uncapped Additional Work Costs"
    assert finding["evidence_quote"] == quote and finding["evidence_verified"] is True
    assert finding["severity"] == result["overall_risk"] == "medium"
    assert "mutually approve additional work" in finding["explanation"]
    assert "unilateral" in finding["explanation"]


def test_asset_licensing_and_as_is_risks_are_bounded(client, consenting, fakes):
    asset = (
        "Third-party fonts, images, plugins and software remain subject to their own licence terms. "
        "The Agreement does not include a detailed list of third-party assets or their licence conditions."
    )
    warranty = (
        "Developer will perform the services with reasonable professional care. Except for this express commitment, "
        "the services and deliverables are provided \u201cas is\u201d to the maximum extent permitted by applicable law."
    )
    fakes.script[ContractAnalysis] = ContractAnalysis(
        contract_type="Website development agreement",
        summary="Asset licensing and warranty terms.",
        overall_risk="high",
        overall_rationale="Potential infringement and defects.",
        missing_or_unclear=[],
        clauses=[
            Clause(title="Missing Third-Party Asset Licensing Details", category="Intellectual property", finding_type="missing_protection", affected_party="Client", severity="high", severity_rationale="Potential infringement liability.", evidence_quote=asset, explanation="The missing asset list exposes Client to potential infringement liability.", suggested_wording="The Developer shall provide a comprehensive list and obtain all permissions."),
            Clause(title="Limited Warranty and 'As Is' Disclaimer", category="Warranties", finding_type="commercial_risk", affected_party="Client", severity="high", severity_rationale="Defects may be unaddressed.", evidence_quote=warranty, explanation="The lack of warranties may result in unaddressed defects.", suggested_wording="The Developer warrants defect-free work for 12 months and shall correct defects for free."),
        ],
    )
    doc_id = upload(client, consenting, samples.docx_text(asset + "\n" + warranty), "asset-warranty.docx")
    response = client.post("/api/contracts/analyze", json={"document_id": doc_id}, headers=consenting)
    assert response.status_code == 200, response.text
    result = response.json()["result"]
    assert result["overall_risk"] == "medium"
    findings = {finding["title"]: finding for finding in result["clauses"]}
    asset_finding = findings["Third-Party Asset Licence Terms"]
    warranty_finding = findings["Limited Warranty and 'As Is' Disclaimer"]
    assert asset_finding["evidence_quote"] == asset and asset_finding["page"] == 1
    assert asset_finding["affected_party"] == "Unclear from the agreement"
    assert "does not establish that an asset was used without permission" in asset_finding["explanation"]
    assert "If third-party assets are used" in asset_finding["suggested_wording"]
    assert "shall" not in asset_finding["suggested_wording"]
    assert warranty_finding["evidence_quote"] == warranty and warranty_finding["page"] == 1
    assert warranty_finding["severity"] == "medium"
    assert "expressly requires reasonable professional care" in warranty_finding["explanation"]
    assert "[to be agreed]" not in warranty_finding["suggested_wording"]
    assert "12 months" not in warranty_finding["suggested_wording"]


def test_consultancy_affected_party_attribution_uses_contract_consequences(client, consenting, fakes, empty_corpus):
    expense = "Approved travel and accommodation expenses will be reimbursed at actual cost against receipts, but no overall expense cap is stated."
    revision = "Consultant will make one reasonable revision round without additional charge."
    data_notice = "No specific encryption standard or fixed notification period is stated."
    indemnity = (
        "no separate indemnity provision for third-party claims, including claims arising from infringement of "
        "third-party intellectual-property rights."
    )
    fakes.script[ContractAnalysis] = ContractAnalysis(
        contract_type="Independent consultancy agreement",
        summary="Four consultancy terms.",
        overall_risk="high",
        overall_rationale="Four terms.",
        clauses=[
            Clause(title="Fees and Invoicing - Expense Cap", category="Expenses", finding_type="missing_protection", affected_party="Consultant", severity="medium", evidence_quote=expense, explanation="The Consultant may incur high costs.", suggested_wording="Add an expense cap."),
            Clause(title="Acceptance and Revisions - Revision Limitation", category="Revisions", finding_type="commercial_risk", affected_party="Consultant", severity="medium", evidence_quote=revision, explanation="The Consultant may need to do more work.", suggested_wording="Agree more revisions."),
            Clause(title="Personal Data and Security - Notification Period", category="Data", finding_type="missing_protection", affected_party="Consultant", severity="medium", evidence_quote=data_notice, explanation="The Consultant may be blamed for delays.", suggested_wording="Agree a notification period."),
            Clause(title="Liability and Indemnity - Third-Party Claims", category="Indemnity", finding_type="missing_protection", affected_party="Both Parties", severity="high", evidence_quote=indemnity, explanation="Both parties face identical third-party risk.", suggested_wording="Both parties indemnify each other."),
        ],
        missing_or_unclear=[],
    )
    document = "\n".join([
        "This Independent Consultancy Agreement is between Meridian Learning Solutions (Pvt.) Ltd. (Company) and Horizon Advisory Services (Consultant).",
        "Additional workshops, travel, accommodation, software and third-party services are excluded from the fixed fee unless approved in writing by both Parties.",
        "Company has seven business days to review each deliverable and provide one consolidated list of material corrections.",
        revision,
        "Further revisions require written agreement on scope and fees.",
        "If Consultant receives personal data, Consultant will use reasonable administrative and technical safeguards and notify Company without undue delay after becoming aware of unauthorised access.",
        "The Parties will cooperate in investigating and responding.",
        data_notice,
        expense,
        indemnity,
    ])
    doc_id = upload(client, consenting, samples.docx_text(document), "consultancy.docx")
    response = client.post("/api/contracts/analyze", json={"document_id": doc_id}, headers=consenting)
    assert response.status_code == 200, response.text
    result = response.json()["result"]
    by_title = {clause["title"]: clause for clause in result["clauses"]}
    expense_finding = by_title["Fees and Invoicing - Expense Cap"]
    assert expense in expense_finding["evidence_quote"]
    assert expense_finding["affected_party"] == "Company"
    assert expense_finding["affected_party_reason"]
    assert "unexpected financial exposure" in expense_finding["explanation"]
    revision_finding = by_title["Revision and correction process"]
    assert revision in revision_finding["evidence_quote"]
    assert revision_finding["affected_party"] == "Company"
    assert revision_finding["affected_party_reason"]
    assert "deliverable defects" in revision_finding["explanation"]
    data_finding = by_title["Personal Data and Security - Notification Period"]
    assert data_notice in data_finding["evidence_quote"]
    assert data_finding["affected_party"] == "Company"
    assert "data controller" in data_finding["affected_party_reason"]
    assert "responsible for responding to the incident" in data_finding["explanation"]
    indemnity_finding = by_title["Liability and Indemnity - Third-Party Claims"]
    assert indemnity in indemnity_finding["evidence_quote"]
    assert indemnity_finding["affected_party"] == "Unclear from the agreement"
    assert indemnity_finding["severity"] == "medium"
    assert "mutual liability cap" in indemnity_finding["severity_rationale"]
    assert indemnity_finding["indemnity_roles"] == {
        "potential_claimant": "A third party asserting a claim; no particular claimant is identified.",
        "indemnifying_party": "Not specified in the agreement.",
        "protected_party": "Not specified in the agreement.",
    }
    assert "does not establish that both parties have identical or uncapped liability" in indemnity_finding["explanation"]
    assert all(
        clause["affected_party"] in {"Company", "Consultant", "Both Parties", "Unclear from the agreement"}
        and clause["severity"] in {"low", "medium", "high"}
        and clause["severity_rationale"]
        and clause["affected_party_reason"]
        for clause in result["clauses"]
    )


def test_reasonable_schedule_extension_is_uncertainty_not_unilateral_authority():
    from app.routers.contracts import _normalize_schedule_extension_finding

    clause = Clause(
        title="Unilateral Schedule Extension",
        category="Schedule",
        finding_type="commercial_risk",
        affected_party="Client",
        severity="high",
        evidence_quote="Delays caused by Client or third-party providers extend the schedule by a reasonable period. The phrase \"reasonable period\" is not further defined.",
        explanation="Either party can extend the schedule without limit.",
        suggested_wording="The Developer may extend the schedule by 30 days.",
    )
    finding = clause.model_dump()
    _normalize_schedule_extension_finding(finding, clause)
    assert finding["title"] == "Undefined Schedule Extension Period"
    assert finding["finding_type"] == "ambiguous_drafting"
    assert finding["affected_party"] == "Both Parties"
    assert finding["severity"] == "medium"
    assert "does not grant either party unilateral authority" in finding["explanation"]
    assert "not further defined" in finding["not_specified"]
    assert "[to be agreed]" not in finding["suggested_wording"]


def test_quoted_explanation_term_must_be_in_its_evidence_quote():
    from app.routers.contracts import _quoted_explanation_terms_supported

    clause = Clause(
        title="Review and Acceptance",
        category="Acceptance",
        finding_type="ambiguous_drafting",
        affected_party="Client",
        severity="low",
        evidence_quote="Requests for new features or changes in scope may incur additional fees.",
        explanation="The term \u201cmaterial defects\u201d is not defined.",
        suggested_wording="Clarify the term.",
    )
    assert not _quoted_explanation_terms_supported(clause)
    supported = clause.model_copy(update={"explanation": "The term \u201cnew features\u201d may incur additional fees."})
    assert _quoted_explanation_terms_supported(supported)


def test_explicit_omission_is_extracted_verbatim_from_verified_quote():
    from app.routers.contracts import _explicit_omission_from_quote

    quote = "Delays caused by Client extend the schedule by a reasonable period. The phrase \u201creasonable period\u201d is not further defined."
    assert _explicit_omission_from_quote(quote) == "The phrase \u201creasonable period\u201d is not further defined."


def test_uncontextualized_standard_missing_clauses_are_omitted():
    from app.routers.contracts import _filter_missing_items

    items = [
        "force majeure clause",
        "indemnification provision",
        "late payment interest clause",
        "reasonable period definition",
    ]
    clauses = [{
        "evidence_quote": "Delays caused by Client extend the schedule by a reasonable period. The phrase \"reasonable period\" is not further defined."
    }]
    filtered, removed = _filter_missing_items(items, clauses)
    assert filtered == ["reasonable period definition"]
    assert removed is True


def test_liability_cap_finding_requires_exact_extracted_wording(client, consenting, fakes):
    from app.routers.contracts import ContractAnalysis

    quote = (
        "To the maximum extent permitted by applicable law, Developer's total aggregate liability arising out of or related "
        "to this Agreement will not exceed the amount actually paid by Client under this Agreement. "
        "Neither Party will be liable for indirect, incidental, special or consequential loss, including loss of profits or data. "
        "This limitation does not expressly address fraud, wilful misconduct, confidentiality breaches, data-protection violations "
        "or third-party intellectual-property claims."
    )
    fakes.script[ContractAnalysis] = ContractAnalysis(
        contract_type="Service agreement",
        summary="Liability terms.",
        overall_risk="medium",
        overall_rationale="Liability limit.",
        clauses=[Clause(
            title="Liability Limitation",
            category="Liability",
            finding_type="commercial_risk",
            affected_party="Client",
            severity="medium",
            evidence_quote="The Developer's liability is capped at one million rupees.",
            explanation="The cap may limit recovery.",
            suggested_wording="Set a higher cap.",
        )],
        missing_or_unclear=[],
    )
    doc = upload(client, consenting, samples.docx_text(quote))
    response = client.post("/api/contracts/analyze", json={"document_id": doc}, headers=consenting)
    assert response.status_code == 200, response.text
    result = response.json()["result"]
    liability = [c for c in result["clauses"] if "liability" in c["title"].casefold()]
    assert len(liability) == 1
    assert liability[0]["evidence_quote"] == quote
    assert liability[0]["evidence_verified"] is True and liability[0]["page"] == 1
    assert liability[0]["not_specified"] == "This limitation does not expressly address fraud, wilful misconduct, confidentiality breaches, data-protection violations or third-party intellectual-property claims."
    assert liability[0]["finding_type"] == "commercial_risk"
    assert liability[0]["verified_legal_concern"].startswith("This is a contract-wording")
    assert not any("omitted because" in item or "pipeline" in item for item in result["limitations"])


def test_unstated_fixed_durations_and_amounts_become_negotiation_placeholders():
    from app.routers.contracts import _review_clause_wording

    clause = Clause(
        title="Acceptance period",
        category="Acceptance",
        finding_type="commercial_risk",
        affected_party="Client",
        severity="medium",
        evidence_quote="Client has five business days to report defects.",
        explanation="The review period may be short.",
        suggested_wording="Client has ten business days to report defects and a fee cap of 20%.",
    )
    wording, note = _review_clause_wording(clause, clause.evidence_quote)
    assert "[duration to be agreed]" in wording
    assert "[amount to be agreed]" in wording
    assert note


def test_contract_retrieval_requires_specific_provision_and_deduplicates_chunks(empty_corpus):
    from app.db import _session_factory
    from app.models import LegalChunk, LegalSource
    from app.services.retrieval import search_contract_legal_candidates
    from tests.doubles import FakeEmbedder

    query = "compensation for breach of contract"
    passage = "Section 73. Compensation for loss or damage caused by breach of contract. The party who suffers is entitled to compensation."
    embedder = FakeEmbedder()
    vector = embedder.embed([query])[0]
    with _session_factory()() as db:
        precise = LegalSource(
            title="Specific Act",
            jurisdiction="PK",
            doc_type="statute",
            provision="Section 73",
            source_url="https://pakistancode.gov.pk/section-73",
            verification_status="official_host",
            status_note="Currency not checked.",
        )
        mismatch = LegalSource(
            title="Mismatched provision",
            jurisdiction="PK",
            doc_type="statute",
            provision="Section 74",
            source_url="https://pakistancode.gov.pk/section-74",
            verification_status="official_host",
            status_note="Currency not checked.",
        )
        generic = LegalSource(
            title="Whole Act without a provision mapping",
            jurisdiction="PK",
            doc_type="statute",
            source_url="https://pakistancode.gov.pk/whole-act",
            verification_status="official_host",
            status_note="Currency not checked.",
        )
        unverified = LegalSource(
            title="Unverified source",
            jurisdiction="PK",
            doc_type="statute",
            provision="Section 73",
            source_url="https://example.net/unverified",
            verification_status="unverified",
            status_note="Source host not checked.",
        )
        db.add_all([precise, mismatch, generic, unverified])
        db.flush()
        db.add_all([
            LegalChunk(source_id=precise.id, jurisdiction="PK", text=passage, embedding=vector),
            LegalChunk(source_id=precise.id, jurisdiction="PK", text=passage, embedding=vector),
            LegalChunk(source_id=mismatch.id, jurisdiction="PK", text=passage, embedding=vector),
            LegalChunk(source_id=generic.id, jurisdiction="PK", text=passage, embedding=vector),
            LegalChunk(source_id=unverified.id, jurisdiction="PK", text=passage, embedding=vector),
        ])
        db.commit()
        result = search_contract_legal_candidates(db, embedder, query)

    assert len(result) == 1
    assert result[0]["provision"] == "Section 73"
    assert result[0]["score"] >= 0.72


def test_contract_findings_do_not_add_law_source_references(client, consenting, fakes, monkeypatch):
    from app.routers.contracts import Clause, ContractAnalysis

    quotes = [
        "All payments are non-refundable if the Developer fails to deliver the agreed work.",
        "The Developer's total liability shall not exceed the amount paid under this Agreement.",
    ]
    fakes.script[ContractAnalysis] = ContractAnalysis(
        contract_type="Service agreement",
        summary="Two breach-related terms.",
        overall_risk="medium",
        overall_rationale="Several terms.",
        clauses=[
            Clause(title="Non-delivery refund", category="Payment", finding_type="enforceability_concern", affected_party="Client", severity="high", evidence_quote=quotes[0], explanation="The Client may lose payment on non-delivery.", suggested_wording="Agree a proportional refund for undelivered work."),
            Clause(title="Liability cap", category="Liability", finding_type="enforceability_concern", affected_party="Client", severity="high", evidence_quote=quotes[1], explanation="The cap may limit recovery.", suggested_wording="Agree a cap matching the project risks."),
        ],
        missing_or_unclear=[],
    )
    doc = upload(client, consenting, samples.docx_text("\n".join(quotes)))
    response = client.post("/api/contracts/analyze", json={"document_id": doc}, headers=consenting)
    assert response.status_code == 200, response.text
    result = response.json()["result"]
    assert "related_sources" not in result
    assert all(clause["related_source_ids"] == [] for clause in result["clauses"])
    assert result["overall_risk"] == "high"
    assert "Overall risk is high" in result["overall_rationale"]
    assert "Overall risk is high" in result["overall_rationale"]
    assert "Non-delivery refund" in result["summary"]
    assert "Non-delivery refund" in result["summary"]
    assert "Liability cap" in result["summary"]


def test_duplicate_findings_with_same_verified_quote_are_omitted(client, consenting, fakes):
    quote = "The Developer may terminate the project at any time without notice."
    fakes.script[ContractAnalysis] = ContractAnalysis(
        contract_type="Service agreement",
        summary="Termination terms.",
        overall_risk="high",
        overall_rationale="Unilateral termination.",
        missing_or_unclear=[],
        clauses=[
            Clause(title="Termination without notice", category="Termination", finding_type="commercial_risk", affected_party="Client", severity="high", evidence_quote=quote, explanation="The developer may stop work without notice.", suggested_wording="Require notice."),
            Clause(title="Unilateral project cancellation", category="Project cancellation", finding_type="ambiguous_drafting", affected_party="Client", severity="medium", evidence_quote=quote, explanation="The same cancellation term appears.", suggested_wording="Require notice."),
        ],
    )
    doc = upload(client, consenting, samples.docx_text(quote))
    response = client.post("/api/contracts/analyze", json={"document_id": doc}, headers=consenting)
    assert response.status_code == 200
    result = response.json()["result"]
    assert len(result["clauses"]) == 1
    assert not any("Duplicate findings" in limitation for limitation in result["limitations"])


def test_data_protection_omission_is_not_reported_as_a_legal_violation(client, consenting, fakes):
    quote = "The Agreement does not set a retention period, security standard, breach-notification deadline or process for deleting personal data."
    fakes.script[ContractAnalysis] = ContractAnalysis(
        contract_type="Website development agreement",
        summary="Website data handling.",
        overall_risk="high",
        overall_rationale="Data protection laws.",
        missing_or_unclear=[],
        clauses=[
            Clause(
                title="No data retention, security, breach notification or deletion process",
                category="Data security",
                finding_type="missing_protection",
                affected_party="Both Parties",
                severity="high",
                severity_rationale="The absence increases the risk of non-compliance with data protection laws.",
                evidence_quote=quote,
                explanation="The absence increases the risk of non-compliance with data protection laws and potential liability.",
                suggested_wording="Each Party shall use industry-standard safeguards and notify within 24 hours.",
            ),
        ],
    )
    text = (
        "Confidentiality and Data. Developer may access information submitted through the website for testing and troubleshooting. "
        + quote
    )
    doc_id = upload(client, consenting, samples.docx_text(text), "website-data.docx")
    response = client.post("/api/contracts/analyze", json={"document_id": doc_id}, headers=consenting)
    assert response.status_code == 200, response.text
    result = response.json()["result"]
    finding = result["clauses"][0]
    assert finding["evidence_quote"] == quote and finding["evidence_verified"] is True
    assert finding["severity"] == "medium" and result["overall_risk"] == "medium"
    assert finding["finding_type"] == "missing_protection"
    assert finding["affected_party"] == "Unclear from the agreement"
    assert "operational drafting concern" in finding["severity_rationale"]
    assert "does not establish a breach of law" in finding["explanation"]
    assert "industry-standard" not in finding["suggested_wording"]
    assert "24 hours" not in finding["suggested_wording"]
    assert "related_sources" not in result


def test_distinct_change_process_findings_use_focused_verified_quotes(client, consenting, fakes):
    quote = (
        "However, this Agreement does not specify which Client representative is authorised to approve changes, and it does not "
        "state what happens if the Parties disagree about whether a request is a defect or a new feature."
    )
    fakes.script[ContractAnalysis] = ContractAnalysis(
        contract_type="Website development agreement",
        summary="Change process terms.",
        overall_risk="medium",
        overall_rationale="Change ambiguity.",
        missing_or_unclear=[],
        clauses=[
            Clause(title="Unspecified authorized client representative for change approvals", category="Changes", finding_type="ambiguous_drafting", affected_party="Both Parties", severity="medium", evidence_quote=quote, explanation="Approval authority is uncertain.", suggested_wording="The Client shall name one authorized approver."),
            Clause(title="No definition of defect vs new feature", category="Changes", finding_type="ambiguous_drafting", affected_party="Both Parties", severity="medium", evidence_quote=quote, explanation="The classification process is unclear.", suggested_wording="A defect is a deviation from specifications."),
        ],
    )
    doc_id = upload(client, consenting, samples.docx_text(quote), "change-process.docx")
    response = client.post("/api/contracts/analyze", json={"document_id": doc_id}, headers=consenting)
    assert response.status_code == 200, response.text
    clauses = response.json()["result"]["clauses"]
    assert len(clauses) == 2
    by_title = {clause["title"]: clause for clause in clauses}
    approval_quote = by_title["Unspecified authorized client representative for change approvals"]["evidence_quote"]
    defect_quote = by_title["No definition of defect vs new feature"]["evidence_quote"]
    assert approval_quote == "However, this Agreement does not specify which Client representative is authorised to approve changes,"
    assert defect_quote == "it does not state what happens if the Parties disagree about whether a request is a defect or a new feature."
    assert approval_quote != defect_quote
    assert all(clause["evidence_verified"] and clause["page"] == 1 for clause in clauses)
    assert "The parties may identify" in by_title["Unspecified authorized client representative for change approvals"]["suggested_wording"]
    assert "The parties may agree" in by_title["No definition of defect vs new feature"]["suggested_wording"]
    assert "shall name" not in by_title["Unspecified authorized client representative for change approvals"]["suggested_wording"]
    assert "deviation from specifications" not in by_title["No definition of defect vs new feature"]["suggested_wording"]


def test_partial_work_wording_does_not_assume_hourly_pricing(client, consenting, fakes):
    quote = (
        "The Agreement does not explain how the value of partially completed work will be calculated or when project files must "
        "be handed over after termination."
    )
    fakes.script[ContractAnalysis] = ContractAnalysis(
        contract_type="Website development agreement",
        summary="Termination terms.",
        overall_risk="medium",
        overall_rationale="Partial work is unclear.",
        missing_or_unclear=[],
        clauses=[
            Clause(title="Partial work valuation", category="Termination", finding_type="missing_protection", affected_party="Client", severity="medium", evidence_quote=quote, explanation="Partial work and file handover have no stated method.", suggested_wording="Pay at the original hourly rate and deliver all project files."),
        ],
    )
    text = "Client may terminate for convenience. All fees paid remain non-refundable. " + quote
    doc_id = upload(client, consenting, samples.docx_text(text), "partial-work.docx")
    response = client.post("/api/contracts/analyze", json={"document_id": doc_id}, headers=consenting)
    assert response.status_code == 200, response.text
    finding = response.json()["result"]["clauses"][0]
    assert finding["evidence_quote"] == quote and finding["evidence_verified"] is True
    assert finding["severity"] == "medium"
    assert finding["affected_party"] == "Unclear from the agreement"
    assert "may agree" in finding["suggested_wording"]
    assert "hourly" not in finding["suggested_wording"]
    assert "all project files" not in finding["suggested_wording"]


def test_unconfigured_model_gives_clear_503(client, consenting, monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("GROQ_API_KEY", "")
    monkeypatch.setenv("GROQ_MODEL", "")
    get_settings.cache_clear()
    try:
        doc = upload(client, consenting, samples.docx_text(CONTRACT))
        r = client.post("/api/contracts/analyze", json={"document_id": doc}, headers=consenting)
        assert r.status_code == 503 and "GROQ_API_KEY" in r.json()["detail"]
    finally:
        get_settings.cache_clear()


def test_fraud_separates_indicators_from_verified(client, consenting, fakes):
    notice = "NOTICE\nCase No. 123/2024 before the District Court.\nYou must pay Rs 25,000 within 24 hours via EasyPaisa to avoid arrest.\nContact: officer.khan@gmail.com\nDated 31/02/2024"
    fakes.script[FraudAnalysis] = FraudAnalysis(document_type="Legal notice", summary="A payment demand.", missing_information=["Court seal"],
        entities=[Entity(type="authority", value="District Court")],
        inconsistencies=[Indicator(title="Impossible date", severity="medium", explanation="31 Feb does not exist.", evidence_quote="Dated 31/02/2024")],
        suspicious_indicators=[])
    doc = upload(client, consenting, samples.docx_text(notice))
    res = client.post("/api/fraud/analyze", json={"document_id": doc}, headers=consenting).json()["result"]
    titles = [i["title"] for i in res["suspicious_indicators"]]
    assert "Asks for payment by wallet, crypto or gift card" in titles and "Impossible date" in titles
    assert any(i["source"] == "rule" for i in res["suspicious_indicators"]) and any(i["source"] == "ai" for i in res["suspicious_indicators"])
    assert res["verified_information"] == [] and "cannot tell you whether" in res["statement"]
    vals = {e["value"] for e in res["unverified_information"]}
    assert "District Court" in vals and any("123/2024" in v for v in vals)
    assert "You CANNOT verify anything" in fakes.calls[0]["system"] and "<document>" in fakes.calls[0]["messages"][0]["content"]


def test_rights_no_corpus_does_not_call_ai(client, consenting, fakes, empty_corpus):
    r = client.post("/api/rights/chat", json={"jurisdiction": "Punjab", "messages": [{"role": "user", "content": "My landlord locked me out"}]}, headers=consenting).json()
    assert r["mode"] == "no_corpus" and fakes.calls == []
    assert r["selected_jurisdiction"] == "Punjab"
    assert r["live_research"]["status"] == "unavailable"


class _LiveProvider:
    def __init__(self, sources):
        self.sources = sources

    def search(self, query, jurisdiction):
        return {
            "status": "success" if self.sources else "no_results",
            "message": "Live web sources were retrieved.",
            "sources": self.sources,
            "official_portals": [],
        }


def _live_source():
    return {
        "source_type": "live_web",
        "title": "Punjab Industrial and Commercial Employment Standing Orders",
        "source_url": "https://punjablaws.punjab.gov.pk/uploads/standing-orders.pdf",
        "jurisdiction": "Punjab",
        "official_source_name": "Punjab Laws Portal",
        "retrieval_date": "2026-12-25",
        "verification_status": "unverified",
        "amendment_status": "unverified",
        "repeal_status": "unverified",
        "extraction_status": "extracted",
        "exact_provision": "Standing Order 12",
        "supporting_passage": "12. Termination of employment. A permanent workman shall receive notice.",
    }


def test_live_evidence_reaches_answer_generation_and_remains_separate(
    client, consenting, fakes, empty_corpus
):
    from app.main import app
    from app.services.legal_search import get_live_legal_search_provider

    provider = _LiveProvider([_live_source()])
    app.dependency_overrides[get_live_legal_search_provider] = lambda: provider

    def answer(system, messages):
        assert "LIVE WEB EVIDENCE" in system
        assert "L1" in system
        assert _live_source()["source_url"] in system
        assert _live_source()["supporting_passage"] in system
        return RightsReply(
            jurisdiction="pakistan",
            mode="answer",
            message="The extracted passage discusses termination.",
            follow_up_questions=[],
            next_steps=[],
            rights=[RightItem(
                statement="The extracted passage discusses notice for a permanent workman.",
                source_labels=["L1"],
                citation_url=_live_source()["source_url"],
                citation_title=_live_source()["title"],
                citation_provision="Standing Order 12",
                citation_passage=_live_source()["supporting_passage"],
            )],
        )

    fakes.script[RightsReply] = answer
    response = client.post(
        "/api/rights/chat",
        json={
            "jurisdiction": "Punjab",
            "messages": [{"role": "user", "content": "Permanent workman termination notice"}],
        },
        headers=consenting,
    )
    body = response.json()
    assert response.status_code == 200, response.text
    assert body["sources"] == {}
    assert body["live_sources"]["L1"]["verification_status"] == "unverified"
    assert body["live_sources"]["L1"]["amendment_status"] == "unverified"
    assert body["live_sources"]["L1"]["source_url"] == _live_source()["source_url"]
    assert "not a definitive legal conclusion" in body["message"]


def test_unsupported_live_claim_is_rejected(
    client, consenting, fakes, empty_corpus
):
    from app.main import app
    from app.services.legal_search import get_live_legal_search_provider

    app.dependency_overrides[get_live_legal_search_provider] = lambda: _LiveProvider([_live_source()])
    fakes.script[RightsReply] = RightsReply(
        jurisdiction="pakistan",
        mode="answer",
        message="A definitive rule applies.",
        follow_up_questions=[],
        next_steps=[],
        rights=[RightItem(
            statement="An unsupported legal rule applies.",
            source_labels=["L1"],
            citation_url="https://example.com/wrong",
            citation_title=_live_source()["title"],
            citation_provision="Standing Order 12",
            citation_passage=_live_source()["supporting_passage"],
        )],
    )
    response = client.post(
        "/api/rights/chat",
        json={"jurisdiction": "Punjab", "messages": [{"role": "user", "content": "termination"}]},
        headers=consenting,
    )
    body = response.json()
    assert body["rights"] == []
    assert body["live_sources"] == {}
    assert "No verified source was found" in body["message"]


def test_missing_live_evidence_produces_honest_limitation(
    client, consenting, fakes, empty_corpus
):
    from app.main import app
    from app.services.legal_search import get_live_legal_search_provider

    source = _live_source()
    source["extraction_status"] = "unavailable"
    source["exact_provision"] = None
    source["supporting_passage"] = None
    app.dependency_overrides[get_live_legal_search_provider] = lambda: _LiveProvider([source])
    response = client.post(
        "/api/rights/chat",
        json={"jurisdiction": "Punjab", "messages": [{"role": "user", "content": "termination"}]},
        headers=consenting,
    )
    body = response.json()
    assert body["mode"] == "no_corpus"
    assert body["rights"] == []
    assert fakes.calls == []
    assert "No verified source was found" in body["message"]


def test_rights_requires_jurisdiction(client, consenting, fakes, empty_corpus):
    response = client.post(
        "/api/rights/chat",
        json={"messages": [{"role": "user", "content": "My landlord locked me out"}]},
        headers=consenting,
    )
    assert response.status_code == 422, response.text


@pytest.mark.parametrize(
    ("selected", "include_punjab"),
    [
        ("Punjab", True),
        ("Sindh", False),
        ("KP", False),
        ("Balochistan", False),
        ("ICT", False),
    ],
)
def test_rights_filters_selected_province_and_federal_sources(
    employment_law_corpus, selected, include_punjab
):
    from app.db import _session_factory
    from app.services.retrieval import search_rights_legal
    from tests.doubles import FakeEmbedder

    with _session_factory()() as db:
        sources = search_rights_legal(
            db,
            FakeEmbedder(),
            "contract termination notice",
            selected,
            k=24,
        )

    provinces = {source["province"] for source in sources}
    assert None in provinces
    assert ("Punjab" in provinces) is include_punjab
    assert all(province in (None, selected) for province in provinces)
    assert any("Contract Act" in source["title"] for source in sources)


@pytest.mark.parametrize("selected", ["Punjab", "Sindh", "KP", "Balochistan", "ICT"])
def test_rights_chat_passes_selected_jurisdiction_to_application(
    client, consenting, fakes, corpus, selected
):
    fakes.script[RightsReply] = RightsReply(
        jurisdiction="pakistan",
        mode="follow_up",
        message="Which employee category applies?",
        follow_up_questions=["Are you a government employee?"],
        next_steps=[],
        rights=[],
    )
    response = client.post(
        "/api/rights/chat",
        json={
            "jurisdiction": selected,
            "messages": [{"role": "user", "content": "What notice applies?"}],
        },
        headers=consenting,
    )
    assert response.status_code == 200, response.text
    assert response.json()["selected_jurisdiction"] == selected
    assert f"SELECTED JURISDICTION: {selected}" in fakes.calls[-1]["system"]


@pytest.fixture
def employment_law_corpus(empty_corpus):
    from pathlib import Path
    from app.db import _session_factory
    from app.ingest import ingest
    from tests.doubles import FakeEmbedder

    manifest = Path(__file__).resolve().parents[1] / "data" / "statutes.json"
    with _session_factory()() as db:
        result = ingest("statutes", manifest, db, FakeEmbedder())
    assert result["ingested"] == 9


def test_punjab_employment_questions_retrieve_and_cite_official_laws(
    client, consenting, fakes, employment_law_corpus
):
    import re

    questions = [
        (
            "I am a permanent workman at a commercial establishment in Punjab. My employer terminated me without notice. Is one month's notice or wages in lieu required?",
            "Standing Orders",
            "Standing Order 12",
            r"one month.?s wages calculated on\s+the basis of average wages earned by the workman",
        ),
        (
            "I am a permanent employee of a shop in Punjab. My employer dismissed me without written notice. Does section 19 require one month's notice in writing?",
            "Shops and Establishments Ordinance",
            "Section 19",
            r"one month.?s notice in writing",
        ),
        (
            "I work as a domestic worker in Punjab and was terminated without notice. Does section 13 require one month's prior notice in writing?",
            "Domestic Workers Act",
            "Section 13",
            r"one month.?s prior notice in writing",
        ),
    ]

    def answer(system, messages):
        source_text = system.split("\n\nSOURCES:\n", 1)[1]
        blocks = []
        for block in re.split(r"\n\n(?=\[S\d+\])", source_text):
            header, _, passage = block.partition("\n")
            match = re.match(r"\[(S\d+)\]\s+(.*)", header)
            if match:
                blocks.append((match.group(1), match.group(2), header, passage))

        question = messages[-1]["content"].lower()
        if "domestic" in question:
            title_fragment, provision, passage_pattern = questions[2][1:]
        elif "shop" in question:
            title_fragment, provision, passage_pattern = questions[1][1:]
        else:
            title_fragment, provision, passage_pattern = questions[0][1:]

        matching = [
            (label, title, passage)
            for label, title, header, passage in blocks
            if title_fragment.lower() in title.lower()
            and provision.lower() in title.lower() + " " + header.lower()
            and re.search(passage_pattern, passage, re.I)
        ]
        assert matching, f"Relevant official employment source was not retrieved: {title_fragment}"
        label, _, _ = matching[0]
        return RightsReply(
            jurisdiction="pakistan",
            mode="answer",
            message="The retrieved law addresses this category; confirm its current applicability.",
            follow_up_questions=[],
            next_steps=[],
            rights=[RightItem(statement="A source-backed termination rule applies to this category.", source_labels=[label])],
        )

    fakes.script[RightsReply] = answer
    for question, title_fragment, provision, passage_pattern in questions:
        response = client.post(
            "/api/rights/chat",
            json={"jurisdiction": "Punjab", "messages": [{"role": "user", "content": question}]},
            headers=consenting,
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert len(body["rights"]) == 1
        citation = next(iter(body["sources"].values()))
        assert title_fragment.lower() in citation["title"].lower()
        assert citation["provision"] == provision
        assert citation["source_url"].startswith("https://punjablaws.punjab.gov.pk/uploads/")
        assert re.search(passage_pattern, citation["passage"], re.I)


def test_rights_drops_unsupported_claims_and_resolves_citations(client, consenting, fakes, corpus):
    fakes.script[RightsReply] = RightsReply(jurisdiction="pakistan", mode="answer", message="Here is what applies.", follow_up_questions=[], next_steps=["Gather the contract"],
        rights=[RightItem(statement="A contract needs free consent.", source_labels=["S1"]), RightItem(statement="Invented right.", source_labels=["S9"])])
    msgs = [{"role": "user", "content": "Is a contract valid if made with free consent of competent parties?"}]
    r = client.post("/api/rights/chat", json={"jurisdiction": "Punjab", "messages": msgs}, headers=consenting).json()
    assert [x["statement"] for x in r["rights"]] == ["A contract needs free consent."]
    assert r["sources"]["S1"]["source_url"] == "https://pakistancode.gov.pk/test" and "S9" not in r["sources"]
    assert r["sources"]["S1"]["source_type"] == "indexed_corpus"
    assert r["sources"]["S1"]["verification_status"] == "official_text_found"
    assert "[S1]" in fakes.calls[0]["system"]
    assert "STATUS NOTE: Currency not checked." in fakes.calls[0]["system"]


def test_rights_answer_with_no_valid_source_becomes_follow_up(client, consenting, fakes, corpus):
    fakes.script[RightsReply] = RightsReply(jurisdiction="pakistan", mode="answer", message="You surely have this right.", follow_up_questions=["Which city?"], next_steps=["Sue"],
        rights=[RightItem(statement="Unsourced.", source_labels=[])])
    r = client.post("/api/rights/chat", json={"jurisdiction": "Punjab", "messages": [{"role": "user", "content": "help"}]}, headers=consenting).json()
    assert r["mode"] == "follow_up" and r["rights"] == [] and r["next_steps"] == [] and "No verified source was found" in r["message"]
    assert "You surely have this right" not in r["message"]


def test_rights_other_country_gives_no_rights(client, consenting, fakes, corpus):
    fakes.script[RightsReply] = RightsReply(jurisdiction="other_country", mode="answer", message="Only Pakistan is supported.", follow_up_questions=[], next_steps=[],
        rights=[RightItem(statement="UK right", source_labels=["S1"])])
    r = client.post("/api/rights/chat", json={"jurisdiction": "Punjab", "messages": [{"role": "user", "content": "I live in London"}]}, headers=consenting).json()
    assert r["rights"] == [] and r["jurisdiction"] == "other_country"


def test_draft_references_only_retrieved_sources(client, consenting, fakes, corpus):
    fakes.script[Draft] = Draft(title="Complaint", body="To [AUTHORITY], I [NAME] complain...", notes=["Attach receipts"], source_labels=["S1", "S8"])
    r = client.post("/api/rights/draft", json={"jurisdiction": "Punjab", "messages": [{"role": "user", "content": "contract penalty breach compensation"}], "draft_type": "complaint"}, headers=consenting).json()
    assert "[NAME]" in r["body"] and len(r["references"]) == 1


def test_case_search_empty_corpus_is_explicit(client, consenting, fakes, empty_corpus):
    r = client.post("/api/cases/search", json={"query": "eviction without notice"}, headers=consenting).json()
    assert r["corpus_empty"] is True and r["results"] == []


def test_case_search_ranks_and_returns_metadata(client, consenting, fakes, corpus):
    fakes.script[WhyAll] = lambda s, m: WhyAll(items=[Why(judgment_id=x, why_relevant="Matches.") for x in __import__("re").findall(r"JUDGMENT (\S+)", m[0]["content"])])
    r = client.post("/api/cases/search", json={"query": "evict tenant without written notice"}, headers=consenting).json()
    top = r["results"][0]
    assert top["title"] == "Tenant v Landlord" and top["court"] == "Test High Court" and top["citation"] == "TEST 1" and top["decided_on"] == "2020-05-01"
    assert top["source_url"] == "https://scp.gov.pk/j1" and top["passages"] and top["why_relevant"] == "Matches."
    assert client.get(f"/api/cases/{top['judgment_id']}", headers=consenting).json()["passages_indexed"] >= 1


def test_case_search_without_llm_still_returns_results(client, consenting, corpus):
    from app.main import app
    from app.ai import get_embedder
    from app.routers.cases import optional_llm
    from tests.doubles import FakeEmbedder
    app.dependency_overrides.update({get_embedder: lambda: FakeEmbedder(), optional_llm: lambda: None})
    try:
        r = client.post("/api/cases/search", json={"query": "evict tenant notice"}, headers=consenting).json()
    finally:
        app.dependency_overrides.clear()
    assert r["results"] and "not configured" in r["note"]


def test_legal_status_and_ingest_rules(client, alice, corpus, tmp_path):
    s = client.get("/api/legal/status", headers=alice).json()
    assert s["legal_sources"] == 1 and s["judgments"] == 2
    assert s["official_host_sources"] == 1 and s["available_jurisdictions"] == ["PK"]
    src = client.get("/api/legal/sources", headers=alice).json()[0]
    assert src["verification_status"] == "official_host"
    assert src["status_note"] == "Currency not checked."
    assert src["amendment_status"] == "unverified"
    assert src["publication_date"] is None
    from app.db import _session_factory
    from app.ingest import chunk_text, ingest
    from tests.doubles import FakeEmbedder
    with _session_factory()() as db:
        assert ingest("statutes", tmp_path / "s.json", db, FakeEmbedder()) == {"ingested": 0, "skipped_already_present": 1}
    assert all(len(c) <= 1600 for c in chunk_text("word " * 2000))


def test_contract_api_has_no_jurisdiction_override(client, consenting, fakes):
    contract_script(fakes)
    doc = upload(client, consenting, samples.docx_text(CONTRACT))
    response = client.post(
        "/api/contracts/analyze",
        json={"document_id": doc, "jurisdiction_override": "US-CA"},
        headers=consenting,
    )
    assert response.status_code == 200
    result = response.json()["result"]
    assert "jurisdiction" not in result
    assert "legal_coverage" not in result
    assert "related_sources" not in result


def test_consultancy_access_scopes_are_separate_and_partial_work_is_bounded(client, consenting, fakes, empty_corpus):
    from app.routers.contracts import Clause, ContractAnalysis

    reasonable = "Company will provide reasonable access to relevant staff and records."
    delayed = "The Agreement does not define what happens if access is delayed or unavailable."
    acceptance = "If Company does not respond within seven business days, the deliverable will be treated as accepted."
    late_interest = "Late payments may result in suspension after written notice. No late-payment interest rate is specified."
    review = "Company has seven business days to review each deliverable and provide one consolidated list of material corrections."
    revision = "Consultant will make one reasonable revision round without additional charge."
    further_revisions = "Further revisions require written agreement on scope and fees."
    partial = (
        "Company must pay for services performed and approved expenses incurred up to termination. "
        "Consultant must provide completed deliverables for which payment has been made. "
        "The Agreement does not state how partially completed work will be valued or whether advance payment for "
        "unperformed services must be refunded."
    )
    fakes.script[ContractAnalysis] = ContractAnalysis(
        contract_type="Independent consultancy agreement",
        summary="Access and termination terms.",
        overall_risk="high",
        overall_rationale="Unclear terms.",
        clauses=[
            Clause(title="Access Delays", category="Access", finding_type="commercial_risk", affected_party="Consultant", severity="medium", evidence_quote=delayed, explanation="Access delay handling is undefined.", suggested_wording="Agree a process."),
            Clause(title="Reasonable Access Ambiguity", category="Access", finding_type="ambiguous_drafting", affected_party="Company", severity="low", evidence_quote=reasonable, explanation="The scope of reasonable access is unclear.", suggested_wording="Clarify the scope."),
            Clause(title="Acceptance by Silence", category="Acceptance", finding_type="commercial_risk", affected_party="Company", severity="high", evidence_quote=acceptance, explanation="Silence may cause acceptance.", suggested_wording="A deliverable is accepted only if no material corrections are identified when the Company has not responded."),
            Clause(title="Late Payment Interest", category="Payment", finding_type="missing_protection", affected_party="Consultant", severity="medium", evidence_quote=late_interest, explanation="No interest calculation is stated.", suggested_wording="The Company shall pay 1.5% interest compounded monthly from 30 days after the invoice date."),
            Clause(title="Partial Work Valuation", category="Termination", finding_type="commercial_risk", affected_party="Company", severity="high", evidence_quote=partial, explanation="Partial work has no valuation method.", suggested_wording="Set a valuation method."),
        ],
        missing_or_unclear=[
            "Advance payment refund for unperformed services",
            "How partially completed work is valued",
            "Late-payment interest calculation",
            "Force majeure clause",
        ],
    )
    text = "\n".join([
        "This Independent Consultancy Agreement is between Example Company (Company) and Example Advisory (Consultant).",
        reasonable,
        delayed,
        review,
        revision,
        further_revisions,
        acceptance,
        late_interest,
        partial,
    ])
    doc_id = upload(client, consenting, samples.docx_text(text), "access-termination.docx")
    response = client.post("/api/contracts/analyze", json={"document_id": doc_id}, headers=consenting)
    assert response.status_code == 200, response.text
    result = response.json()["result"]
    access = [clause for clause in result["clauses"] if "Access" in clause["title"]]
    assert {clause["title"] for clause in access} == {"Reasonable Access Scope", "Consequences of Access Delays"}
    assert len(access) == 2
    assert all(clause["evidence_verified"] and clause["page"] == 1 for clause in access)
    assert "separate from the consequences" in next(c["explanation"] for c in access if c["title"] == "Reasonable Access Scope")
    access_scope = next(c for c in access if c["title"] == "Reasonable Access Scope")
    access_delay = next(c for c in access if c["title"] == "Consequences of Access Delays")
    assert access_scope["affected_party"] == access_delay["affected_party"] == "Company"
    assert "Company" in access_scope["affected_party_reason"]
    assert "Company" in access_delay["affected_party_reason"]
    assert reasonable in access_scope["evidence_quote"]
    assert reasonable in access_delay["evidence_quote"] and delayed in access_delay["evidence_quote"]
    acceptance_finding = next(c for c in result["clauses"] if c["title"] == "Acceptance by Silence")
    assert acceptance in acceptance_finding["evidence_quote"]
    assert "written notice identifying any material defects or corrections" in acceptance_finding["suggested_wording"]
    acceptance_wording = acceptance_finding["suggested_wording"].casefold()
    assert "silence alone does not establish that no material defects exist" in acceptance_wording
    assert "only if no material corrections are identified" not in acceptance_wording
    assert "further response period [to be agreed]" in acceptance_finding["suggested_wording"]
    interest_finding = next(c for c in result["clauses"] if c["title"] == "Late Payment Interest")
    assert late_interest in interest_finding["evidence_quote"]
    assert interest_finding["severity"] == "medium"
    assert interest_finding["severity_rationale"].startswith("Medium:")
    assert "[rate to be agreed]" in interest_finding["suggested_wording"]
    assert "[calculation method to be agreed]" in interest_finding["suggested_wording"]
    assert "[start date to be agreed]" in interest_finding["suggested_wording"]
    assert "[grace period to be agreed]" in interest_finding["suggested_wording"]
    assert "compounded monthly from 30 days" not in interest_finding["suggested_wording"]
    partial_finding = next(c for c in result["clauses"] if c["title"] == "Payment for unfinished work")
    assert partial_finding["severity"] == "medium"
    assert "payment is limited to services performed" in partial_finding["severity_rationale"]
    assert result["missing_or_unclear"] == []
    assert result["overall_risk"] == "medium"
    assert all(c["severity"] in {"low", "medium", "high"} and c["severity_rationale"] for c in result["clauses"])
    report_response = client.get(f"/api/reports/{response.json()['id']}", headers=consenting)
    assert report_response.status_code == 200
    report_xml = zipfile.ZipFile(io.BytesIO(report_response.content)).read("word/document.xml").decode()
    assert acceptance in report_xml and late_interest in report_xml
    assert "What should I clarify or change?" in report_xml
    assert "[rate to be agreed]" in report_xml and "[calculation method to be agreed]" in report_xml
    assert "Advance payment refund for unperformed services" not in report_xml
    assert "Force majeure clause" not in report_xml


def test_conflicting_contract_obligations_are_retained_with_verified_quotes(client, consenting, fakes):
    quote_a = "The Consultant must not use subcontractors without the Company's written consent."
    quote_b = "The Consultant may use subcontractors without obtaining the Company's consent."
    fakes.script[ContractAnalysis] = ContractAnalysis(
        contract_type="Consulting agreement",
        summary="Conflicting subcontracting terms.",
        overall_risk="high",
        overall_rationale="Inconsistent terms.",
        clauses=[
            Clause(title="Consent requirement", category="Subcontracting", finding_type="ambiguous_drafting", affected_party="Company", severity="high", evidence_quote=quote_a, explanation="One clause requires written consent.", suggested_wording="Align the provisions."),
            Clause(title="Consent exception", category="Subcontracting", finding_type="ambiguous_drafting", affected_party="Company", severity="high", evidence_quote=quote_b, explanation="Another clause permits subcontracting without consent.", suggested_wording="Align the provisions."),
        ],
        missing_or_unclear=[],
    )
    doc_id = upload(client, consenting, samples.docx_text(f"{quote_a}\n{quote_b}"))
    response = client.post("/api/contracts/analyze", json={"document_id": doc_id}, headers=consenting)
    assert response.status_code == 200, response.text
    clauses = response.json()["result"]["clauses"]
    assert {clause["evidence_quote"] for clause in clauses} == {quote_a, quote_b}
    assert all(clause["evidence_verified"] and clause["page"] == 1 for clause in clauses)
    assert response.json()["result"]["overall_risk"] == "high"
    assert all("High" in clause["severity_rationale"] for clause in clauses)


def test_shared_termination_valuation_and_advance_refund_are_consolidated(client, consenting, fakes):
    import re

    refund = "All payments are non-refundable, including where the Developer fails to deliver the agreed work."
    termination = "Client may terminate for convenience on seven days' written notice, but all fees paid remain non-refundable."
    advance_refund = "At termination, advance payments for unperformed services will be refunded."
    partial = "The Agreement does not explain how the value of partially completed work will be calculated or whether advance payment will be refunded."
    fakes.script[ContractAnalysis] = ContractAnalysis(
        contract_type="Website development agreement",
        summary="Termination and payment provisions.",
        overall_risk="high",
        overall_rationale="Refund and termination terms.",
        clauses=[
            Clause(title="Non-delivery refund", category="Payments", finding_type="missing_protection", affected_party="Client", severity="high", evidence_quote=refund, explanation="The Client may lose payments even if the Developer fails to deliver.", suggested_wording="Payments remain non-refundable if delivery fails."),
            Clause(title="Convenience termination", category="Termination", finding_type="commercial_risk", affected_party="Client", severity="high", evidence_quote=termination, explanation="The Client may lose fees already paid when ending for convenience.", suggested_wording="Provide a refund."),
            Clause(title="Termination - Refund of Advance Payment", category="Termination", finding_type="missing_protection", affected_party="Client", severity="high", evidence_quote=advance_refund, explanation="The advance payment refund mechanism at termination is unclear.", suggested_wording="Agree on a refund."),
            Clause(title="Partial work valuation", category="Termination", finding_type="ambiguous_drafting", affected_party="Client", severity="medium", evidence_quote=partial, explanation="The contract gives no valuation method for partial work.", suggested_wording="Agree a calculation method."),
        ],
        missing_or_unclear=[],
    )
    text = "\n".join([refund, termination, advance_refund, partial])
    doc_id = upload(client, consenting, samples.docx_text(text), "termination-payment.docx")
    response = client.post("/api/contracts/analyze", json={"document_id": doc_id}, headers=consenting)
    assert response.status_code == 200, response.text
    result = response.json()["result"]
    clauses = result["clauses"]
    assert {clause["title"] for clause in clauses} == {
        "Non-delivery refund",
        "Convenience termination",
        "Payment for unfinished work",
    }
    assert len(clauses) == 3
    assert len([clause for clause in clauses if clause["severity"] == "high"]) == 2
    assert result["overall_risk"] == "high"
    assert "Non-delivery refund" in result["summary"]
    assert "Convenience termination" in result["summary"]
    refund_finding = next(clause for clause in clauses if clause["title"] == "Non-delivery refund")
    assert "proportionate refund" in refund_finding["suggested_wording"]
    assert not re.search(r"non[\s\-\u2010-\u2015\u2212]?refundable", refund_finding["suggested_wording"], re.I)
    consolidated = next(clause for clause in clauses if clause["title"] == "Payment for unfinished work")
    assert consolidated["severity"] == "medium"
    assert consolidated["severity_rationale"].startswith("Medium:")
    assert consolidated["evidence_quote"] == partial
    assert consolidated["related_evidence"] == [
        {"evidence_quote": partial, "page": 1},
        {"evidence_quote": advance_refund, "page": 1},
    ]
    report = client.get(f"/api/reports/{response.json()['id']}", headers=consenting).content
    report_text = zipfile.ZipFile(io.BytesIO(report)).read("word/document.xml").decode()
    assert partial in report_text
    assert "page 1" in report_text
    assert all(
        re.match(rf"{clause['severity'].capitalize()}:", clause["severity_rationale"])
        for clause in clauses
    )


def test_subcontracting_approval_and_confidentiality_are_separate(client, consenting, fakes):
    permission = "The Consultant may use subcontractors without obtaining the Company's prior written approval."
    fakes.script[ContractAnalysis] = ContractAnalysis(
        contract_type="Consulting agreement",
        summary="Subcontracting terms.",
        overall_risk="high",
        overall_rationale="Subcontracting is unregulated.",
        missing_or_unclear=[],
        clauses=[
            Clause(
                title="No prior approval for subcontractors",
                category="Subcontracting",
                finding_type="missing_protection",
                affected_party="Company",
                severity="high",
                severity_rationale="High: this creates risk.",
                evidence_quote=permission,
                explanation="The Company has no prior approval right.",
                suggested_wording="Require approval.",
            ),
            Clause(
                title="No confidentiality duty for subcontractors",
                category="Subcontracting",
                finding_type="missing_protection",
                affected_party="Company",
                severity="high",
                severity_rationale="High: confidential information may be exposed.",
                evidence_quote=permission,
                explanation="No confidentiality obligation is stated for subcontractors.",
                suggested_wording="Subcontractors must sign an NDA within 24 hours.",
            ),
        ],
    )
    doc_id = upload(client, consenting, samples.docx_text(permission), "subcontracting.docx")
    response = client.post("/api/contracts/analyze", json={"document_id": doc_id}, headers=consenting)
    assert response.status_code == 200, response.text
    result = response.json()["result"]
    clauses = {clause["title"]: clause for clause in result["clauses"]}
    assert set(clauses) == {
        "Subcontracting Without Prior Approval",
        "Subcontractor Confidentiality Obligations",
    }
    approval = clauses["Subcontracting Without Prior Approval"]
    confidentiality = clauses["Subcontractor Confidentiality Obligations"]
    assert approval["finding_type"] == "commercial_risk"
    assert "express contractual permission" in approval["explanation"]
    assert confidentiality["finding_type"] == "missing_protection"
    assert "does not state" in confidentiality["explanation"]
    assert "24 hours" not in confidentiality["suggested_wording"]
    assert confidentiality["affected_party"] == "Unclear from the agreement"
    assert all(clause["evidence_verified"] and clause["page"] == 1 for clause in clauses.values())
    assert result["verified_subcontracting_terms"] == [{
        "kind": "permitted_without_prior_approval",
        "quote": permission,
        "page": 1,
    }]
    assert result["overall_risk"] == "medium"
    assert all(
        clause["severity_rationale"].startswith(clause["severity"].capitalize() + ":")
        for clause in clauses.values()
    )


def test_existing_subcontractor_confidentiality_obligation_is_not_reported_missing(client, consenting, fakes):
    permission = "The Consultant may use subcontractors to perform the services."
    confidentiality_term = (
        "The Consultant shall ensure that each subcontractor is bound by confidentiality obligations "
        "covering information disclosed under this Agreement."
    )
    fakes.script[ContractAnalysis] = ContractAnalysis(
        contract_type="Consulting agreement",
        summary="Subcontractor confidentiality.",
        overall_risk="high",
        overall_rationale="Confidentiality is missing.",
        missing_or_unclear=[],
        clauses=[
            Clause(
                title="Missing subcontractor confidentiality obligations",
                category="Subcontracting",
                finding_type="missing_protection",
                affected_party="Company",
                severity="high",
                evidence_quote=permission,
                explanation="The agreement does not require subcontractors to keep information confidential.",
                suggested_wording="Require confidentiality.",
            ),
        ],
    )
    doc_id = upload(
        client,
        consenting,
        samples.docx_text(f"{permission}\n{confidentiality_term}"),
        "subcontractor-confidentiality.docx",
    )
    response = client.post("/api/contracts/analyze", json={"document_id": doc_id}, headers=consenting)
    assert response.status_code == 200, response.text
    result = response.json()["result"]
    assert result["clauses"] == []
    assert result["overall_risk"] == "low"
    assert result["verified_subcontracting_terms"] == [{
        "kind": "confidentiality_obligation",
        "quote": confidentiality_term,
        "page": 1,
    }]
    report = client.get(f"/api/reports/{response.json()['id']}", headers=consenting).content
    report_text = zipfile.ZipFile(io.BytesIO(report)).read("word/document.xml").decode()
    assert "Main risks" in report_text
    assert "No verified contract findings" in report_text


def test_prior_written_subcontractor_approval_is_not_reported_as_missing(client, consenting, fakes):
    prior_approval = (
        "The Consultant shall not engage a subcontractor to perform any services without the Company's prior "
        "written approval."
    )
    fakes.script[ContractAnalysis] = ContractAnalysis(
        contract_type="Independent consultancy agreement",
        summary="Subcontracting terms.",
        overall_risk="high",
        overall_rationale="The approval process is unclear.",
        missing_or_unclear=["No prior approval requirement for subcontractors"],
        clauses=[
            Clause(
                title="No prior approval for subcontractors",
                category="Subcontracting",
                finding_type="missing_protection",
                affected_party="Consultant",
                severity="high",
                severity_rationale="High: subcontractors can be used without review.",
                evidence_quote=prior_approval,
                explanation="The agreement does not require prior approval.",
                suggested_wording="Require prior written approval.",
            ),
            Clause(
                title="Repeated subcontractor approval finding",
                category="Subcontracting",
                finding_type="missing_protection",
                affected_party="Both Parties",
                severity="medium",
                severity_rationale="Medium: approval is unclear.",
                evidence_quote=prior_approval,
                explanation="Subcontractors may be used without prior approval.",
                suggested_wording="Obtain approval first.",
            ),
        ],
    )
    doc_id = upload(client, consenting, samples.docx_text(prior_approval), "prior-subcontractor-approval.docx")
    response = client.post("/api/contracts/analyze", json={"document_id": doc_id}, headers=consenting)
    assert response.status_code == 200, response.text
    result = response.json()["result"]
    assert result["clauses"] == []
    assert result["missing_or_unclear"] == []
    assert result["overall_risk"] == "low"
    assert result["verified_subcontracting_terms"] == [{
        "kind": "prior_approval_requirement",
        "quote": prior_approval,
        "page": 1,
    }]
    report = client.get(f"/api/reports/{response.json()['id']}", headers=consenting).content
    report_text = zipfile.ZipFile(io.BytesIO(report)).read("word/document.xml").decode()
    assert "Main risks" in report_text
    assert "No verified contract findings" in report_text
    assert prior_approval in report_text


def test_contract_result_has_no_law_or_jurisdiction_fields(client, consenting, fakes):
    contract_script(fakes)
    doc_id = upload(client, consenting, samples.docx_text(CONTRACT))
    response = client.post("/api/contracts/analyze", json={"document_id": doc_id}, headers=consenting)
    result = response.json()["result"]
    assert "jurisdiction" not in result
    assert "legal_coverage" not in result
    assert "related_sources" not in result


@pytest.mark.parametrize("governing_text", [
    "This Agreement is governed by the laws of Pakistan.",
    "This Agreement is governed by the laws of the State of California.",
    "This Agreement is governed by the laws of England and Wales.",
    "This Agreement is governed by the laws of Germany.",
    "No governing law is specified.",
])
def test_contract_analysis_is_the_same_across_governing_laws(
    client, consenting, fakes, governing_text
):
    contract_script(fakes)
    text = f"FICTIONAL agreement.\n{governing_text}\nThe term may end after 30 days."
    doc_id = upload(client, consenting, samples.docx_text(text), "global-contract.docx")
    response = client.post("/api/contracts/analyze", json={"document_id": doc_id}, headers=consenting)
    assert response.status_code == 200
    result = response.json()["result"]
    assert "jurisdiction" not in result
    assert "legal_coverage" not in result
    assert "related_sources" not in result


def test_groq_does_not_retry_rate_limit_beyond_wait_cap(monkeypatch):
    import httpx
    import pytest
    from app.ai import AIError, GroqLLM

    calls = []

    def limited(*args, **kwargs):
        calls.append(1)
        return httpx.Response(
            429,
            headers={"retry-after": "31"},
            text='{"error":{"message":"private provider detail","organization":"org-secret"}}',
            request=httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions"),
        )

    monkeypatch.setattr("app.ai.httpx.post", limited)
    llm = object.__new__(GroqLLM)
    llm.key, llm.model = "not-a-real-key", "test-model"
    with pytest.raises(AIError, match="in 31 seconds") as error:
        llm.structured("system", [{"role": "user", "content": "test"}], ContractAnalysis)
    assert len(calls) == 1
    assert "org-secret" not in str(error.value) and "private provider detail" not in str(error.value)


def test_groq_retries_once_after_short_retry_after(monkeypatch):
    import httpx
    from pydantic import BaseModel
    from app.ai import GroqLLM

    class Reply(BaseModel):
        ok: bool

    calls = []
    sleeps = []

    def respond(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(
                429,
                headers={"retry-after": "2"},
                request=httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions"),
            )
        return httpx.Response(
            200,
            json={"choices": [{"finish_reason": "stop", "message": {"content": '{"ok":true}'}}]},
            request=httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions"),
        )

    monkeypatch.setattr("app.ai.httpx.post", respond)
    monkeypatch.setattr("app.ai.time.sleep", sleeps.append)
    llm = object.__new__(GroqLLM)
    llm.key, llm.model = "not-a-real-key", "test-model"

    assert llm.structured("system", [{"role": "user", "content": "test"}], Reply).ok is True
    assert len(calls) == 2
    assert sleeps == [2]


def test_groq_does_not_retry_rate_limit_more_than_once(monkeypatch):
    import httpx
    import pytest
    from app.ai import AIError, GroqLLM

    calls = []
    sleeps = []

    def limited(*args, **kwargs):
        calls.append(1)
        return httpx.Response(
            429,
            headers={"retry-after": "1"},
            request=httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions"),
        )

    monkeypatch.setattr("app.ai.httpx.post", limited)
    monkeypatch.setattr("app.ai.time.sleep", sleeps.append)
    llm = object.__new__(GroqLLM)
    llm.key, llm.model = "not-a-real-key", "test-model"

    with pytest.raises(AIError, match="Groq is rate-limited"):
        llm.structured("system", [{"role": "user", "content": "test"}], ContractAnalysis)
    assert len(calls) == 2
    assert sleeps == [1]


def test_rights_rate_limit_exposes_retry_after_header(client, consenting, fakes, corpus):
    from app.ai import RateLimitError

    def limited(*args, **kwargs):
        raise RateLimitError(7)

    fakes.structured = limited
    response = client.post(
        "/api/rights/chat",
        json={"jurisdiction": "Punjab", "messages": [{"role": "user", "content": "What does this law say?"}]},
        headers={**consenting, "Origin": "http://localhost:3000"},
    )
    assert response.status_code == 429
    assert response.headers["retry-after"] == "7"
    assert response.headers["access-control-expose-headers"] == "Retry-After"


def test_groq_truncated_structured_response_fails_explicitly(monkeypatch):
    import httpx
    import pytest
    from app.ai import AIError, GroqLLM

    monkeypatch.setattr(
        "app.ai.httpx.post",
        lambda *args, **kwargs: httpx.Response(
            200,
            json={"choices": [{"finish_reason": "length", "message": {"content": ""}}]},
            request=httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions"),
        ),
    )
    llm = object.__new__(GroqLLM)
    llm.key, llm.model = "not-a-real-key", "test-model"
    with pytest.raises(AIError, match="structured-output limit"):
        llm.structured("system", [{"role": "user", "content": "test"}], ContractAnalysis)


def test_ingestion_requires_official_https_urls_and_judgment_reuse_authorization(tmp_path, empty_corpus, monkeypatch):
    import json
    import pytest
    from app.ingest import _load, _validate_source_url, ingest
    from app.db import _session_factory
    from tests.doubles import FakeEmbedder

    for url in ("http://scp.gov.pk/judgment.pdf", "https://example.org/judgment.pdf", "https://user:pass@scp.gov.pk/judgment.pdf"):
        with pytest.raises(ValueError):
            _validate_source_url(url)
    with pytest.raises(ValueError, match="inside its data directory"):
        _load({"file": "../outside.pdf"}, tmp_path)

    calls = []

    class Redirect:
        status_code = 302
        headers = {"location": "http://127.0.0.1/private"}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

    def redirect_only(method, url, **kwargs):
        calls.append(url)
        return Redirect()

    monkeypatch.setattr("app.ingest.httpx.stream", redirect_only)
    with pytest.raises(ValueError, match="must use HTTPS"):
        _load({"download_url": "https://scp.gov.pk/start"}, tmp_path)
    assert calls == ["https://scp.gov.pk/start"]

    (tmp_path / "sample.txt").write_text("A synthetic judgment about notice and a tenant's rights, supplied solely for testing.")
    manifest = tmp_path / "judgments.json"
    manifest.write_text(json.dumps({"items": [{
        "court": "Test Court",
        "title": "Synthetic judgment",
        "jurisdiction": "PK",
        "source_url": "https://scp.gov.pk/test-judgment",
        "file": "sample.txt",
        "reuse_authorized": False,
        "reuse_note": "",
    }]}))
    monkeypatch.setattr(
        "app.ingest._load",
        lambda *args: pytest.fail("Unauthorized judgment source was accessed."),
    )
    with _session_factory()() as db, pytest.raises(ValueError, match="reuse authorization"):
        ingest("judgments", manifest, db, FakeEmbedder())


def test_report_removes_internal_processing_notes_and_unverified_quotes():
    from app.services.reports import contract_docx, public_contract_result

    result = {
        "contract_type": "Service agreement",
        "document": {"filename": "sample.pdf", "pages": 1},
        "summary": "Legacy summary.",
        "overall_risk": "high",
        "overall_rationale": "Legacy rationale.",
        "limitations": [
            "One or more missing-item suggestions were omitted because no verified finding quoted the contract.",
            "OCR can contain mistakes.",
        ],
        "clauses": [
            {"title": "Verified term", "severity": "high", "severity_rationale": "Medium: only limited concern.", "evidence_verified": True, "evidence_quote": "Exact words.", "page": 1, "finding_type": "commercial_risk", "category": "Fees", "affected_party": "Company", "explanation": "A practical concern.", "suggested_wording": "A draft.", "suggestion_review_note": "Internal model-processing note."},
            {"title": "Unverified term", "severity": "high", "evidence_verified": False, "evidence_quote": "Made-up quote."},
        ],
        "related_sources": [],
        "missing_or_unclear": [],
    }
    clean = public_contract_result(result)
    assert clean["limitations"] == ["OCR can contain mistakes."]
    assert clean["missing_or_unclear"] == []
    assert [clause["title"] for clause in clean["clauses"]] == ["Verified term"]
    assert clean["clauses"][0]["severity_rationale"].startswith("High:")
    assert clean["clauses"][0]["affected_party"] == "Unclear from the agreement"
    assert "suggestion_review_note" not in clean["clauses"][0]
    xml = zipfile.ZipFile(io.BytesIO(contract_docx(result))).read("word/document.xml").decode()
    assert "omitted because" not in xml
    assert "Internal model-processing note" not in xml
    assert "Made-up quote" not in xml


def test_saved_report_merges_revision_and_partial_work_risks():
    from app.services.reports import public_contract_result

    result = public_contract_result({
        "clauses": [
            {"title": "Revision Limit", "category": "Revisions", "severity": "medium", "explanation": "Only one revision round is stated.", "suggested_wording": "Clarify extra revisions.", "evidence_verified": True, "evidence_quote": "One revision round is included.", "page": 1},
            {"title": "Acceptance/Revisions", "category": "Acceptance", "severity": "low", "explanation": "The acceptance process also limits revisions.", "suggested_wording": "State the correction process.", "evidence_verified": True, "evidence_quote": "Corrections must be listed in writing.", "page": 1},
            {"title": "Termination Valuation", "category": "Termination", "severity": "medium", "explanation": "Partial work value is unclear.", "suggested_wording": "Agree a valuation method.", "evidence_verified": True, "evidence_quote": "Partial work value is not stated.", "page": 2},
            {"title": "Partial Work Valuation", "category": "Termination", "severity": "high", "explanation": "Unfinished work may create a payment dispute.", "suggested_wording": "Set a payment method.", "evidence_verified": True, "evidence_quote": "Advance payment for unfinished work is unclear.", "page": 2},
        ],
    })
    titles = [clause["title"] for clause in result["clauses"]]
    assert titles.count("Revision and correction process") == 1
    assert titles.count("Payment for unfinished work") == 1


def test_judgment_search_excludes_records_without_reuse_authorization(corpus):
    from app.db import _session_factory
    from app.models import Judgment, JudgmentChunk
    from app.services.retrieval import search_judgments
    from tests.doubles import FakeEmbedder

    query = "tenant eviction written notice"
    embedder = FakeEmbedder()
    vector = embedder.embed([query])[0]
    with _session_factory()() as db:
        unlicensed = Judgment(
            jurisdiction="PK",
            court="Test Court",
            title="Unlicensed judgment",
            source_url="https://scp.gov.pk/unlicensed",
            reuse_authorized=False,
        )
        db.add(unlicensed)
        db.flush()
        db.add(JudgmentChunk(judgment_id=unlicensed.id, jurisdiction="PK", text="tenant eviction written notice", embedding=vector))
        db.commit()
        results = search_judgments(db, embedder, query)
    assert "Unlicensed judgment" not in {result["title"] for result in results}


def test_case_search_filters_by_court_and_inclusive_decision_dates(client, consenting, fakes, corpus):
    response = client.post(
        "/api/cases/search",
        json={
            "query": "evict tenant without written notice",
            "court": "Test High Court",
            "date_from": "2020-05-01",
            "date_to": "2020-05-01",
            "explain": False,
        },
        headers=consenting,
    )
    assert response.status_code == 200
    results = response.json()["results"]
    assert len(results) == 1
    assert results[0]["title"] == "Tenant v Landlord"
    assert results[0]["decided_on"] == "2020-05-01"

    available = client.get("/api/cases/filters", headers=consenting)
    assert available.status_code == 200
    assert available.json()["courts"] == ["Test High Court"]
    assert available.json()["date_range"] == {"earliest": "2020-05-01", "latest": "2020-05-01"}


def test_case_search_rejects_reversed_date_range(client, consenting, fakes):
    response = client.post(
        "/api/cases/search",
        json={"query": "agreement enforcement", "date_from": "2024-01-02", "date_to": "2024-01-01"},
        headers=consenting,
    )
    assert response.status_code == 422


def test_case_details_keep_missing_metadata_empty_and_hide_unauthorized(client, consenting, corpus):
    from sqlalchemy import select
    from app.db import _session_factory
    from app.models import Judgment

    with _session_factory()() as db:
        missing_metadata = db.scalar(select(Judgment).where(Judgment.title == "Licence Holder v Authority"))
        unauthorized = Judgment(
            jurisdiction="PK",
            court="Test Court",
            title="Unauthorized test record",
            source_url="https://scp.gov.pk/unauthorized",
            reuse_authorized=False,
        )
        db.add(unauthorized)
        db.commit()
        missing_id, unauthorized_id = str(missing_metadata.id), str(unauthorized.id)

    details = client.get(f"/api/cases/{missing_id}", headers=consenting)
    assert details.status_code == 200
    assert details.json()["citation"] is None
    assert details.json()["decided_on"] is None
    assert details.json()["source_url"] == "https://scp.gov.pk/j2"

    hidden = client.get(f"/api/cases/{unauthorized_id}", headers=consenting)
    assert hidden.status_code == 404


def test_judgment_ingestion_skips_existing_source_without_reembedding(corpus, tmp_path):
    import json
    from app.db import _session_factory
    from app.ingest import ingest
    from tests.doubles import FakeEmbedder

    manifest = tmp_path / "duplicate-judgment.json"
    manifest.write_text(json.dumps({"items": [{
        "court": "Test High Court",
        "title": "Tenant v Landlord",
        "jurisdiction": "PK",
        "source_url": "https://scp.gov.pk/j1",
        "file": "not-read-for-duplicate.txt",
        "reuse_authorized": True,
        "reuse_note": "Synthetic test fixture.",
    }]}))
    with _session_factory()() as db:
        assert ingest("judgments", manifest, db, FakeEmbedder()) == {
            "ingested": 0,
            "skipped_already_present": 1,
        }
