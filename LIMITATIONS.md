# Known limitations and manual steps

**Manual steps you must do**
1. Verify the current amendment/repeal status of all ingested statutes against current official Gazettes before relying on them. In particular, obtain and verify any notification commencing the Punjab Labour Code 2026 before treating its provisions or listed repeals as operative.
2. No judgments are loaded; ingest official judgments to enable case research.
3. For a fresh installation, configure PostgreSQL + pgvector and Groq credentials. Local embeddings require downloading the model on first use.

**What was tested in the current environment**
- A real Groq structured-output request succeeded. A real Gemini embedding request failed with HTTP 403; the configured project is not eligible for Gemini free-tier use. Gemini billing was not enabled. Local BGE embeddings, statute ingestion, and legal retrieval were tested successfully.
- Backend tests use clearly labelled doubles for AI and retrieval; their retrieval checks do not establish real semantic quality.
- The frontend production build passed and the local home page returned HTTP 200. Portal interactions and mobile layout were not checked in a browser.
- Output quality of the AI analysis. Evidence quotes are machine-checked against the document; the judgements themselves are the model's and can be wrong.

**Product limits**
- The original two statutes plus seven Punjab employment-law texts are staged in `services/api/data/statutes.json`. Punjab sources come from the official Punjab laws portal, but their current amendment/repeal status is not fully reconciled. Section 1(3) of the Punjab Labour Code 2026 makes commencement notification-dependent; no such notice was located in the official Gazette index as of 2026-12-25. Do not assert the Code is in force or that its listed repeals have taken effect. The standalone Punjab Standing Orders Amendment Act 2012 and Shops Amendment Ordinance 2018 PDFs are image scans and are not included in the ingest manifest pending text verification.
- The staged statutory materials cover one federal statute and a limited Punjab subset; they do not represent comprehensive Pakistan-wide employment-law coverage. Applicability by establishment size, occupation, worker classification, public-service status, and other exclusions still requires case-specific verification. No judgments are loaded. There is no official verification service connected, so "verified information" in fraud checks is always empty by design.
- Only Pakistan (`PK`) is queried; English only. Urdu OCR/chat is not implemented (set `OCR_LANG` and install the Tesseract Urdu pack to experiment).
- Statutes are chunked by size, not by section, so citations point to the document, not a specific section, unless you split the source files by section and set `provision`.
- Case comparison is limited to side-by-side results with a relevance note; there is no dedicated "compare" view.
- Large PDFs: only the first 120,000 characters are analysed; at most 30 scanned pages are OCR'd (both configurable).
- Reports are Word (.docx) only.
- Local-disk storage only (Supabase Storage adapter not written; `app/storage.py` shows the interface).
- Single-process in-memory rate limiting; login token in local storage; no password reset or email verification.
- Live research removes CNIC, mobile, IBAN and email patterns before querying Tavily. Names, addresses and other personal details are still sent.
- Rights citations are checked to be retrieved sources, not to support the statement attached to them. Draft letter text and follow-up messages are not citation-checked.
- Contract analysis contains rules keyed to specific sample-contract sentences (`app/routers/contracts.py`), so test results overstate accuracy on other contracts.
- Six backend tests need `services/api/data/statutes.json`, which is not in the repository.
