import io
import re
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches

DISCLAIMER = (
    "JusticeLens explains contract wording for general information. It does not provide legal advice or compare the contract with any country's laws."
)
_INTERNAL_LIMITATION = re.compile(
    r"\b(?:omitted because|duplicate findings|unverified or their explanation|"
    r"no verified finding quoted|not reported because|not flagged solely because|pipeline|model-processing)\b",
    re.I,
)
_SEVERITY_ORDER = {"low": 0, "medium": 1, "high": 2}


def _short_text(text: object, limit: int) -> str:
    value = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(value) <= limit:
        return value
    return value[:limit].rsplit(" ", 1)[0].rstrip(" ,.;") + "."


def _merge_unique_findings(clauses: list[dict]) -> list[dict]:
    merged: list[dict] = []
    for clause in clauses:
        title = str(clause.get("title", "")).casefold()
        context = " ".join((
            title,
            str(clause.get("category", "")).casefold(),
            str(clause.get("explanation", "")).casefold(),
        ))
        if "revision" in context or ("acceptance" in context and "revision" in context):
            topic = "revisions"
        elif "partial" in context and ("work" in context or "termination" in context):
            topic = "partial-work"
        else:
            topic = ""
        clause["_simple_topic"] = topic
        duplicate = next(
            (item for item in merged if item["_simple_topic"] == topic and topic),
            None,
        )
        if duplicate:
            if _SEVERITY_ORDER.get(str(clause.get("severity", "low")), 0) > _SEVERITY_ORDER.get(str(duplicate.get("severity", "low")), 0):
                duplicate["severity"] = clause["severity"]
            for key in ("evidence_quote", "page", "related_evidence"):
                if not duplicate.get(key) and clause.get(key):
                    duplicate[key] = clause[key]
            continue
        merged.append(clause)
    for clause in merged:
        clause.pop("_simple_topic", None)
    for clause in merged:
        context = " ".join((
            str(clause.get("title", "")),
            str(clause.get("category", "")),
            str(clause.get("explanation", "")),
        )).casefold()
        if "revision" in context:
            clause["title"] = "Revision and correction process"
        elif "partial" in context and "work" in context:
            clause["title"] = "Payment for unfinished work"
    return merged


def public_contract_result(r: dict) -> dict:
    """Remove internal processing notes from both current and previously saved reports."""
    result = dict(r)
    result["limitations"] = [x for x in r.get("limitations", []) if not _INTERNAL_LIMITATION.search(x)]
    result["missing_or_unclear"] = list(r.get("missing_or_unclear", []))
    result.pop("jurisdiction", None)
    result.pop("legal_coverage", None)
    result.pop("related_sources", None)
    clauses = []
    for original in r.get("clauses", []):
        if original.get("evidence_verified") is not True:
            continue
        clause = dict(original)
        severity = str(clause.get("severity", "low")).casefold()
        clause["severity"] = severity if severity in _SEVERITY_ORDER else ("high" if severity == "critical" else "low")
        rationale = str(clause.get("severity_rationale") or "").strip()
        existing_label = re.match(
            r"^(low|medium|high)(?:\s+severity|\s+risk)?\s*[:.-]\s*",
            rationale,
            re.I,
        )
        if existing_label and existing_label.group(1).casefold() != clause["severity"]:
            rationale = (
                "The quoted wording supports this "
                f"{clause['severity']} level of practical exposure: {clause.get('explanation', 'see the finding below')}"
            )
        elif rationale:
            rationale = re.sub(
                r"^(?:low|medium|high)(?:\s+severity|\s+risk)?\s*[:.-]\s*",
                "",
                rationale,
                count=1,
                flags=re.I,
            )
        if rationale:
            clause["severity_rationale"] = f"{clause['severity'].capitalize()}: {rationale}"
        else:
            rationale = "The verified wording supports the practical risk described, with contractual limits considered."
            clause["severity_rationale"] = f"{clause['severity'].capitalize()}: {rationale}"

        quote = str(clause.get("evidence_quote") or "")
        affected_party = clause.get("affected_party")
        unsupported_attribution = False
        if affected_party == "Company" and not re.search(r"\bCompany\b", quote, re.I):
            unsupported_attribution = True
        elif affected_party == "Consultant" and not re.search(r"\bConsultant\b", quote, re.I):
            unsupported_attribution = True
        elif affected_party == "Both Parties":
            roles = set(re.findall(
                r"\b(?:Company|Consultant|Client|Developer|Customer|Provider|Landlord|Tenant)\b",
                quote,
                re.I,
            ))
            unsupported_attribution = not re.search(r"\bBoth Parties\b", quote, re.I) and len(roles) < 2
        if affected_party not in {"Company", "Consultant", "Both Parties", "Unclear from the agreement"} or unsupported_attribution:
            clause["affected_party"] = "Unclear from the agreement"
            clause["affected_party_reason"] = (
                "The cited wording does not identify this affected party or support mapping the stated role; attribution is left unclear."
            )
        else:
            clause.setdefault("affected_party_reason", "Review the cited contract wording and stated party roles.")
        for key in ("verified_legal_concern", "legal_reference_note", "related_source_ids"):
            clause.pop(key, None)
        clause.setdefault(
            "draft_context",
            {
                "commercial_risk": "Optional negotiation wording",
                "enforceability_concern": "Clarify the responsibility in plain wording",
                "ambiguous_drafting": "Clarifying wording",
                "missing_protection": "Suggested protection, not a stated legal requirement",
            }.get(clause.get("finding_type"), "Suggested wording"),
        )
        clause.pop("suggestion_review_note", None)
        clauses.append(clause)
    prior_approval_terms = any(
        item.get("kind") == "prior_approval_requirement"
        for item in r.get("verified_subcontracting_terms", [])
    )
    if prior_approval_terms:
        clauses = [
            clause for clause in clauses
            if not (
                "subcontract" in " ".join((
                    str(clause.get("title", "")),
                    str(clause.get("category", "")),
                    str(clause.get("explanation", "")),
                )).casefold()
                and re.search(r"\b(?:no prior|without prior|approval is not|required)?approval\b", " ".join((
                    str(clause.get("title", "")),
                    str(clause.get("explanation", "")),
                )).casefold())
            )
        ]
    clauses.sort(key=lambda c: -_SEVERITY_ORDER.get(c.get("severity"), 0))
    clauses = _merge_unique_findings(clauses)
    result["clauses"] = clauses
    risk = max(
        (clause.get("severity", "low") for clause in clauses),
        key=lambda value: _SEVERITY_ORDER.get(value, 0),
        default="low",
    )
    result["overall_risk"] = risk
    important = clauses[:3]
    if important:
        names = [str(clause.get("title", "Finding")).strip() for clause in important]
        result["summary"] = (
            f"The main concerns are {', '.join(names[:2])}. "
            f"These are based on the exact contract wording shown below."
        )
        result["overall_rationale"] = _short_text(
            f"Overall risk is {risk}. The wording may create costs or unclear responsibilities.",
            220,
        )
    else:
        result["summary"] = "No clear wording risk was verified."
        result["overall_rationale"] = "This does not mean the contract is safe."
    return result


def contract_docx(r: dict) -> bytes:
    r = public_contract_result(r)
    d = Document()
    d.add_heading("JusticeLens | Contract Intelligence", 0)
    d.add_heading("Overall risk: " + r.get("overall_risk", "low").upper(), 1)
    d.add_paragraph(_short_text(r.get("summary", "No clear risk was verified."), 220))
    d.add_paragraph(_short_text(r.get("overall_rationale", ""), 220))

    d.add_heading("Main risks", 1)
    if not r["clauses"]:
        d.add_paragraph("No verified contract findings are available in this report.")
        if r.get("verified_subcontracting_terms"):
            d.add_heading("Important contract wording", 2)
            for term in r["verified_subcontracting_terms"]:
                page = f" — page {term['page']}" if term.get("page") else ""
                d.add_paragraph(f"Subcontracting term{page}")
                quote = d.add_paragraph()
                quote.paragraph_format.left_indent = Inches(0.25)
                quote.add_run(f"“{term.get('quote', '')}”").italic = True
    for i, c in enumerate(r["clauses"], 1):
        d.add_heading(f"{i}. {c.get('title', 'Finding')} — {c.get('severity', 'low').upper()}", 2)
        p = d.add_paragraph()
        p.add_run("What is the problem?").bold = True
        d.add_paragraph(_short_text(c.get("explanation", "The exact wording needs review."), 220))
        p = d.add_paragraph()
        p.add_run("What should I clarify or change?").bold = True
        d.add_paragraph(_short_text(c.get("suggested_wording", "Ask for clearer wording."), 220))
        p = d.add_paragraph()
        p.add_run("Exact contract quote").bold = True
        if c.get("page"):
            p.add_run(f" — page {c['page']}")
        quote = d.add_paragraph()
        quote.paragraph_format.left_indent = Inches(0.25)
        quote.add_run(f"“{c.get('evidence_quote', '')}”").italic = True
        if c.get("not_specified"):
            d.add_paragraph().add_run("Missing detail:").bold = True
            d.add_paragraph(_short_text(c["not_specified"], 140))

    for heading, key in (("Missing or unclear", "missing_or_unclear"), ("Limits of this analysis", "limitations")):
        if r[key]:
            d.add_heading(heading, 1)
            for item in r[key]:
                d.add_paragraph(item, style="List Bullet")

    footer = d.sections[0].footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer.add_run(DISCLAIMER).italic = True
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def fraud_docx(r: dict) -> bytes:
    d = Document()
    d.add_heading("JusticeLens document check", 0)
    d.add_paragraph(r["statement"])
    d.add_heading("Suspicious indicators", 1)
    for i in r["suspicious_indicators"]:
        d.add_paragraph(f"[{i['severity'].upper()}] {i['title']}: {i['explanation']} Evidence: “{i['evidence_quote']}”", style="List Bullet")
    d.add_heading("Information found in the document (unverified)", 1)
    for e in r["unverified_information"]:
        d.add_paragraph(f"{e['type']}: {e['value']}", style="List Bullet")
    d.add_heading("Officially verified information", 1)
    d.add_paragraph(r["verified_note"])
    d.add_heading("How to verify safely", 1)
    for s in r["verification_steps"]:
        d.add_paragraph(s, style="List Number")
    footer = d.sections[0].footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer.add_run(DISCLAIMER).italic = True
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()
