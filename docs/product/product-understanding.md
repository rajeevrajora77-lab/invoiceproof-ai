# Product Understanding — InvoiceProof AI

> Populated from verified repository documentation ([README.md](../../README.md),
> [requirements.md](requirements.md), [user-workflow.md](user-workflow.md)) and the current
> implementation.

## 1. What InvoiceProof AI Is

**InvoiceProof AI** is a transaction evidence-management and document-verification platform for
Indian MSMEs (B2B suppliers, manufacturers, distributors, and service providers), built as an MVP
under Rajora AI.

It organizes transaction evidence across purchase orders, invoices, delivery challans, contracts,
acceptance records, and payment proofs so teams can prepare traceable dossiers **before** a payment
delay becomes a dispute.

## 2. What It Is Not

InvoiceProof AI explicitly does **not** replace accounting, billing, ERP, receivables, or official
dispute-resolution systems. The MVP excludes:

- Bank-account linking or bank API integrations
- GST portal scraping
- Aadhaar data collection
- Automatic legal notices, legal conclusions, or case filing
- Automatic outbound messages to buyers (every draft requires human review and approval)
- Lending marketplaces

## 3. Core Problem Statement

Suppliers often store purchase orders, invoices, delivery proofs, and payment confirmations across
separate tools and threads. When a payment is delayed or questioned, reconciling what was ordered,
delivered, invoiced, and paid—and tracing every number back to its source document and page—takes
significant manual effort.

## 4. Product Principles

1. **Source traceability**: Extracted fields retain `source_text`, `page_number`, `extraction_method`,
   `confidence_score`, `review_status`, and reviewer metadata.
2. **Deterministic verification**: Financial arithmetic, line-item pairing, cross-document matching,
   and payment balance calculation run in plain Python—never in an LLM.
3. **Human-in-the-loop control**: Users confirm or correct extracted values, resolve or dismiss
   discrepancies with notes, and review any generated drafts before use.
4. **Preserve originals & audit history**: Uploaded files are immutable and SHA-256 verified on
   every read/download. Actions are recorded in `audit_logs`.
5. **Privacy baseline**: Personal/sensitive values (emails, UPI IDs, phone, account, IFSC, PAN,
   Aadhaar numbers) are redacted before text is sent to external AI providers.

## 5. Primary Workflow (Implemented vs Pending)

| Stage | Status | Reference |
| --- | --- | --- |
| Auth & organisation tenant isolation | Implemented | `API-002`–`API-005` |
| Buyers, transactions & checklist | Implemented | `API-006`–`API-013` |
| Document upload & private storage | Implemented | `API-014`–`API-019` |
| AI extraction & PII redaction | Implemented | `API-020`–`API-022` |
| Confirm & Correct human review | Implemented | `API-023`–`API-024` |
| Matching & payment reconciliation | Implemented | `API-025`–`API-030` |
| Chronological Timeline API & UI | Implemented in Evidence Pack / REC-04 target | `API-031` |
| Communication Copilot drafts | Planned / REC-04 target | `API-032` |
| Evidence Pack PDF export | Implemented | `API-033`–`API-034` |

## 6. Deployment & Reverse-Proxy Note (REC-03)

The FastAPI backend enforces a strict body-size middleware (`backend/app/core/limits.py`):

- Requests containing a `Transfer-Encoding` header (such as chunked uploads) are rejected with
  `411 LENGTH_REQUIRED` (`"Send a Content-Length header."`).
- Non-numeric or oversized `Content-Length` headers exceeding
  `max_upload_bytes + 64 KiB` (`FORM_OVERHEAD_BYTES`) are rejected with `413 FILE_TOO_LARGE` before
  reading the request body.

**What could be verified locally**: Automated tests verify `411 LENGTH_REQUIRED` on chunked login
and document upload requests, and `413 FILE_TOO_LARGE` on oversized and malformed `Content-Length`
headers.  
**What could not be verified**: Behavior behind the actual production reverse proxy (e.g., whether
Nginx, Cloudflare, or a PaaS router buffers multipart uploads and forwards a `Content-Length` header
instead of `Transfer-Encoding: chunked`). Production proxy configuration must be tested during
deployment hardening to ensure it forwards `Content-Length` (or configures buffering) rather than
converting uploads to chunked transfer encoding.
