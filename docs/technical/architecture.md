# System Architecture Design — InvoiceProof AI

| Metadata | Value |
|---|---|
| **Product Name** | InvoiceProof AI |
| **Document Type** | System Architecture Specification |
| **Version** | 1.0 (MVP Baseline) |
| **Status** | Draft for Technical Review |
| **Primary Baseline** | [requirements.md](file:///c:/AIML/invoiceproof-ai/docs/product/requirements.md) · [user-workflow.md](file:///c:/AIML/invoiceproof-ai/docs/product/user-workflow.md) |
| **Frontend** | React.js + Vite + Tailwind CSS **[Confirmed]** |
| **Backend** | Python 3.11 + FastAPI + Pydantic + JWT **[Confirmed]** |
| **Database** | MongoDB **[Confirmed]** |

> **Architectural Posture:** Designed intentionally as a **modular monolith** tailored for a 14-day internship MVP sprint. Microservices, Kubernetes, and message brokers are avoided to maximize delivery speed, clarity, and maintainability while preserving clean boundaries for future extraction if scale demands it.

---

## 1. Architecture Overview

InvoiceProof AI follows a clean three-tier web architecture separating a responsive **React.js SPA** frontend, a layered **Python 3.11 + FastAPI** backend, and **MongoDB** persistence paired with private file storage. External AI inference (Groq or OpenRouter) is isolated behind an adapter layer so that **LLM proposals never bypass Pydantic validation** and **never act as the authority for financial calculations or database mutations**.

---

## 2. Architecture Goals

| Goal | How the Architecture Achieves It |
|---|---|
| **Traceability & Verifiability** | Every extracted field, discrepancy, and timeline event carries `document_id`, `page_number` (when available), extraction method, confidence, and review status. |
| **Deterministic Financial Integrity** | All arithmetic, tax verification, quantity matching, and balance reconciliation execute exclusively in Python using `Decimal` logic — never inside an LLM prompt. |
| **Strict Tenant Isolation** | Every protected API extracts `organisation_id` from the verified JWT and enforces it on every database query and file access check. |
| **Immutable Evidence Preservation** | Original uploaded file bytes are stored privately under randomized storage keys and are never altered by extraction, overrides, or exports. |
| **MVP Simplicity & Speed** | One modular FastAPI service + one React app + MongoDB, runnable locally with minimal setup and deployable cleanly to standard PaaS hosting. |
| **Provider Replaceability** | LLM provider (Groq/OpenRouter), OCR engine (Tesseract/hosted), file storage (local/S3-compatible), and PDF library sit behind clean adapter interfaces. |

---

## 3. Architectural Style and Design Principles

1. **Modular Monolith [Confirmed]:** Single deployable FastAPI codebase organized by domain module and technical layer.
2. **Separation of Probabilistic AI & Deterministic Rules [Confirmed]:** LLMs propose structured fields and draft wording; Python code validates schemas, computes arithmetic, and flags discrepancies.
3. **Human-in-the-Loop by Design [Confirmed]:** Uncertain extractions, conflict resolutions, and outbound messages require explicit human action.
4. **Fail-Safe Persistence [Confirmed]:** Corrupt files, OCR failures, AI outages, and malformed JSON fail gracefully without losing uploads or writing unverified data.
5. **Immutable Originals + Audited Overrides [Confirmed]:** Edits never mutate raw files or overwrite prior extracted values; every human override appends to `audit_logs`.
6. **Configuration via Environment Variables [Confirmed]:** Zero hardcoded secrets; safe `.env.example` template only.

---

## 4. High-Level System Architecture

```mermaid
flowchart TB
    subgraph Client["Web Client (Browser)"]
        UI["React.js + Vite + Tailwind CSS"]
    end

    subgraph Backend["FastAPI Modular Monolith (Python 3.11)"]
        API["REST API Layer (/api/v1)"]
        Auth["Auth & Tenant Guard (JWT + Pydantic)"]
        Services["Application Services Layer"]
        DocPipe["Document Processing (PyMuPDF / OCR / CSV-XLSX)"]
        AIAdap["AI Adapter (Prompt + Pydantic Validator)"]
        ValEng["Deterministic Validation Engine (Python Decimal)"]
        PDFExp["Evidence Pack PDF Generator"]
    end

    subgraph Data["Persistence & Private Storage"]
        DB[("MongoDB")]
        Store[("Private File Storage\n(Local Dev / Object Storage)")]
    end

    subgraph External["External AI Provider"]
        LLM["Groq or OpenRouter API"]
    end

    UI -->|HTTPS / JSON & Multipart + JWT| API
    API --> Auth
    Auth --> Services
    Services --> DB
    Services --> Store
    Services --> DocPipe
    DocPipe --> Store
    DocPipe --> AIAdap
    AIAdap -->|Sanitized Text Only| LLM
    LLM -->|Candidate JSON / Draft Text| AIAdap
    Services --> ValEng
    ValEng --> DB
    Services --> PDFExp
    PDFExp --> Store
```

---

## 5. Frontend Architecture

The frontend is a responsive Single-Page Application built with **React.js + Vite + Tailwind CSS** (`frontend/`).

### 5.1 Proposed Folder Structure (`frontend/src/`)

| Path | Responsibility |
|---|---|
| `api/` | Centralized HTTP client (fetch/Axios) attaching `Authorization: Bearer <token>`, handling `401` expiry redirects, and mapping API errors cleanly. |
| `context/` | Lightweight auth state context (`user`, `organisation`, `token`, `login`, `logout`). |
| `components/common/` | Reusable UI primitives: buttons, modals, loading states, empty states, error banners, and accessible status badges (`Available`, `Missing`, `Mismatch`, `Needs Review`, `Resolved`). |
| `components/layout/` | App shell, responsive navigation sidebar/header, and organisation indicator. |
| `components/documents/` | Drag-and-drop uploader, file validation feedback, category selector, secure preview/download trigger. |
| `components/extraction/` | Extracted-field table displaying value, source document/page reference, extraction method, confidence score, inline confirm/override controls. |
| `components/discrepancies/` | Discrepancy filter bar, side-by-side conflicting value view, severity badges, resolution note modal. |
| `components/timeline/` | Chronological milestone list with source links and separate `Undated / Needs Review` section. |
| `pages/` | Route views: `LoginPage`, `RegisterPage`, `DashboardPage`, `BuyersPage`, `TransactionsPage`, `TransactionWorkspacePage`. |
| `routes/` | Protected route wrapper redirecting unauthenticated users to `/login`. |

### 5.2 Key Workspace Views
- **Dashboard:** Recent transactions, open discrepancy counts, and quick **New Transaction** entry.
- **Transaction Workspace:** Unified tabbed workspace for a single transaction containing *Overview*, *Documents*, *Extracted Fields*, *Discrepancies*, *Evidence Checklist*, *Timeline*, *Communication Drafts*, and *Evidence Pack Export*.
- **State Discipline:** All calculations shown in the UI come directly from deterministic FastAPI responses (never recomputed loosely from raw LLM JSON on the client).

---

## 6. Backend Architecture

The backend resides in `backend/app/` and follows a clear layered structure.

```mermaid
flowchart TD
    R["1. API Routes (FastAPI Routers)"] --> S["2. Pydantic Schemas (Request / Response Validation)"]
    R --> A["3. Auth & Dependencies (JWT + Org Scope)"]
    R --> SV["4. Services Layer (Use-Case Orchestration)"]
    SV --> DP["5. Document Processing Pipeline (PyMuPDF / OCR / CSV-XLSX)"]
    SV --> AI["6. AI Integration Adapter (Groq / OpenRouter)"]
    SV --> VE["7. Deterministic Validation Engine (Decimal Math & Rules)"]
    SV --> PE["8. PDF Export Service"]
    SV --> M["9. Data Access / Repositories (MongoDB)"]
    SV --> ST["10. Private Storage Adapter"]
    M --> DB[("MongoDB")]
    ST --> FS[("Private File Storage")]
```

### Proposed Backend Module Layout (`backend/`)

| Directory | Contents |
|---|---|
| `app/main.py` | FastAPI app factory, CORS config, router registration, centralized exception handlers, health check. |
| `app/core/` | Environment settings (`pydantic-settings`), JWT helpers, password hashing, logging, custom exceptions. |
| `app/db/` | MongoDB client lifecycle, collection access helpers, index initialization script. |
| `app/api/v1/` | REST routers (`auth`, `buyers`, `transactions`, `documents`, `extraction`, `matching`, `discrepancies`, `checklist`, `timeline`, `copilot`, `exports`). |
| `app/schemas/` | Pydantic request/response models and strict LLM output schemas. |
| `app/services/` | Business orchestration services for each domain module + `audit_service`. |
| `app/processing/` | `pdf_parser.py` (`PyMuPDF`), `ocr_adapter.py` (`Tesseract`), `spreadsheet_parser.py` (`XLSX`/`CSV`), file validator & SHA-256 hasher. |
| `app/ai/` | Prompt templates, Groq/OpenRouter client wrapper, JSON parser & schema guard. |
| `app/validation/` | Pure Python deterministic matching rules, `Decimal` arithmetic checks, date chronology, duplicate checks. |
| `app/export/` | Evidence Pack PDF template & generator adapter. |
| `app/storage/` | Storage interface + local private filesystem implementation (swappable for S3-compatible storage). |
| `tests/` | `pytest` unit and integration tests covering auth, isolation, deterministic math, extraction schema validation, and edge cases. |
| `scripts/` | Utility scripts (e.g., seeding synthetic demo packs, creating MongoDB indexes). |

---

## 7. Backend Layer Responsibilities

| Layer | Responsibility | Must NOT Do |
|---|---|---|
| **API Routes** | Parse HTTP inputs, attach auth dependencies, call services, return HTTP status codes and Pydantic responses. | Contain raw MongoDB queries, LLM calls, or financial arithmetic. |
| **Schemas (Pydantic)** | Enforce input/output contracts, enum values, field types, and LLM JSON structure. | Swallow invalid data silently. |
| **Auth / Dependencies** | Decode/verify JWT, load active user, inject `organisation_id` context into route handlers. | Trust client-supplied `organisation_id`. |
| **Services** | Coordinate workflows, enforce business rules (`BR-001`–`BR-012`), write audit logs, update transaction statuses. | Bypass tenant filtering or overwrite immutable files. |
| **Document Processing** | Safely parse bytes into page-referenced text/rows and detect unreadable files. | Call LLMs directly or mutate records in MongoDB. |
| **AI Adapter** | Build minimal prompts, call Groq/OpenRouter with timeouts, validate returned JSON via Pydantic. | Access MongoDB, run financial math, or invent missing values. |
| **Validation Engine** | Execute pure, deterministic comparisons and `Decimal` calculations across transaction facts. | Perform network calls or depend on LLM responses at runtime. |
| **Repositories / DB** | Execute scoped MongoDB queries with explicit `organisation_id` filters and handle ObjectId conversions. | Expose records across tenants. |
| **Storage Adapter** | Read/write immutable file bytes under randomized keys in private storage. | Serve files publicly or allow path traversal. |

---

## 8. Authentication and Authorization Architecture

```mermaid
sequenceDiagram
    participant Client as React Frontend
    participant API as FastAPI Route
    participant Guard as Auth Dependency
    participant DB as MongoDB

    Client->>API: Request + Authorization: Bearer <JWT>
    API->>Guard: Verify token signature & expiry
    alt Invalid or expired JWT
        Guard-->>Client: 401 Unauthorized (EH-002)
    else Valid JWT
        Guard->>Guard: Extract user_id, organisation_id, role
        Guard->>DB: Optional active-user check
        Guard->>API: Inject CurrentUser context
        API->>DB: Query filtered by { _id: resource_id, organisation_id: ctx.org_id }
        alt Record missing or belongs to another org
            API-->>Client: 404 Not Found / 403 Forbidden (EH-010)
        else Authorized
            API-->>Client: 200 OK Scoped Payload
        end
    end
```

- **Password Security:** Salted slow hashing (`bcrypt` or `Argon2`) verified server-side only.
- **JWT Claims:** Minimal payload — `sub` (`user_id`), `org_id` (`organisation_id`), `role`, `iat`, `exp`. Never include sensitive PII or secrets.
- **Token Expiry:** Short-lived access tokens (e.g., 60 minutes configurable via `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` **[Proposed]**).
- **Logout Strategy:** MVP clears token on client; optional server-side token revocation list is deferred to P2.
- **Role Checks:** Both `owner` and `staff` can operate transaction workflows within their organisation; future user/settings management is restricted to `owner`.

---

## 9. Document Processing Architecture

```mermaid
flowchart TD
    A["1. File Upload (Multipart)"] --> B["2. File Validation\n(Extension, MIME/Magic Bytes, <= 10 MB)"]
    B -- "Invalid" --> X1["Reject 400/413 (EH-003 / EH-004)"]
    B -- "Valid" --> C["3. Secure Private Storage\n(SHA-256 Hash + Random Key)"]
    C --> D["4. File Type Detection"]
    D -->|PDF| E1["5a. PyMuPDF Text Extraction\n(Page-by-Page)"]
    D -->|JPG / JPEG / PNG| E2["5b. OCR Engine\n(Tesseract Adapter)"]
    D -->|XLSX / CSV| E3["5c. Python Tabular Parser\n(Deterministic Rows)"]
    E1 --> F{"Sufficient Embedded Text?"}
    F -- "No (Scanned PDF)" --> E2
    F -- "Yes" --> G["6. Structured Extraction\n(Groq / OpenRouter)"]
    E2 -- "OCR OK" --> G
    E2 -- "OCR Fail" --> X2["Mark ocr_failed / needs_review (EH-006)"]
    E3 --> G
    G --> H{"7. Pydantic Schema Valid?"}
    H -- "No" --> X3["Reject Payload; Flag needs_review (EH-008)"]
    H -- "Yes" --> I["8. Persist extracted_fields & payment_entries\n(With Provenance & Confidence)"]
    I --> J["9. Human Review & Deterministic Matching"]
```

### Failure Handling per Stage
1. **Validation Failure:** Rejected before writing to storage or creating broken MongoDB entries.
2. **Storage Failure:** Transaction aborted cleanly; HTTP 500 with correlation ID.
3. **Corrupt / Password-Protected PDF:** Caught inside `pdf_parser.py`; document saved with `processing_status: failed` and error code `EH-005`.
4. **OCR Failure / Blank Image:** Original image preserved; flagged `needs_review` (`EH-006`) — zero fabricated text.
5. **Spreadsheet Parse Error:** Flagged `failed` with clear malformed-table message.
6. **LLM Timeout / Rate Limit:** Document retains raw parsed text and is flagged `extraction_deferred` (`EH-007`) for one-click retry.
7. **Schema Mismatch:** Invalid JSON rejected by Pydantic (`EH-008`); logged safely without saving unvalidated fields.

---

## 10. AI Extraction Architecture

```mermaid
flowchart LR
    T["Sanitized Page-Tagged Text"] --> P["Prompt Builder\n(Strict JSON Schema + No-Hallucination Rules)"]
    P --> LLM["AI Adapter\n(Groq or OpenRouter)"]
    LLM --> R["Raw JSON Response"]
    R --> PV["Pydantic Schema Validator\n(Types, Nulls, Provenance Fields)"]
    PV -- "Invalid" --> ERR["Discard & Flag needs_review"]
    PV -- "Valid" --> NORM["Confidence & Null Tagger\n(< 0.75 -> needs_review)"]
    NORM --> SVC["Extraction Service\n(Writes to MongoDB via Repository)"]
```

- **Prompt Construction:** Text is tagged by page (e.g., `--- PAGE 1 ---`), unnecessary personal data is minimized, and system instructions forbid guessing missing values (must return `null`).
- **Schema Enforcement:** Provider JSON-mode is paired with strict **Pydantic** validation on the backend so missing fields stay `null` and unexpected types never enter MongoDB.
- **Confidence Handling:** Provider/model-estimated confidence (or heuristic presence indicators when a model omits probabilities) is stored strictly as a **review aid**, never as proof of accuracy. Values below `0.75` **[Proposed]** are automatically marked `needs_review`.
- **Re-Extraction Protection:** Re-running extraction never overwrites fields already marked `confirmed` or `corrected` by a human reviewer.
- **Communication Copilot:** Uses the same AI adapter with a separate drafting prompt grounded strictly in transaction summaries and Python-computed balances. Output is returned as an editable draft only — **never persisted as sent or dispatched externally**.
- **Strict Isolation:** The AI adapter has **no reference** to MongoDB collections or file-storage write methods.

---

## 11. Deterministic Validation Engine

Implemented as a pure Python package (`backend/app/validation/`) using `decimal.Decimal` (never binary floats) for all monetary checks.

| Check Module | Deterministic Rules | Output Flag |
|---|---|---|
| **PO vs. Invoice** | Compare buyer/seller names (normalized), GSTINs, PO reference number, line-item descriptions, quantities, unit prices, taxable value, tax amounts, and total. | `matching`, `missing`, `conflicting`, `uncertain` |
| **Invoice vs. Delivery Challan** | Compare party details, item descriptions, invoiced vs. delivered quantities, and PO/challan reference links. | `matching`, `missing`, `conflicting`, `uncertain` |
| **Invoice vs. Payment Proof** | Sum verified/linked payment entries using `Decimal`; compute `remaining_balance = invoice_total - total_paid`. | `paid`, `partial`, `overpaid`, `unmatched`, `missing` |
| **Arithmetic Checks** | Verify `quantity × unit_price == line_total` and `taxable_value + CGST + SGST + IGST == invoice_total` within configurable round-off tolerance (e.g., `± ₹1.00` **[Proposed]**). | `matching`, `conflicting` |
| **Date Chronology** | Validate logical order: `PO date ≤ Dispatch/Delivery date ≤ Invoice date` (exceptions flagged for review, never assumed wrong if advance billing applies). Flag missing dates explicitly. | `matching`, `conflicting`, `missing` |
| **Duplicate Detection** | Exact SHA-256 hash match across transaction/organisation documents (P0); composite identifier match on `seller_gstin + invoice_number + total_amount` (P1). | `duplicate` |
| **Confidence Gate** | Flag any critical field with `confidence_score < 0.75` **[Proposed]** or `value is None` as requiring human review. | `needs_review` |

**Key Guarantee:** Validation reads the **effective field value** (`override_value` if reviewed/corrected, otherwise `extracted_value`), keeping AI extraction and deterministic reconciliation cleanly decoupled.

---

## 12. Discrepancy Management Architecture

- Each failed, missing, duplicate, or low-confidence check produces or updates a record in `discrepancies`.
- Records store `type`, `severity`, `source_document_ids`, `compared_values`, `explanation`, and `status` (`open`, `under_review`, `resolved`, `dismissed`).
- **No Silent Resolution:** Re-running validation never auto-closes a discrepancy that a human has not explicitly resolved, and never discards prior human notes.
- Every status transition or field override calls `audit_service.record(...)` inside the same logical workflow step to create an immutable `audit_logs` entry.

---

## 13. Evidence Timeline Architecture

- The timeline is **derived deterministically** from effective extracted fields and payment entries tied to a transaction.
- Event types: `order`, `dispatch`, `delivery`, `invoice`, `due`, `acceptance`, `payment`.
- Dated events sort ascending by ISO date (`YYYY-MM-DD`); conflicting dates are flagged.
- Undated records are **never given invented dates** — they are grouped cleanly under an `undated_events` / `needs_review` list with source document references.

---

## 14. Communication Copilot Architecture

- Triggered explicitly by an authenticated user from the transaction workspace.
- Backend assembles a strictly scoped factual context object: buyer name, seller name, invoice number, due date, Python-computed `remaining_balance`, and open discrepancy explanations.
- AI adapter produces a concise, polite, editable text draft (`payment_follow_up` or `clarification`).
- No SMTP, SendGrid, SMS, or WhatsApp integration exists in the backend. The draft is strictly advisory until a human copies and sends it externally.

---

## 15. Evidence Pack Generation Architecture

- Implemented in `backend/app/export/` using a Python PDF library (ReportLab or WeasyPrint — **[Pending Final Selection]**).
- Compiles read-only snapshots of:
  1. Transaction & party summary (seller organisation + buyer).
  2. Invoice summary and Python-computed payment balance.
  3. Document index (filename, category, upload timestamp, page count, SHA-256 prefix/ID).
  4. Extracted fields table with provenance (`document`, `page`, `method`, `confidence`, `review_status`).
  5. Chronological evidence timeline (plus undated section).
  6. Discrepancy log with statuses and resolution notes.
  7. Standard informational disclaimer (not legal advice or guarantee of sufficiency).
- Export writes an `audit_logs` event (`evidence_pack_exported`) and never modifies or deletes original uploaded documents.

---

## 16. Database Integration

- **Driver:** Async `Motor` or sync `PyMongo` (**[Proposed]** — `PyMongo` is simple and sufficient for MVP; `Motor` fits FastAPI async routes well).
- **Schema Design:** Documented in full in [database-design.md](file:///c:/AIML/invoiceproof-ai/docs/technical/database-design.md).
- **Monetary Precision:** Stored as MongoDB `Decimal128` (or clearly serialized decimal strings in JSON APIs) to eliminate floating-point rounding drift.
- **Connection Management:** Initialized once on FastAPI lifespan startup and closed gracefully on shutdown.

---

## 17. File Storage Architecture

| Aspect | MVP Development / Demo | Future Production Path |
|---|---|---|
| **Storage Backend** | Private local directory outside public web root (`STORAGE_ROOT`) **[Proposed]** | Private S3-compatible object storage (e.g., R2 / S3 / Supabase Storage) **[Pending]** |
| **Key Format** | `{organisation_id}/{transaction_id}/{uuid4}{ext}` | Same logical prefix inside a private bucket |
| **Access Pattern** | Streamed strictly via FastAPI authenticated endpoint after checking JWT + `organisation_id` | Short-lived signed URLs or authenticated proxy stream |
| **Immutability** | Write-once on upload; never overwritten by overrides, re-extraction, or exports | Bucket object-write protection / versioning |

---

## 18. API Communication Architecture

- **Protocol:** REST over HTTPS (HTTP in local dev only), prefixed at `/api/v1/`.
- **Payload Formats:** `application/json` for standard CRUD/actions; `multipart/form-data` for file uploads; `application/pdf` / original MIME stream for secure downloads.
- **CORS:** Restricted explicitly via `CORS_ORIGINS` environment variable (no wildcard `*` with credentials in production).
- **Long-Running Tasks:** For MVP, single-document extraction may run synchronously (with clear loading state and timeouts) or via FastAPI `BackgroundTasks` polling `GET /documents/{id}/extraction-status` **[Proposed]**. Full contract documented in [api-design.md](file:///c:/AIML/invoiceproof-ai/docs/technical/api-design.md).

---

## 19. Security and Tenant Isolation

- **Defense-in-Depth Isolation:** `organisation_id` is derived exclusively from the verified JWT and enforced in every service and repository query.
- **Upload Safety:** Allowlisted extensions (`pdf`, `jpg`, `jpeg`, `png`, `xlsx`, `csv`), MIME/magic-byte check, max size (`10 MB` proposed), randomized storage filenames (prevents path traversal).
- **Secrets Handling:** `.env` gitignored; API keys and JWT signing keys never logged or returned in API responses.
- **Privacy Baseline:** Synthetic or redacted documents only during internship MVP; minimal text sent to external AI APIs.

---

## 20. Error Handling and Logging

- **Centralized FastAPI Exception Handlers:** Convert domain exceptions (`NotFoundError`, `ForbiddenError`, `ValidationError`, `FileValidationError`, `ExternalProviderError`) into a uniform JSON error envelope with `code`, `message`, and `request_id` — never leaking stack traces.
- **Structured Application Logging:** Python `logging` emitting UTC timestamp, level, `request_id`, `organisation_id` (when available), route, and error category. Sensitive document text, passwords, and JWTs are **never logged**.

---

## 21. Deployment Architecture

Simple, MVP-friendly deployment requiring zero Kubernetes or complex orchestration:

```mermaid
flowchart LR
    User["User Browser\n(HTTPS)"] --> FE["Static Frontend Hosting\n(e.g., Vercel / Netlify)"]
    FE -->|REST API over HTTPS| BE["FastAPI Backend Container / Web Service\n(e.g., Render / Railway / Fly.io)"]
    BE --> MDB[("MongoDB Atlas\n(Private Cluster)")]
    BE --> ST[("Private Persistent Volume\nor Object Storage")]
    BE --> AI["Groq / OpenRouter API\n(HTTPS)"]
```

- **Local Development:** Vite dev server (`frontend/`) + Uvicorn running FastAPI (`backend/`) + local or Atlas MongoDB + local private upload folder.
- **MVP Demo Deployment:** Managed static host for Vite build + single Python container/service for FastAPI (with Tesseract installed inside the container if using local OCR) + MongoDB Atlas.

---

## 22. Environment Configuration

All configuration is injected via environment variables (documented later in `.env.example`):

| Variable | Purpose | Confirmed / Proposed |
|---|---|---|
| `APP_ENV` | `development`, `staging`, or `production` | Confirmed |
| `MONGODB_URI` | MongoDB connection string | Confirmed |
| `MONGODB_DB_NAME` | Database name (e.g., `invoiceproof_ai`) | Confirmed |
| `JWT_SECRET_KEY` | Signing secret for JWT tokens | Confirmed |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | Token lifetime (proposed default: `60`) | Proposed |
| `CORS_ORIGINS` | Allowed frontend origin URLs | Confirmed |
| `AI_PROVIDER` | `groq` or `openrouter` | Confirmed |
| `AI_API_KEY` | External LLM API credential | Confirmed |
| `AI_MODEL` | Model identifier for extraction/drafting | Pending |
| `MAX_UPLOAD_SIZE_MB` | Maximum upload size (proposed default: `10`) | Proposed |
| `STORAGE_BACKEND` | `local` or `s3` | Pending |
| `STORAGE_ROOT` | Private directory path for local storage | Proposed |
| `OCR_ENGINE` | `tesseract` or external OCR adapter | Pending |
| `CONFIDENCE_REVIEW_THRESHOLD` | Low-confidence cutoff (proposed default: `0.75`) | Proposed |
| `ROUNDING_TOLERANCE_INR` | Deterministic arithmetic round-off tolerance (proposed: `1.00`) | Proposed |

---

## 23. Scalability and Future Improvements

When post-MVP demand justifies additional complexity, the modular boundaries allow incremental upgrades without rewriting core logic:
1. Move document extraction and OCR onto an asynchronous task queue (e.g., Celery/Redis or RQ) if batch uploads grow beyond MVP limits.
2. Migrate private local storage to S3-compatible object storage with lifecycle retention rules.
3. Add server-side refresh tokens and JWT revocation lists.
4. Expand deterministic validation rules and regional-language OCR adapters based on MSME feedback.

---

## 24. Architecture Decisions and Trade-offs

| Decision | Choice | Status | Trade-off / Rationale |
|---|---|---|---|
| **Backend Framework** | Python 3.11 + FastAPI + Pydantic | **Confirmed** | Better fit for PDF parsing, OCR, Pydantic schema enforcement, and deterministic Decimal math than Node.js/Express. |
| **System Topology** | Modular Monolith | **Confirmed** | Fastest and simplest to build, test, and debug in 14 days; avoids microservice networking overhead. |
| **Database** | MongoDB | **Confirmed** | Flexible document storage for varied extracted fields alongside strong tenant-scoped indexing. |
| **Financial Logic** | Pure Python `Decimal` | **Confirmed** | Guarantees repeatable, auditable calculations; eliminates LLM hallucination/rounding risk. |
| **AI Provider** | Groq or OpenRouter (Adapter) | **Pending Final Pick** | Adapter pattern keeps provider swappable while preserving strict Pydantic validation. |
| **OCR Engine** | Tesseract (Baseline) | **Pending Final Pick** | Zero API cost and local execution; lower accuracy on very poor phone photos compared to paid cloud OCR. |
| **File Storage** | Local Private FS (MVP) vs. Object Storage | **Pending Final Pick** | Local FS is fastest for sprint demo; private object storage is preferable for ephemeral cloud containers. |
| **PDF Library** | ReportLab vs. WeasyPrint | **Pending Final Pick** | ReportLab has fewer OS dependencies on Windows/containers; WeasyPrint offers easier HTML/CSS styling. |
| **Extraction Execution** | Sync for single file or FastAPI `BackgroundTasks` | **Proposed** | Keeps MVP simple without adding Redis/Celery while still exposing clear processing statuses. |

---

*End of System Architecture Design — InvoiceProof AI (v1.0 MVP Baseline).*
