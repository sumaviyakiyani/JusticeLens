# JusticeLens

AI legal intelligence for Pakistan, with four tools behind an interactive 3D world map:

| Tool | What it does |
|---|---|
| **Contract Intelligence** | Upload a contract (PDF, DOCX, photo/scan). Finds evidence-backed issues, rates them Low, Medium or High, quotes the original text, explains practical consequences, suggests draft wording, and exports a Word report. |
| **Know Your Rights** | Chat about your problem. Asks follow-up questions, answers only from legal sources loaded in the database, with links, and drafts an editable complaint or application. |
| **Legal Fraud Detection** | Upload a notice or summons. Lists warning signs, separates *suspicious indicators* from *unverified information* and *verified information*, and tells you how to verify it officially. It never says a document is genuine or fake. |
| **Case Law Research** | Ask a question in plain words and get matching passages from the judgments in your database, with court, date, citation and a link to the original. |

> **Important:** Corpus counts are environment-specific. The API reports loaded sources by jurisdiction, but counts do not establish completeness or current legal validity. Current law and amendment status must be checked against the official publication. An empty judgment corpus means Case Law cannot return judgments; this is not Pakistan-wide legal coverage.
> This software gives general information, not legal advice.

## 1. What you need

| Requirement | Why | Where to get it |
|---|---|---|
| Python 3.11+ | backend | python.org |
| Node.js 20.12+ | website | nodejs.org |
| PostgreSQL 15+ **with pgvector** | database + search | Local: install PostgreSQL and the `pgvector` package. Hosted: Supabase or Neon (pgvector included) |
| Tesseract OCR | reads scanned files and photos | Ubuntu: `sudo apt install tesseract-ocr` · macOS: `brew install tesseract` · Windows: [UB Mannheim installer](https://github.com/UB-Mannheim/tesseract/wiki), then add its install directory to PATH |
| **Groq API key + model name** (required) | contract/fraud/rights analysis | console.groq.com |
| Local BGE model (default, **download it once before starting**, see section 3) | legal search embeddings | [BAAI/bge-base-en-v1.5](https://huggingface.co/BAAI/bge-base-en-v1.5), cached under `HUGGINGFACE_CACHE_DIR` |

Optional: Gemini embeddings can be selected with `EMBEDDING_PROVIDER=gemini` and require `GEMINI_API_KEY`; billing and quota depend on your Google project. Supabase Storage is *not* required; uploads are stored privately on the server's disk (`STORAGE_DIR`).

### Windows Tesseract setup

OCR is only needed for scanned PDFs and photos. The API can start without the Tesseract executable; an OCR upload then returns a clear HTTP 503 error instead of crashing the server.

1. Download the 64-bit installer from the [UB Mannheim Tesseract page](https://github.com/UB-Mannheim/tesseract/wiki). Install into a new, dedicated folder (for example `D:\Tools\Tesseract-OCR`); do not choose a folder containing other files, because the installer warns that uninstalling removes the installation directory.
2. Ensure English language data (`eng`) is selected in the installer.
3. Open Start and search **Edit environment variables for your account**. Under **User variables**, select `Path` → **Edit** → **New**, add the install directory (for example `D:\Tools\Tesseract-OCR`), and confirm each dialog. Fully restart VS Code so its terminal and backend inherit the updated path.
4. In a new PowerShell terminal, verify:
   ```powershell
   tesseract --version
   tesseract --list-langs
   ```
   Confirm that `eng` appears in the language list. The backend defaults to `OCR_LANG=eng`.
   If you prefer not to change `Path`, set `TESSERACT_CMD=D:\Tools\Tesseract-OCR\tesseract.exe` in the project `.env` and restart the backend.

## 2. Configure

```bash
cp .env.example .env
```
Open `.env` and fill in: `DATABASE_URL`, `JWT_SECRET`, `GROQ_API_KEY`, `GROQ_MODEL`, `GEMINI_API_KEY`. Every line is explained inside the file.

Local database example (Ubuntu):
```bash
sudo apt install postgresql postgresql-contrib postgresql-16-pgvector   # package name varies by version
sudo -u postgres psql -c "CREATE ROLE justicelens SUPERUSER LOGIN PASSWORD 'justicelens'" -c "CREATE DATABASE justicelens OWNER justicelens"
```
(The migration runs `CREATE EXTENSION vector`, so the database user needs permission to create extensions; on Supabase enable the *vector* extension in the dashboard first.)

## 3. Install and run

**Backend** (terminal 1):
```bash
cd services/api
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
alembic upgrade head               # creates all tables
# The API never downloads the embedding model itself. Fetch it once, using the same cache folder as HUGGINGFACE_CACHE_DIR in .env:
python -c "from sentence_transformers import SentenceTransformer as S; S('BAAI/bge-base-en-v1.5', cache_folder=r'<HUGGINGFACE_CACHE_DIR>')"
uvicorn app.main:app --port 8000
```
Check http://localhost:8000/api/health — it should show `"database": true, "pgvector": true`, and `llm_configured`/`gemini_configured` true once your keys are in `.env`.

**Website** (terminal 2):
```bash
cd apps/web
npm install
npm run dev                        # open http://localhost:3000
```
Create an account on any tool page, accept the AI-processing notice, and use the tools.

## 4. Run the tests
```powershell
Set-Location D:\justicelens\services\api
$env:JUSTICELENS_TEST_DATABASE = "justicelens_test_contract_audit"
.\.venv\Scripts\Activate.ps1
python -m pytest
Set-Location D:\justicelens\apps\web
npm run build
```
Create a disposable empty PostgreSQL database named `justicelens_test_contract_audit` before the run; the fixture resets its schema. Do not use the application database.
The fixture drops and recreates the selected test database's `public` schema. It refuses database names outside the `justicelens_test_` prefix and refuses the configured application database. Never point tests at the live `justicelens` database.
The tests never call Groq or Gemini (they use clearly labelled test doubles in `tests/doubles.py`). See "Known limitations".

## 5. Loading legal data (do this to enable Rights and Case Law)

JusticeLens does not scrape or invent law. Included legal files and live database contents are environment-specific. Every source's status and provenance must be reviewed; the loaded corpus is not comprehensive and must not be presented as complete Pakistani coverage.

1. Find the exact document on an official publication source, download it yourself, and check its title, amendments/current status, and text against that publication. Verified starting points include:
   - [Pakistan Code](https://pakistancode.gov.pk/) and the Ministry of Law and Justice [Document Retrieval System](https://drs.molaw.gov.pk/Home) for federal laws.
   - [Supreme Court of Pakistan judgments search](https://scp.gov.pk/JudgmentsSearch) for Supreme Court judgments.
   - [Punjab Laws Online](https://www.punjablaws.gov.pk/) for Punjab legislation. For other provinces, use the relevant provincial government's own legislation or Gazette publication.

   Use the URL of the individual official document as `source_url`, not a search-result page or a third-party copy. Save the downloaded file locally under `services/api/data/statutes/` or `services/api/data/judgments/`. Preserve original downloads and do not add unchecked text.
2. Before ingestion, compare the downloaded text with the official publication and record the exact title, jurisdiction, provision mapping (when known), publication/effective dates, amendment status, source URL, and a `status_note` for any remaining uncertainty. These metadata are tracked separately; `official_host` means only that the URL uses a configured HTTPS host, not that the text or its legal currency has been verified. See `services/api/data/examples/statutes.manifest.example.json`.
3. Run (with the virtualenv active, from `services/api`):
   ```bash
   python -m app.ingest statutes data/statutes.json
   ```
4. Candidate official judgment portals:
   - [Supreme Court of Pakistan judgment search](https://scp.gov.pk/JudgmentsSearch) and [latest judgments](https://scp.gov.pk/LatestJudgments/JudgmentsSearch); the listing links to individual PDFs on `scp.gov.pk/Judgments/`.
   - [Lahore High Court judgments approved for reporting](https://data.lhc.gov.pk/reported_judgments/judgments_approved_for_reporting); individual PDFs are linked on `sys.lhc.gov.pk/appjudgments/`.
   - [Sindh High Court case law portal](https://caselaw.shc.gov.pk/caselaw/public/home); the portal lists decisions and links to individual downloads.
   - [Peshawar High Court reported judgments](https://www.peshawarhighcourt.gov.pk/PHCCMS/reportedJudgments.php?action=search).
   - [Islamabad High Court judgments](https://mis.ihc.gov.pk/frmJgmnt.aspx?jgs=1).

   The Supreme Court, Islamabad High Court, Lahore High Court, and Sindh High Court portals were inspected on 2026-12-23. One **pending research lead, not a verified or ingestible corpus item**: the Lahore High Court reported-judgments index lists *Regular Second Appeal 1458244.225-12 (Muhammad Akram v. Mst. Shahnaz Bibi)* and a tag line about specific performance of an agreement, linking to the [individual court PDF](https://sys.lhc.gov.pk/appjudgments/2026LHC10809.pdf). The index shows an upload date of 2026-12-23, not a verified decision date; a citation and reuse permission were not established. The PDF was not accessed or downloaded. No judgment about breach of contract, contractual damages, or recovery of money was independently verified in this pass. A portal listing and a PDF link establish where a document is published, not permission for download, storage, reproduction, or AI use. No reuse permission or applicable license was confirmed on the pages reviewed. Treat this as a research lead only, and independently verify the full case record and reuse rights before use. The Supreme Court site displays an all-rights-reserved notice; reuse terms for the listed High Court sources were not confirmed. **Do not download, bulk collect, or ingest judgments until authorization or an applicable reuse license has been confirmed.**

   `services/api/data/judgments.pending.json` records this single lead without inventing its decision date or citation. It is intentionally not ingestible (`reuse_authorized: false`, missing local judgment file). Do not download the PDF to satisfy the manifest until permission is documented. The linked PDF uses `sys.lhc.gov.pk`, which is not in the default `OFFICIAL_SOURCE_HOSTS`; an administrator must review and configure that exact host before any authorized ingestion.

   As of the read-only database check on 2026-12-23, this configured installation contained **0 judgments, 0 authorized judgments, and 0 judgment passages**. No statute data was changed. Case Law search and filters are implemented, but useful results require an authorized corpus. The ingestion command requires `reuse_authorized: true` and a documented `reuse_note`; this records the administrator's assertion and is not an independent rights determination.

   After authorization is documented, manually select individual official PDFs, verify the exact title, court, decision date and citation against the court record, preserve the original, and prepare a manifest based on `services/api/data/examples/judgments.manifest.example.json`. Each item must include `court`, `title`, `jurisdiction` (`PK`), `source_url` (the individual HTTPS document URL on a configured official host), and a local `file` path relative to the manifest or an approved `download_url`. `decided_on` must be an ISO `YYYY-MM-DD` date when known; `citation` may be `null` when the court record provides none. Set `reuse_authorized` to `true` only after review and explain permission and scope in `reuse_note`. The ingestion pipeline now checks authorization before accessing any judgment file or URL. Keep unapproved candidates out of the ingest manifest.

On Windows PowerShell, from the project directory:
```powershell
Set-Location D:\justicelens\services\api
.\.venv\Scripts\Activate.ps1
python -m app.ingest statutes data\statutes.json
# After preparing and checking the judgments manifest:
python -m app.ingest judgments data\judgments.json
```

The current statute manifest also stages Punjab employment-law primary texts: the Industrial and Commercial Employment (Standing Orders) Ordinance, 1968; the Shops and Establishments Ordinance, 1969 and its 2023 amendment; the Punjab Industrial Relations Act 2010; the Punjab Domestic Workers Act 2019; the Punjab Home-Based Workers Act 2023; and the Punjab Labour Code 2026. Each employment record has a status note. In particular, section 1(3) of the Labour Code requires a Government commencement notification; the official Gazette index check on 2026-12-25 did not locate one. Do not treat that Code as operative, or infer that its listed repeals have taken effect, until the notification is verified. The standalone 2012 Standing Orders and 2018 Shops amendment PDFs are image scans and have not been text-verified for ingestion; the existing records disclose this amendment-history limitation.

### Administrator source-verification workflow

1. Select an individual official publication, not a search-results page or a third-party copy. Do not fetch a URL until its exact host is reviewed and placed in `OFFICIAL_SOURCE_HOSTS`.
2. Preserve the original download. Compare extracted text, document title, provision labels, jurisdiction, and available publication/effective dates with the official publication.
3. Check amendment, repeal, and commencement status against an authoritative source. Record the check date and method. If not confirmed, set `amendment_status` to `unverified` and state the uncertainty in `status_note`.
4. For judgments, independently document reuse permission or the applicable license. Set `reuse_authorized: true` only after that review and describe its scope in `reuse_note`; website availability alone is not authorization.
5. Ingest a small reviewed manifest. Check `/api/legal/status?jurisdiction=PK` and `/api/legal/sources?jurisdiction=PK`, then verify retrieved passages and source URLs. Do not describe the corpus as comprehensive.
6. Recheck source URLs and legal currency on a documented schedule. Update metadata only after a new review; do not overwrite preserved source files.

Notes:
- Re-running is safe: items whose `source_url` already exists are skipped.
- Ingestion adds records; it does not reset the database. Each item is committed as it is processed, so if a run stops part-way, rerunning skips items already committed.
- A source is marked `official_host` only if its HTTPS URL's host is listed in `OFFICIAL_SOURCE_HOSTS`. That records the host, not content authenticity, current legal status, or reuse permission.
- `status_note` records any separately unverified legal currency/amendment limitation; it is not legal validation and must not be omitted when status has not been checked.
- Set `OFFICIAL_SOURCE_HOSTS=pakistancode.gov.pk,drs.molaw.gov.pk,scp.gov.pk,punjablaws.gov.pk,punjablaws.punjab.gov.pk` for the official portals documented above.
- Text is split into ~1,500-character passages and embedded locally with `BAAI/bge-base-en-v1.5` by default (`EMBEDDING_PROVIDER=local`). The model is MIT-licensed and its files are cached under `HUGGINGFACE_CACHE_DIR`. Set `EMBEDDING_PROVIDER=gemini` only if you intentionally provide and test Gemini credentials.
- Large corpora take time and disk space to embed locally; start with a handful of reviewed Acts.
- Scanned judgments are read with OCR, which can contain mistakes.
- Contract analysis reviews wording only; it does not check the contract against any law. Rights and Case Law are restricted to `PK`.

## 6. API documentation
Interactive docs: http://localhost:8000/docs (all routes, try them out after clicking *Authorize* with a token from `/api/auth/login`).

Case Law results show the recorded case title, court, optional citation/date, retrieved passage snippets, and original source URL. An optional AI-generated relevance explanation is labelled separately from judgment text and is not the court's reasoning. A semantic similarity score ranks passages; it does not establish legal relevance, precedential force, current validity, or comprehensive Pakistan coverage. Missing citations and dates remain unreported rather than inferred.

| Route | Purpose |
|---|---|
| `POST /api/auth/register`, `/login`, `GET /me`, `PUT /consent` | accounts and AI-processing consent |
| `POST /api/documents/upload`, `GET /api/documents`, `GET/DELETE /api/documents/{id}` | upload, list, read, delete documents |
| `POST /api/contracts/analyze` | `{document_id}` → clause analysis of the wording only |
| `POST /api/fraud/analyze` | `{document_id}` → indicators, extracted details, verification steps |
| `POST /api/rights/chat` | `{messages[]}` → follow-ups or sourced answer |
| `POST /api/rights/draft` | `{messages[], draft_type, recipient?}` → editable draft |
| `POST /api/cases/search` | `{query, court?, date_from?, date_to?, limit?, explain?}` → semantic passage matches, optionally filtered by court and inclusive decision dates |
| `GET /api/cases/filters` | available courts and indexed decision-date bounds, from authorized Pakistan judgments only |
| `GET /api/cases/{id}` | authorized judgment metadata and indexed passage count |
| `GET /api/legal/status?jurisdiction=PK`, `/api/legal/sources?jurisdiction=PK` | loaded source counts and metadata; not proof of completeness or current validity |
| `GET /api/reports/{analysis_id}?format=docx\|json` | download a report |
| `GET /api/health` | status of database, pgvector and AI configuration |

## 7. Deploying
- **Frontend (Vercel):** import the repo, set the root directory to `apps/web`, add `NEXT_PUBLIC_API_URL` (your backend's public https address).
- **Backend (Render, Railway, Fly, a VPS):** the service needs Python, **Tesseract installed** (use a Dockerfile or a host that allows `apt`), all backend variables from `.env`, and a **persistent disk** mounted at `STORAGE_DIR` (uploads live there). Start command: `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT`. Run **one** instance (the rate limiter is in memory).
- Set `CORS_ORIGINS` to your website's exact https address and use a fresh `JWT_SECRET`.
- Serve both over HTTPS.

## 8. Security design (and what it does not cover)
Passwords are bcrypt-hashed; inputs over bcrypt's 72-byte limit are rejected. Routes need a login token; every document and report lookup is scoped to its owner; uploads are validated by file contents, size-limited and stored under random names outside any public folder; AI calls happen only on the server after the user consents; document text is wrapped as data in prompts; quoted evidence is checked against the real text; legal citations are limited to retrieved sources.
Not covered: the login token is kept in the browser's local storage (an XSS bug would expose it; httpOnly cookies are a hardening step), no email verification or password reset, no antivirus scanning of uploads, in-memory rate limiting.

## 9. Known limitations
See `LIMITATIONS.md`.
