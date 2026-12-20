# REST API Design — InvoiceProof AI (FastAPI)

| Metadata | Value |
|---|---|
| **Product Name** | InvoiceProof AI |
| **Document Type** | REST API Specification |
| **Version** | 1.0 (MVP Baseline) |
| **Status** | Draft for Technical Review |
| **Backend Framework** | Python 3.11 + FastAPI + Pydantic v2 **[Confirmed]** |
| **Base Prefix** | `/api/v1` |
| **Primary Baseline** | [requirements.md](file:///c:/AIML/invoiceproof-ai/docs/product/requirements.md) · [architecture.md](file:///c:/AIML/invoiceproof-ai/docs/technical/architecture.md) · [database-design.md](file:///c:/AIML/invoiceproof-ai/docs/technical/database-design.md) |

> **API Principles:** All endpoints under `/api/v1` (except `/auth/register`, `/auth/login`, and `/health`) require a valid JWT bearer token. Every resource query is scoped automatically to the authenticated user's `organisation_id`. Monetary values serialize as fixed-scale decimal strings (e.g., `"240000.00"`) to preserve precision from MongoDB `Decimal128` / Python `Decimal`.

---

## 1. API Overview

This specification defines the HTTP REST API exposed by the **InvoiceProof AI** FastAPI backend and consumed by the React + Vite + Tailwind CSS frontend. It covers authentication, buyer and transaction management, secure document upload and retrieval, classification, extraction, human review, deterministic matching, discrepancies, evidence checklist, timeline, communication copilot drafts, and Evidence Pack PDF export.

---

## 2. API Design Principles

- Resource-oriented RESTful paths using plural nouns (`/buyers`, `/transactions`, `/documents`).
- Strict **Pydantic v2** request and response validation.
- Uniform JSON error envelope without stack traces, secrets, or internal storage paths.
- `multipart/form-data` exclusively for file uploads; `application/json` for standard payloads.
- Explicit separation of **triggering** processing, checking **status**, and retrieving **results**.
- Zero out-of-scope endpoints (no bank linking, GST scraping, auto-sending email/WhatsApp, accounting, or legal filing).

---

## 3. Base URL and Versioning

| Environment | Example Base URL |
|---|---|
| Local Development | `http://localhost:8000/api/v1` |
| Staging / MVP Demo | `https://<api-host>/api/v1` |

Version `v1` is carried in the URL prefix (`/api/v1`). Non-breaking additions stay inside `v1`; breaking contract changes require a future `/api/v2`.

---

## 4. Authentication Strategy

- **Scheme:** HTTP Bearer JWT (`Authorization: Bearer <access_token>`).
- **Signing:** HS256 (or RS256) signed with `JWT_SECRET_KEY` from environment variables.
- **Claims:** `sub` (`user_id`), `org_id` (`organisation_id`), `role`, `iat`, `exp`.
- **Token Lifetime:** Proposed default `60 minutes` (`JWT_ACCESS_TOKEN_EXPIRE_MINUTES`).
- **Logout:** Stateless client token discard for MVP; optional server-side revocation list is P2.

---

## 5. Common Headers

| Header | Required | Example | Purpose |
|---|---|---|---|
| `Authorization` | Protected routes | `Bearer eyJhbGciOi...` | JWT authentication & tenant scope |
| `Content-Type` | JSON requests | `application/json` | Request payload format |
| `Content-Type` | Uploads | `multipart/form-data` | Binary document upload |
| `Accept` | Optional | `application/json` | Expected response format |

---

## 6. Request and Response Conventions

- Field naming: `snake_case` matching MongoDB schemas and Pydantic models.
- IDs: MongoDB ObjectIds serialized as 24-char hex strings (`id`).
- Timestamps: ISO-8601 UTC strings ending in `Z` (e.g., `"2026-12-20T10:05:00Z"`).
- Dates (document/event): ISO calendar date strings (`"YYYY-MM-DD"`) or `null` when missing.
- Monetary values: Decimal strings (`"240000.00"`), never floating-point JSON numbers.
- Missing values: Explicitly `null` — never fabricated placeholders.

---

## 7. Error Response Standard

All non-2xx responses use a consistent error envelope:

```json
{
  "error": {
    "code": "INVALID_FILE_TYPE",
    "message": "Unsupported file type. Allowed formats: PDF, JPG, JPEG, PNG, XLSX, CSV.",
    "details": {
      "received_extension": ".exe"
    },
    "request_id": "req_9f82a1c4"
  }
}
```

### Standard HTTP Status Codes
| Code | Usage |
|---|---|
| `200 OK` | Successful fetch, update, or synchronous action |
| `201 Created` | Resource created (`register`, `buyer`, `transaction`, `document` upload) |
| `202 Accepted` | Background processing triggered (e.g., extraction job queued) |
| `400 Bad Request` | Business rule error, invalid state, unsupported file type |
| `401 Unauthorized` | Invalid credentials, missing/expired/invalid JWT (`EH-001`, `EH-002`) |
| `403 Forbidden` | Authenticated but lacking role permission |
| `404 Not Found` | Resource missing or belongs to another organisation (`EH-010`, `EH-012`) |
| `409 Conflict` | Duplicate email or unique-constraint collision |
| `413 Payload Too Large` | File exceeds `MAX_UPLOAD_SIZE_MB` (`EH-004`) |
| `422 Unprocessable Entity` | Pydantic request validation failure |
| `502 Bad Gateway` | External AI/OCR provider unavailable (`EH-007`) |
| `500 Internal Server Error` | Unexpected server/database/export failure (`EH-009`, `EH-011`) |

---

## 8. API Endpoint Catalogue

| ID | Method | Path (`/api/v1/...`) | Auth | Summary | FR Refs |
|---|---|---|---|---|---|
| `API-001` | `GET` | `/health` | Public | Service health check | `NFR-024` |
| `API-002` | `POST` | `/auth/register` | Public | Register owner & create organisation | `FR-001`, `FR-003` |
| `API-003` | `POST` | `/auth/login` | Public | Authenticate & issue JWT | `FR-002`, `FR-003` |
| `API-004` | `GET` | `/auth/me` | JWT | Get current user & organisation | `FR-005`, `FR-006` |
| `API-005` | `POST` | `/auth/logout` | JWT | Client logout acknowledgement | `FR-004` |
| `API-006` | `POST` | `/buyers` | JWT | Create buyer | `FR-007`, `FR-011` |
| `API-007` | `GET` | `/buyers` | JWT | List / search buyers | `FR-008` |
| `API-008` | `GET` | `/buyers/{buyer_id}` | JWT | Get buyer details | `FR-008` |
| `API-009` | `PATCH` | `/buyers/{buyer_id}` | JWT | Update buyer details | `FR-009` |
| `API-010` | `POST` | `/transactions` | JWT | Create transaction workspace | `FR-012`–`FR-015` |
| `API-011` | `GET` | `/transactions` | JWT | List / filter transactions | `FR-016`, `FR-018` |
| `API-012` | `GET` | `/transactions/{transaction_id}` | JWT | Get transaction summary details | `FR-016`, `FR-018` |
| `API-013` | `PATCH` | `/transactions/{transaction_id}` | JWT | Update permitted transaction metadata | `FR-017` |
| `API-014` | `POST` | `/transactions/{transaction_id}/archive` | JWT | Archive transaction | `FR-017`, `FR-018` |
| `API-015` | `POST` | `/transactions/{transaction_id}/documents` | JWT | Upload document (`multipart/form-data`) | `FR-019`–`FR-023`, `FR-026` |
| `API-016` | `GET` | `/transactions/{transaction_id}/documents` | JWT | List documents in transaction | `FR-023`, `FR-024` |
| `API-017` | `GET` | `/documents/{document_id}` | JWT | Get document metadata | `FR-023`, `FR-024` |
| `API-018` | `GET` | `/documents/{document_id}/download` | JWT | Securely preview/download original bytes | `FR-024`–`FR-026` |
| `API-019` | `PATCH` | `/documents/{document_id}/classification` | JWT | Override document category | `FR-022` |
| `API-020` | `POST` | `/documents/{document_id}/extract` | JWT | Trigger extraction / retry failed processing | `FR-027`–`FR-033` |
| `API-021` | `GET` | `/documents/{document_id}/extraction-status` | JWT | Get processing/extraction status | `FR-027`, `FR-028` |
| `API-022` | `GET` | `/documents/{document_id}/extracted-fields` | JWT | Get extracted fields with provenance | `FR-030`, `FR-031`, `FR-033` |
| `API-023` | `POST` | `/extracted-fields/{field_id}/confirm` | JWT | Confirm extracted field value | `FR-031`, `FR-048` |
| `API-024` | `PATCH` | `/extracted-fields/{field_id}/correct` | JWT | Override extracted field (audited) | `FR-031`, `FR-048` |
| `API-025` | `POST` | `/transactions/{transaction_id}/match` | JWT | Trigger deterministic matching & validation | `FR-034`–`FR-041` |
| `API-026` | `GET` | `/transactions/{transaction_id}/validation-summary` | JWT | Get matching summary & computed balances | `FR-036`, `FR-038`, `FR-039` |
| `API-027` | `GET` | `/transactions/{transaction_id}/discrepancies` | JWT | List transaction discrepancies | `FR-042`–`FR-045` |
| `API-028` | `GET` | `/discrepancies/{discrepancy_id}` | JWT | Get discrepancy details | `FR-043`–`FR-045` |
| `API-029` | `PATCH` | `/discrepancies/{discrepancy_id}` | JWT | Update status / resolve with note (audited) | `FR-046`–`FR-048` |
| `API-030` | `GET` | `/transactions/{transaction_id}/checklist` | JWT | Get evidence checklist | `FR-049`–`FR-052` |
| `API-031` | `GET` | `/transactions/{transaction_id}/timeline` | JWT | Get chronological timeline + undated list | `FR-053`–`FR-056` |
| `API-032` | `POST` | `/transactions/{transaction_id}/copilot/draft` | JWT | Generate editable follow-up/clarification draft | `FR-057`–`FR-060` |
| `API-033` | `POST` | `/transactions/{transaction_id}/evidence-pack` | JWT | Generate PDF Evidence Pack | `FR-061`–`FR-064` |
| `API-034` | `GET` | `/transactions/{transaction_id}/evidence-pack/download` | JWT | Download latest generated PDF securely | `FR-061`, `FR-063`, `FR-064` |

*(Optional P1 convenience: `POST /transactions/{transaction_id}/checklist/re-evaluate` triggers checklist refresh explicitly without re-running full matching; already refreshed automatically by `API-019` and `API-025`.)*

---

## 9. Detailed Endpoint Specifications

### 9.1 Authentication (`API-002` to `API-005`)

#### `API-002` — Register Organisation Owner
- **Method / URL:** `POST /api/v1/auth/register` · **Auth:** Public · **FRs:** `FR-001`, `FR-003`
- **Request Body:**
  ```json
  {
    "full_name": "Aarav Sharma",
    "email": "aarav@acmecomponents.example",
    "password": "StrongPassword!123",
    "organisation_name": "Acme Components Pvt Ltd"
  }
  ```
- **201 Response:**
  ```json
  {
    "access_token": "<jwt>",
    "token_type": "bearer",
    "user": {
      "id": "676500000000000000000010",
      "full_name": "Aarav Sharma",
      "email": "aarav@acmecomponents.example",
      "role": "owner",
      "organisation_id": "676500000000000000000001"
    },
    "organisation": {
      "id": "676500000000000000000001",
      "name": "Acme Components Pvt Ltd"
    }
  }
  ```
- **Errors:** `409 EMAIL_ALREADY_EXISTS`, `422 VALIDATION_ERROR`.

#### `API-003` — Login
- **Method / URL:** `POST /api/v1/auth/login` · **Auth:** Public · **FRs:** `FR-002`, `FR-003`
- **Request Body:** `{ "email": "aarav@acmecomponents.example", "password": "StrongPassword!123" }`
- **200 Response:** Same token + `user` + `organisation` envelope as `API-002`.
- **Errors:** `401 INVALID_CREDENTIALS` (`EH-001`).

#### `API-004` — Get Current User
- **Method / URL:** `GET /api/v1/auth/me` · **Auth:** JWT · **FRs:** `FR-005`, `FR-006`
- **200 Response:** Current `user` and `organisation` summary (never includes `password_hash`).
- **Errors:** `401 TOKEN_INVALID_OR_EXPIRED` (`EH-002`).

#### `API-005` — Logout
- **Method / URL:** `POST /api/v1/auth/logout` · **Auth:** JWT · **FRs:** `FR-004`
- **200 Response:** `{ "message": "Logged out. Discard access token on client." }`
- **Errors:** `401 TOKEN_INVALID_OR_EXPIRED`.

---

### 9.2 Buyers (`API-006` to `API-009`)

#### `API-006` — Create Buyer
- **Method / URL:** `POST /api/v1/buyers` · **Auth:** JWT · **FRs:** `FR-007`, `FR-011`
- **Request Body:**
  ```json
  {
    "name": "ABC Industries",
    "gstin": "27AABCA1234F1Z5",
    "billing_address": "Plot 14, MIDC Industrial Area, Pune",
    "contact_person": "Priya Nair",
    "contact_email": "accounts@abcindustries.example",
    "contact_phone": "+91-9000000001"
  }
  ```
- **201 Response:** Created buyer object including `id`, `organisation_id`, `created_at`, `updated_at`.
- **Errors:** `401`, `422`.

#### `API-007` — List / Search Buyers
- **Method / URL:** `GET /api/v1/buyers?search=ABC&page=1&limit=20` · **Auth:** JWT · **FRs:** `FR-008`
- **200 Response:** `{ "items": [ ... ], "page": 1, "limit": 20, "total": 1 }`.
- **Errors:** `401`.

#### `API-008` — Get Buyer Details
- **Method / URL:** `GET /api/v1/buyers/{buyer_id}` · **Auth:** JWT · **FRs:** `FR-008`
- **Path Params:** `buyer_id` (ObjectId string).
- **200 Response:** Buyer object. **Errors:** `401`, `404 BUYER_NOT_FOUND` (including cross-org access).

#### `API-009` — Update Buyer
- **Method / URL:** `PATCH /api/v1/buyers/{buyer_id}` · **Auth:** JWT · **FRs:** `FR-009`
- **Request Body:** Partial subset of buyer fields (`name`, `gstin`, `billing_address`, `contact_*`, `notes`).
- **200 Response:** Updated buyer object. **Errors:** `401`, `404`, `422`.

---

### 9.3 Transactions (`API-010` to `API-014`)

#### `API-010` — Create Transaction
- **Method / URL:** `POST /api/v1/transactions` · **Auth:** JWT · **FRs:** `FR-012`–`FR-015`
- **Request Body:**
  ```json
  {
    "buyer_id": "676500000000000000000050",
    "invoice_reference": "INV-104",
    "transaction_type": "goods_supply",
    "currency": "INR",
    "expected_amount": "240000.00",
    "notes": "Synthetic demo transaction"
  }
  ```
- **201 Response:** Created transaction (`status: "draft"`) with initialized checklist reference.
- **Errors:** `401`, `404 BUYER_NOT_FOUND` (`EH-012`), `422`.

#### `API-011` — List Transactions
- **Method / URL:** `GET /api/v1/transactions?status=discrepancies_open&buyer_id=...&search=INV-104&page=1&limit=20` · **Auth:** JWT · **FRs:** `FR-016`, `FR-018`
- **200 Response:** Paginated list of tenant transactions with summary counts (`document_count`, `open_discrepancies`).

#### `API-012` — Get Transaction Details
- **Method / URL:** `GET /api/v1/transactions/{transaction_id}` · **Auth:** JWT · **FRs:** `FR-016`, `FR-018`
- **200 Response:** Full summary including buyer info, `status`, deterministic totals (`summary_invoice_total`, `summary_total_paid`, `summary_balance_due`), document count, and open discrepancy count.
- **Errors:** `401`, `404 TRANSACTION_NOT_FOUND`.

#### `API-013` — Update Transaction Metadata
- **Method / URL:** `PATCH /api/v1/transactions/{transaction_id}` · **Auth:** JWT · **FRs:** `FR-017`
- **Request Body:** Permitted metadata (`invoice_reference`, `transaction_type`, `expected_amount`, `notes`).
- **200 Response:** Updated transaction object. **Errors:** `401`, `404`, `422`.

#### `API-014` — Archive Transaction
- **Method / URL:** `POST /api/v1/transactions/{transaction_id}/archive` · **Auth:** JWT · **FRs:** `FR-017`, `FR-018`
- **200 Response:** `{ "id": "...", "status": "archived", "updated_at": "..." }`. (Retains all evidence intact; audited.)
- **Errors:** `401`, `404`.

---

### 9.4 File Upload & Document APIs (`API-015` to `API-019`)

#### `API-015` — Upload Document
- **Method / URL:** `POST /api/v1/transactions/{transaction_id}/documents` · **Auth:** JWT · **FRs:** `FR-019`–`FR-023`, `FR-026`
- **Content-Type:** `multipart/form-data`
- **Form Fields:**
  - `file` (binary, required) — `.pdf`, `.jpg`, `.jpeg`, `.png`, `.xlsx`, `.csv` (`<= 10 MB` proposed)
  - `category` (string, optional) — default `other` (or user hint e.g. `invoice`)
- **Example `curl` Request:**
  ```bash
  curl -X POST "http://localhost:8000/api/v1/transactions/676500000000000000000104/documents" \
    -H "Authorization: Bearer <jwt>" \
    -F "file=@INV-104.pdf" \
    -F "category=invoice"
  ```
- **201 Response:**
  ```json
  {
    "id": "676500000000000000000201",
    "transaction_id": "676500000000000000000104",
    "original_filename": "INV-104.pdf",
    "mime_type": "application/pdf",
    "file_size_bytes": 184220,
    "sha256_hash": "9c2e8f...b41a",
    "category": "invoice",
    "category_source": "manual",
    "page_count": 2,
    "processing_status": "uploaded",
    "duplicate_detected": false,
    "uploaded_at": "2026-12-20T09:20:00Z"
  }
  ```
- **Errors:** `400 INVALID_FILE_TYPE` (`EH-003`), `413 FILE_TOO_LARGE` (`EH-004`), `404 TRANSACTION_NOT_FOUND` (`EH-012`), `401`. *(Never returns `storage_key` or server filesystem path.)*

#### `API-016` — List Transaction Documents
- **Method / URL:** `GET /api/v1/transactions/{transaction_id}/documents` · **Auth:** JWT · **FRs:** `FR-023`, `FR-024`
- **200 Response:** List of document metadata records for the transaction.

#### `API-017` — Get Document Metadata
- **Method / URL:** `GET /api/v1/documents/{document_id}` · **Auth:** JWT · **FRs:** `FR-023`, `FR-024`
- **200 Response:** Single document metadata object. **Errors:** `401`, `404`.

#### `API-018` — Secure Preview / Download Document
- **Method / URL:** `GET /api/v1/documents/{document_id}/download?disposition=inline` · **Auth:** JWT · **FRs:** `FR-024`–`FR-026`
- **Query Params:** `disposition` (`inline` or `attachment`, default `attachment`).
- **200 Response:** Raw immutable file bytes with verified `Content-Type` and `Content-Disposition`.
- **Errors:** `401`, `404 DOCUMENT_NOT_FOUND` (`EH-010`).

#### `API-019` — Update Document Classification
- **Method / URL:** `PATCH /api/v1/documents/{document_id}/classification` · **Auth:** JWT · **FRs:** `FR-022`
- **Request Body:** `{ "category": "delivery_challan" }`
- **200 Response:** Updated document metadata with `category_source: "manual"`. Writes audit log and refreshes checklist.
- **Errors:** `401`, `404`, `422`.

---

### 9.5 Document Extraction APIs (`API-020` to `API-024`)

> **MVP Processing Strategy:** `API-020` supports synchronous execution for small single digital PDFs or lightweight FastAPI `BackgroundTasks` returning `202 Accepted` for OCR/multi-page files **[Proposed]**. Either way, clients poll `API-021` for status and fetch structured results from `API-022`.

#### `API-020` — Trigger Extraction / Retry Processing
- **Method / URL:** `POST /api/v1/documents/{document_id}/extract` · **Auth:** JWT · **FRs:** `FR-027`–`FR-033`
- **Request Body (optional):** `{ "force_reextract": false }` (never overwrites `confirmed`/`corrected` fields).
- **202 Response:**
  ```json
  {
    "document_id": "676500000000000000000201",
    "processing_status": "processing",
    "message": "Document extraction started."
  }
  ```
- **Errors:** `401`, `404`, `502 AI_PROVIDER_UNAVAILABLE` (`EH-007`, when run synchronously).

#### `API-021` — Get Extraction Status
- **Method / URL:** `GET /api/v1/documents/{document_id}/extraction-status` · **Auth:** JWT · **FRs:** `FR-027`, `FR-028`
- **200 Response:**
  ```json
  {
    "document_id": "676500000000000000000201",
    "processing_status": "completed",
    "processing_error": null,
    "processed_at": "2026-12-20T09:30:12Z"
  }
  ```
  Possible `processing_status`: `uploaded`, `processing`, `completed`, `needs_review`, `extraction_deferred`, `ocr_failed`, `failed`.

#### `API-022` — Get Extracted Fields
- **Method / URL:** `GET /api/v1/documents/{document_id}/extracted-fields` · **Auth:** JWT · **FRs:** `FR-030`, `FR-031`, `FR-033`
- **200 Response:**
  ```json
  {
    "document_id": "676500000000000000000201",
    "items": [
      {
        "id": "676500000000000000000301",
        "field_name": "total_amount",
        "extracted_value": "240000.00",
        "override_value": null,
        "effective_value": "240000.00",
        "value_type": "decimal",
        "page_number": 1,
        "extraction_method": "llm_structured",
        "confidence_score": 0.96,
        "review_status": "unverified"
      },
      {
        "id": "676500000000000000000302",
        "field_name": "due_date",
        "extracted_value": null,
        "override_value": null,
        "effective_value": null,
        "value_type": "date",
        "page_number": null,
        "extraction_method": "llm_structured",
        "confidence_score": null,
        "review_status": "needs_review"
      }
    ]
  }
  ```

#### `API-023` — Confirm Extracted Field
- **Method / URL:** `POST /api/v1/extracted-fields/{field_id}/confirm` · **Auth:** JWT · **FRs:** `FR-031`, `FR-048`
- **200 Response:** Updated field with `review_status: "confirmed"`, `reviewed_by`, `reviewed_at` (audit log appended).
- **Errors:** `401`, `404`.

#### `API-024` — Correct / Override Extracted Field
- **Method / URL:** `PATCH /api/v1/extracted-fields/{field_id}/correct` · **Auth:** JWT · **FRs:** `FR-031`, `FR-048`
- **Request Body:** `{ "override_value": "240000.00", "note": "Verified on page 1 total box." }`
- **200 Response:** Updated field retaining `extracted_value` and setting `override_value`, `review_status: "corrected"` (audit log appended).
- **Errors:** `401`, `404`, `422`.

---

### 9.6 Matching and Validation APIs (`API-025` to `API-026`)

#### `API-025` — Trigger Deterministic Matching & Validation
- **Method / URL:** `POST /api/v1/transactions/{transaction_id}/match` · **Auth:** JWT · **FRs:** `FR-034`–`FR-041`
- **200 Response:**
  ```json
  {
    "transaction_id": "676500000000000000000104",
    "transaction_status": "discrepancies_open",
    "checks_executed": 12,
    "discrepancies_open": 2,
    "summary_invoice_total": "240000.00",
    "summary_total_paid": "100000.00",
    "summary_balance_due": "140000.00",
    "matched_at": "2026-12-20T10:10:00Z"
  }
  ```
- **Errors:** `401`, `404`.

#### `API-026` — Get Validation Summary
- **Method / URL:** `GET /api/v1/transactions/{transaction_id}/validation-summary` · **Auth:** JWT · **FRs:** `FR-036`, `FR-038`, `FR-039`
- **200 Response:** Latest deterministic check counts (`matching`, `missing`, `conflicting`, `duplicate`, `uncertain`) and Python-computed balance summary.

---

### 9.7 Discrepancy Management APIs (`API-027` to `API-029`)

#### `API-027` — List Transaction Discrepancies
- **Method / URL:** `GET /api/v1/transactions/{transaction_id}/discrepancies?status=open&severity=high` · **Auth:** JWT · **FRs:** `FR-042`–`FR-045`
- **200 Response:** List of discrepancy objects including `rule_code`, `discrepancy_type`, `severity`, `source_document_ids`, `compared_values`, `explanation`, `status`.

#### `API-028` — Get Discrepancy Details
- **Method / URL:** `GET /api/v1/discrepancies/{discrepancy_id}` · **Auth:** JWT · **FRs:** `FR-043`–`FR-045`
- **200 Response:** Single discrepancy record with compared values and resolution metadata.

#### `API-029` — Update Discrepancy Status / Resolve With Note
- **Method / URL:** `PATCH /api/v1/discrepancies/{discrepancy_id}` · **Auth:** JWT · **FRs:** `FR-046`–`FR-048`
- **Request Body:** `{ "status": "resolved", "resolution_note": "Confirmed extra 20 units were revised via addendum email." }`
- **200 Response:** Updated discrepancy record (appends `audit_logs` entry and updates transaction/checklist status).
- **Errors:** `401`, `404`, `422`.

---

### 9.8 Evidence Checklist API (`API-030`)

#### `API-030` — Get Evidence Checklist
- **Method / URL:** `GET /api/v1/transactions/{transaction_id}/checklist` · **Auth:** JWT · **FRs:** `FR-049`–`FR-052`
- **200 Response:**
  ```json
  {
    "transaction_id": "676500000000000000000104",
    "transaction_type": "goods_supply",
    "items": [
      { "category": "purchase_order", "required": true, "state": "mismatch", "document_ids": ["676500000000000000000200"], "discrepancy_ids": ["676500000000000000000401"] },
      { "category": "invoice", "required": true, "state": "available", "document_ids": ["676500000000000000000201"], "discrepancy_ids": [] },
      { "category": "delivery_challan", "required": true, "state": "missing", "document_ids": [], "discrepancy_ids": [] },
      { "category": "payment_proof", "required": false, "state": "needs_review", "document_ids": ["676500000000000000000203"], "discrepancy_ids": [] }
    ],
    "disclaimer": "Checklist completeness reflects organisational readiness only and is not a guarantee of legal sufficiency or dispute outcome.",
    "last_evaluated_at": "2026-12-20T10:10:00Z"
  }
  ```

---

### 9.9 Timeline API (`API-031`)

#### `API-031` — Get Transaction Timeline
- **Method / URL:** `GET /api/v1/transactions/{transaction_id}/timeline` · **Auth:** JWT · **FRs:** `FR-053`–`FR-056`
- **200 Response:**
  ```json
  {
    "transaction_id": "676500000000000000000104",
    "events": [
      {
        "event_type": "order",
        "event_date": "2026-11-10",
        "date_status": "verified",
        "description": "Purchase Order PO-55 issued",
        "source_document_id": "676500000000000000000200",
        "page_number": 1
      },
      {
        "event_type": "invoice",
        "event_date": "2026-11-18",
        "date_status": "verified",
        "description": "Invoice INV-104 issued for INR 240000.00",
        "source_document_id": "676500000000000000000201",
        "page_number": 1
      }
    ],
    "undated_events": [
      {
        "event_type": "delivery",
        "event_date": null,
        "date_status": "missing",
        "description": "Delivery date not found in uploaded records",
        "source_document_id": null,
        "page_number": null
      }
    ]
  }
  ```

---

### 9.10 Communication Copilot API (`API-032`)

#### `API-032` — Generate Message Draft
- **Method / URL:** `POST /api/v1/transactions/{transaction_id}/copilot/draft` · **Auth:** JWT · **FRs:** `FR-057`–`FR-060`
- **Request Body:** `{ "draft_type": "clarification", "tone": "polite", "focus_note": "Ask buyer to confirm revised quantity of 120 units." }` (`draft_type` ∈ `payment_follow_up`, `clarification`).
- **200 Response:**
  ```json
  {
    "draft_type": "clarification",
    "subject": "Clarification Required: Invoice INV-104 / PO-55",
    "body": "Hello ABC Industries team,\n\nWhile reviewing Invoice INV-104...",
    "requires_human_approval": true,
    "auto_sent": false,
    "notice": "Draft only. Review carefully before copying and sending externally."
  }
  ```
- **Errors:** `401`, `404`, `502 AI_PROVIDER_UNAVAILABLE` (`EH-007`).

---

### 9.11 Evidence Pack Export APIs (`API-033` to `API-034`)

#### `API-033` — Generate Evidence Pack PDF
- **Method / URL:** `POST /api/v1/transactions/{transaction_id}/evidence-pack` · **Auth:** JWT · **FRs:** `FR-061`–`FR-064`
- **200 Response:**
  ```json
  {
    "transaction_id": "676500000000000000000104",
    "filename": "evidence-pack-INV-104.pdf",
    "generated_at": "2026-12-20T10:30:00Z",
    "download_url": "/api/v1/transactions/676500000000000000000104/evidence-pack/download"
  }
  ```
- **Side Effect:** Appends `evidence_pack_exported` to `audit_logs`. Original uploaded files remain untouched.
- **Errors:** `401`, `404`, `500 EXPORT_FAILED` (`EH-011`).

#### `API-034` — Download Generated Evidence Pack PDF
- **Method / URL:** `GET /api/v1/transactions/{transaction_id}/evidence-pack/download` · **Auth:** JWT · **FRs:** `FR-061`, `FR-063`, `FR-064`
- **200 Response:** Binary `application/pdf` stream with `Content-Disposition: attachment; filename="evidence-pack-INV-104.pdf"`.
- **Errors:** `401`, `404`.

---

## 10. Security and Tenant Isolation

- FastAPI dependency `get_current_user` verifies JWT signature, expiration, and active user status.
- Every database query filters by `organisation_id` extracted from the verified token — **never** from path, query, or body parameters.
- Cross-organisation resource IDs return `404 Not Found` consistently so resource existence is not leaked.
- Uploaded files are validated by extension, MIME/magic-byte check, and size limit (`10 MB` proposed) and served strictly through `API-018` after auth checks.
- No raw filesystem paths, bucket keys, API keys, or password hashes are ever included in responses.

---

## 11. Pagination and Filtering

List endpoints (`API-007`, `API-011`, `API-027`) accept:
- `page` (int, default `1`, min `1`)
- `limit` (int, default `20`, max `100`)
- Endpoint-specific filters (`search`, `status`, `buyer_id`, `severity`)

Responses return `{ "items": [...], "page": 1, "limit": 20, "total": N }`.

---

## 12. API Documentation and Testing

- **Interactive Docs (FastAPI Built-In):** Swagger UI at `/docs` and ReDoc at `/redoc` generated automatically from Pydantic v2 models and router metadata (can be restricted/disabled in production if desired).
- **OpenAPI Schema:** Exposed at `/openapi.json` for frontend type alignment and QA verification.
- **Automated Testing:** `pytest` with FastAPI `TestClient` / `httpx.AsyncClient` covering all 15+ functional test scenarios: auth failure, cross-org isolation, invalid/oversized uploads, corrupt PDF, missing data, low-confidence flags, deterministic math mismatches, audited overrides, and PDF export.

---

*End of REST API Design — InvoiceProof AI (v1.0 MVP Baseline).*
