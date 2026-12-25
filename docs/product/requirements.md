# Software Requirements Specification (SRS) — InvoiceProof AI

| Metadata | Value |
|---|---|
| **Product Name** | InvoiceProof AI |
| **Document Type** | Software Requirements Specification (SRS) |
| **Version** | 1.0 (MVP Baseline) |
| **Status** | Draft for Technical Design & Mentor Review |
| **Product Owner** | Rajora AI |
| **Target Users** | Indian MSMEs (B2B Suppliers, Manufacturers, Distributors, Service Providers) |
| **Approved Backend Stack** | Python 3.11 + FastAPI + Pydantic + JWT + MongoDB |
| **Target Delivery Window** | 14-Day Internship MVP Sprint |

> **Status Legend:** Requirements marked **[Confirmed]** reflect explicitly approved decisions from the project brief or mentor direction. Items marked **[Proposed]** represent recommended targets, thresholds, or implementation options pending final confirmation.

---

## 1. Introduction

### 1.1 Purpose of This Document
This Software Requirements Specification (SRS) defines the functional, non-functional, data, integration, error-handling, and acceptance requirements for the Minimum Viable Product (MVP) of **InvoiceProof AI**. It serves as the authoritative baseline connecting product goals to subsequent user-workflow, architecture, database, API, and test design documents.

This document intentionally excludes source code, MongoDB collection schemas, and REST API endpoint contracts. Those deliverables belong in `docs/technical/database-design.md`, `docs/technical/api-design.md`, and `docs/technical/architecture.md`.

### 1.2 Product Overview
**InvoiceProof AI** is an AI-powered transaction evidence intelligence platform built for Indian Micro, Small, and Medium Enterprises (MSMEs). It enables B2B suppliers, manufacturers, distributors, and service providers to collect, organize, extract, cross-check, and review the supporting documents tied to each commercial transaction within a single structured workspace.

InvoiceProof AI is **not** an accounting application, invoice-generation system, payment-reminder tool, banking integration platform, or legal dispute-filing portal. It complements existing business systems by focusing exclusively on the **pre-dispute evidence coordination and verification layer**.

### 1.3 Problem Statement
In Indian B2B trade, transaction proof is routinely fragmented across Purchase Orders (POs), tax invoices, delivery challans, contracts, acceptance notes, payment proofs, email threads, and messaging apps. When a payment is delayed or a buyer questions an invoice, MSME teams must manually gather and reconcile scattered files to verify:
- What was ordered, delivered, invoiced, and paid.
- Which supporting documents are present or missing.
- Where extracted values (quantities, PO numbers, dates, taxes, totals) conflict across documents.
- Which extracted figures lack certainty and require human verification.
- Where each fact originated inside a source document and page.

Without a structured evidence record, resolving discrepancies or preparing materials for internal review or professional consultation is slow, error-prone, and opaque.

### 1.4 Business Objective
> **"Turn scattered transaction documents into a structured, verifiable invoice evidence file before a payment delay becomes a dispute."**

The MVP aims to validate whether a guided, traceable, human-in-the-loop evidence workflow helps MSMEs reduce preparation effort, surface inconsistencies early, and export clear, chronological evidence packs while keeping human reviewers in full control of decisions and external communication.

### 1.5 Intended Audience

| Audience | How They Use This Document |
|---|---|
| **Product Owner / Mentor (Rajora AI)** | Validates MVP scope, business rules, prioritisation, and acceptance gates. |
| **Product / Business Analyst** | Ensures alignment with MSME workflows and derives user-workflow documentation. |
| **Backend & AI Engineers** | Designs FastAPI services, extraction pipelines, deterministic validation logic, and MongoDB models. |
| **Frontend Engineers** | Builds responsive React.js screens for upload, extraction review, discrepancy triage, and export. |
| **QA / Test Engineers** | Creates functional, negative, security, and extraction-accuracy test cases from requirement IDs. |
| **Security & Privacy Reviewers** | Verifies tenant isolation, file safety, data minimization, and synthetic-data compliance. |

### 1.6 Definitions and Terminology

| Term | Definition |
|---|---|
| **MSME** | Micro, Small, and Medium Enterprise in India, as defined under applicable Indian classification guidelines. For this product, the primary focus is B2B suppliers, manufacturers, distributors, and service providers. |
| **B2B** | Business-to-Business commercial transactions conducted between organisations rather than individual retail consumers. |
| **Purchase Order (PO)** | A buyer-issued commercial document specifying ordered items, quantities, agreed unit prices, delivery expectations, and reference terms. |
| **Invoice** | A seller-issued billing document requesting payment for goods supplied or services rendered, typically referencing PO numbers, GSTINs, line items, taxable values, taxes, and totals. |
| **Delivery Challan** | A document accompanying dispatched goods (or evidencing movement/delivery) showing item descriptions, quantities, dispatch/delivery dates, and party details. |
| **Evidence Pack** | A compiled, exportable PDF dossier summarizing a transaction's parties, invoice details, document index, extracted data, timeline, discrepancies, payment summary, and human-review statuses, while original uploaded files remain stored separately. |
| **Discrepancy** | Any flagged conflict, mismatch, missing prerequisite, duplicate document, or low-confidence extracted value discovered during cross-document matching or validation. |
| **OCR** | Optical Character Recognition — the process of converting scanned PDFs or image documents (`JPG`, `JPEG`, `PNG`) into machine-readable text with page context. |
| **Document Extraction** | Automated conversion of raw document text (via PDF parsing, OCR, or structured spreadsheet parsing) into structured fields assisted by an LLM under strict schema validation. |
| **Transaction** | The central workspace record linking a single buyer, seller organisation, invoice reference, supporting documents, extracted fields, payment entries, discrepancies, checklist items, timeline events, and audit logs. |
| **Provenance** | Traceable lineage linking an extracted value back to its source document ID, page number (when available), extraction method, confidence score, and review status. |
| **Tenant / Organisation** | An isolated business account boundary. Users may access only records and files belonging to their own organisation. |

---

## 2. Product Scope

### 2.1 In-Scope Features (MVP)

| Feature Area | Description |
|---|---|
| **User Authentication** | Registration, login, JWT authentication, secure password handling, logout/token handling, and strict organisation-level isolation. |
| **Transaction & Buyer Management** | Create, view, and update buyers and transactions; assign buyers and invoice references; track transaction status. |
| **Document Upload & Management** | Upload, validate, store, retrieve, and organize `PDF`, `JPG`, `JPEG`, `PNG`, `XLSX`, and `CSV` files while preserving immutable originals. |
| **Document Classification** | Classify uploaded documents into supported categories (`Purchase Order`, `Invoice`, `Delivery Challan`, `Contract`, `Acceptance Record`, `Payment Proof`, `Other`). |
| **AI-Powered Data Extraction** | Extract key commercial and financial fields with source document reference, page number, extraction method, confidence score, and review status. |
| **Cross-Document Comparison** | Run deterministic Python-based comparisons across POs, invoices, delivery challans, and payment proofs for references, dates, parties, quantities, taxes, and totals. |
| **Discrepancy Identification** | Flag missing values, conflicting values, duplicate documents, and uncertain extractions with explanations and human-review workflows. |
| **Evidence Checklist** | Display transaction document readiness using `Available`, `Missing`, `Mismatch`, and `Needs Review` states, configurable by transaction type. |
| **Transaction Timeline** | Chronologically list order, dispatch, delivery, invoice, and payment events linked to source documents, highlighting missing or uncertain dates. |
| **Human Review & Correction** | Allow authorised users to verify, confirm, or override extracted fields and resolve discrepancies with a full audit trail. |
| **Communication Copilot** | Generate editable payment-follow-up and clarification message drafts requiring explicit human approval; never auto-send. |
| **Evidence Pack Generation & Export** | Export a structured, review-ready PDF summary dossier while preserving original uploaded files separately. |

### 2.2 Out-of-Scope Features (Excluded from MVP)

| Excluded Feature | Reason for Exclusion from MVP |
|---|---|
| **Accounting & Bookkeeping** | Duplicates existing accounting tools (e.g., ledgers, P&L, journal entries) and diverts focus from evidence verification. |
| **Invoice Generation** | Suppliers already generate invoices in existing billing tools; InvoiceProof AI ingests and verifies them. |
| **Automatic Payment Collection** | Involves payment-gateway compliance, settlement workflows, and financial licensing outside MVP scope. |
| **Bank Account Linking** | Introduces sensitive financial API integrations, regulatory compliance, and security risks unsuitable for a 14-day prototype. |
| **GST Portal Scraping** | Violates compliance/reliability boundaries and introduces fragile external dependencies. |
| **Aadhaar Data Collection** | Unnecessary personal identity data that creates severe privacy and regulatory liability. |
| **Automatic Legal Notices** | InvoiceProof AI is not a legal service and must not generate binding legal claims or conclusions automatically. |
| **Automatic Legal Dispute Filing** | Official dispute-resolution processes require independent legal verification and human filing decisions. |
| **Automatic Communication with Buyers** | Risk of sending unverified, inaccurate, or damaging claims; every outbound message requires human review and manual sending. |
| **WhatsApp Automation** | Requires third-party messaging API approvals, opt-in compliance, and operational overhead outside MVP scope. |
| **Tally / Busy Integrations** | Requires vendor-specific connectors and real ERP environments; manual upload validates the core workflow first. |
| **Lending & Credit Services** | Requires underwriting, credit risk engines, and regulatory partnerships unrelated to the evidence-intelligence thesis. |

---

## 3. User Roles and Actors

The MVP intentionally uses a minimal, practical role model to avoid unnecessary complexity while enforcing organisation-level security.

| Actor | Type | Responsibilities | Permissions | Allowed Actions | Restrictions |
|---|---|---|---|---|---|
| **Organisation Owner / Business Owner** | Human | Oversees the organisation's transaction evidence workflow, reviews sensitive discrepancies, and controls exported evidence packs. | Full read/write access within their own organisation; user management within organisation (**[Proposed]** for multi-user setup). | Register organisation, manage buyers, create/update transactions, upload/view documents, trigger extraction/matching, review/override extracted fields, resolve discrepancies, generate message drafts, export PDF evidence packs, view audit logs. | Cannot access other organisations' data or files; cannot modify or delete original uploaded document contents; cannot send external messages automatically through the platform. |
| **Organisation User / Staff Member** | Human | Performs day-to-day evidence intake, uploads transaction files, verifies extracted values, and prepares drafts. | Scoped read/write access within their own organisation; cannot manage organisation-level security settings or delete transactions/organisations. | Manage buyers, create/update transactions, upload/view documents, trigger extraction/matching, review/override extracted fields, update discrepancy status, generate/edit message drafts, export PDF evidence packs. | Cannot access other organisations' data; cannot alter system configuration or other users' accounts; cannot modify original uploaded files; cannot bypass audit logging or auto-send messages. |
| **System Administrator** | Human *(Optional / MVP Maintenance Only)* | Maintains platform operations, monitors extraction failures, and verifies system health during MVP testing. | Operational access strictly scoped to platform health, configuration, and non-content troubleshooting (**[Proposed]**). | Monitor service availability, inspect operational error logs, manage environment configuration, assist with account recovery if requested. | Must not casually inspect tenant documents outside documented support/testing procedures; not required for core end-user workflow demonstration. |
| **AI Extraction Service** | External System | Proposes document classification, structured extracted fields, and message drafts when invoked by the backend (Groq or OpenRouter). | No direct database, file-storage, or user-session access. Receives sanitized extracted text/context only. | Return schema-constrained JSON proposals with confidence metadata (when available) or draft message text. | Must not perform authoritative financial arithmetic or reconciliation; must not fabricate missing values; must not mutate persisted records directly. |
| **Document Processing Service** | Internal Backend Service | Parses uploaded files (`PDF`, images, `XLSX`, `CSV`), executes PDF text extraction (`PyMuPDF`) and OCR (`Tesseract` or approved OCR engine), and prepares page-referenced text for structuring. | Internal read access to uploaded file bytes within the processing pipeline; writes processing status/artifacts back via backend services. | Validate file integrity, extract text with page references, detect unreadable/corrupt files, flag OCR failures. | Must not overwrite or alter original uploaded documents; must not bypass organisation-level access checks. |

---

## 4. Functional Requirements

> **Approved Stack Alignment:** All backend validation, business logic, authentication, document orchestration, deterministic financial calculations, and PDF export services defined below are to be implemented in **Python 3.11 with FastAPI and Pydantic**, backed by **MongoDB**.

### 4.1 Authentication and User Management

| ID | Requirement | Status |
|---|---|---|
| **FR-001** | The system shall allow a new user to register an account with name, email, password, and organisation name, creating an isolated organisation record when registering as an Organisation Owner. | Confirmed |
| **FR-002** | The system shall authenticate registered users via email and password and issue a signed JSON Web Token (JWT) containing user and organisation scope identifiers. | Confirmed |
| **FR-003** | The system shall store passwords using a strong, salted cryptographic hashing algorithm (e.g., `bcrypt` or `Argon2`) and never store, log, or return plaintext passwords. | Confirmed |
| **FR-004** | The system shall support user logout by clearing client-side authentication state and defining server-side token expiry/invalidation behaviour (short-lived access token expiry as MVP baseline; optional revocation list **[Proposed]**). | Confirmed |
| **FR-005** | The system shall enforce strict organisation-level data isolation on every protected request so that users can read or modify only records belonging to their authenticated organisation. | Confirmed |
| **FR-006** | The system shall enforce role-appropriate access control on transaction data and prevent unauthenticated or unauthorised users from accessing protected workspace views or resources. | Confirmed |

### 4.2 Buyer Management

| ID | Requirement | Status |
|---|---|---|
| **FR-007** | The system shall allow authorised users to create a buyer record within their organisation with required name and optional contact/business metadata. | Confirmed |
| **FR-008** | The system shall allow users to list, search, and view buyer details belonging to their organisation. | Confirmed |
| **FR-009** | The system shall allow users to update buyer details while recording audit metadata (updated timestamp and user). | Confirmed |
| **FR-010** | The system shall allow users to associate a buyer with one or more transactions within the same organisation and prevent linking a buyer from another organisation. | Confirmed |
| **FR-011** | The system shall store relevant buyer business attributes when provided, including legal/display name, GSTIN (optional), billing address (optional), primary contact name, email, and phone number. | Confirmed |

### 4.3 Transaction Management

| ID | Requirement | Status |
|---|---|---|
| **FR-012** | The system shall allow authorised users to create a transaction workspace record within their organisation. | Confirmed |
| **FR-013** | The system shall require each transaction to be assigned to an existing buyer within the same organisation. | Confirmed |
| **FR-014** | The system shall allow users to associate an invoice reference number (and optional transaction type, e.g., Goods Supply or Service Delivery) with a transaction. | Confirmed |
| **FR-015** | The system shall store transaction metadata including currency (default `INR`), expected/invoiced value (when known), notes, creation timestamp, last updated timestamp, and owning user. | Confirmed |
| **FR-016** | The system shall allow users to view a transaction summary and drill down into linked documents, extracted fields, discrepancies, checklist status, timeline events, payment entries, and drafts. | Confirmed |
| **FR-017** | The system shall allow users to update permitted transaction metadata (such as notes, reference label, transaction type, and manual status annotations) without overwriting original document records or audited history. | Confirmed |
| **FR-018** | The system shall display a clear transaction status reflecting evidence readiness and review progress (e.g., `Draft`, `In Review`, `Discrepancies Open`, `Ready for Export`, `Archived` **[Proposed]**). | Confirmed |

### 4.4 Document Management

| ID | Requirement | Status |
|---|---|---|
| **FR-019** | The system shall allow users to upload transaction documents in the following supported formats: `PDF`, `JPG`, `JPEG`, `PNG`, `XLSX`, and `CSV`. | Confirmed |
| **FR-020** | The system shall validate file extension, MIME type/file signature, and maximum file size before accepting an upload. (Default proposed MVP limit: `10 MB` per file **[Proposed]**.) | Confirmed |
| **FR-021** | The system shall require every uploaded document to be associated with a valid transaction belonging to the user's organisation. | Confirmed |
| **FR-022** | The system shall classify each uploaded document into one of the supported categories (`Purchase Order`, `Invoice`, `Delivery Challan`, `Contract`, `Acceptance Record`, `Payment Proof`, `Other`) using AI-assisted suggestion and/or manual user selection, allowing users to override the classification. | Confirmed |
| **FR-023** | The system shall store document metadata including original filename, detected MIME type, file size, document category, upload timestamp, uploader ID, page count (when applicable), processing status, and content hash (for duplicate detection). | Confirmed |
| **FR-024** | The system shall allow authorised users to view metadata and securely download or preview uploaded documents associated with their organisation's transactions. | Confirmed |
| **FR-025** | The system shall prevent unauthorised or cross-organisation access to stored document files, never exposing raw internal storage paths or public bucket URLs. | Confirmed |
| **FR-026** | The system shall preserve every original uploaded document in immutable form; corrections, annotations, and overrides must be stored separately from the original file bytes. | Confirmed |

### 4.5 Document Extraction

| ID | Requirement | Status |
|---|---|---|
| **FR-027** | The system shall extract text from digital PDFs using `PyMuPDF` and preserve page-level boundaries for downstream provenance. | Confirmed |
| **FR-028** | The system shall perform OCR (using `Tesseract` or an approved OCR engine) on scanned PDFs and image uploads (`JPG`, `JPEG`, `PNG`) where embedded text is absent or insufficient, retaining page references where available. | Confirmed |
| **FR-029** | The system shall parse tabular spreadsheets (`XLSX`, `CSV`) using deterministic Python parsing to surface structured rows and metadata without fabricating missing columns. | Confirmed |
| **FR-030** | The system shall extract key structured fields when present in a document: buyer name, seller name, GSTIN (buyer/seller), invoice number, purchase order number, document date, due date, item description, quantity, unit price, taxable value, GST details (CGST/SGST/IGST/rate/amount), total amount, and payment details (payment date, amount, reference/UTR, method) when applicable. | Confirmed |
| **FR-031** | Every extracted field record shall maintain provenance metadata: extracted value, source document reference, page number (when available), extraction method (e.g., `pdf_text`, `ocr`, `llm_structured`, `spreadsheet_parse`, `manual`), confidence score (when available), and review status (e.g., `Unverified`, `Confirmed`, `Corrected`, `Needs Review`). | Confirmed |
| **FR-032** | The system shall validate all LLM-generated extraction outputs against strict Pydantic schemas before persistence and reject or flag malformed outputs. | Confirmed |
| **FR-033** | The system shall represent missing, unreadable, or uncertain field values explicitly as `null` or `Not found` with an appropriate review flag; the system shall never assume missing information or fabricate values. | Confirmed |

### 4.6 Document Matching and Validation

| ID | Requirement | Status |
|---|---|---|
| **FR-034** | The system shall compare Purchase Order and Invoice records on buyer/seller names, GSTINs (when present), PO reference, item descriptions, quantities, unit prices, taxable values, taxes, and total amounts. | Confirmed |
| **FR-035** | The system shall compare Invoice and Delivery Challan records on party details, item descriptions, delivered vs. invoiced quantities, and document/delivery date chronology. | Confirmed |
| **FR-036** | The system shall compare Invoice total amount against recorded Payment Proof entries using deterministic balance calculation (invoiced total minus verified payments = remaining balance). | Confirmed |
| **FR-037** | The system shall validate document dates (e.g., PO date vs. dispatch/delivery date vs. invoice date vs. due date vs. payment date) and flag illogical or missing date sequences. | Confirmed |
| **FR-038** | The system shall validate tax and total arithmetic deterministically (e.g., `quantity × unit price = line total`, `taxable value + GST = invoice total`) using Python decimal/numeric arithmetic — never LLM-generated math. | Confirmed |
| **FR-039** | The system shall classify comparison outcomes clearly as `Matching`, `Missing`, `Conflicting`, `Duplicate`, or `Uncertain / Needs Review`. | Confirmed |
| **FR-040** | The system shall detect potential duplicate documents within a transaction or organisation using file-content hash matching and/or identical key identifiers (e.g., same seller GSTIN + invoice number + invoice total). | Confirmed |
| **FR-041** | The system shall flag low-confidence extracted fields (below a configurable review threshold, e.g., `< 0.75` **[Proposed]**) as requiring human review before being treated as verified. | Confirmed |

### 4.7 Discrepancy Management

| ID | Requirement | Status |
|---|---|---|
| **FR-042** | The system shall automatically generate discrepancy records whenever cross-document validation detects a conflict, missing prerequisite, duplicate document, arithmetic mismatch, or low-confidence critical field. | Confirmed |
| **FR-043** | Each discrepancy record shall store a unique ID, discrepancy type, severity indicator (e.g., `High`, `Medium`, `Low` **[Proposed]**), linked source document references, and conflicting values (or `Not found` where absent). | Confirmed |
| **FR-044** | Each discrepancy record shall include a clear, human-readable explanation describing why it was flagged and which documents/fields were compared. | Confirmed |
| **FR-045** | The system shall allow authorised users to inspect the underlying source document references alongside a discrepancy during human review. | Confirmed |
| **FR-046** | The system shall allow users to update a discrepancy's status (e.g., `Open`, `Under Review`, `Resolved`, `Dismissed / Accepted` **[Proposed]**) with an optional resolution note. | Confirmed |
| **FR-047** | The system shall never silently resolve or auto-dismiss conflicting information without an explicit human action. | Confirmed |
| **FR-048** | The system shall maintain an immutable audit trail entry for every manual field override, extraction confirmation, and discrepancy resolution, recording actor ID, timestamp, previous value, new value, and reason/note (when provided). | Confirmed |

### 4.8 Evidence Checklist

| ID | Requirement | Status |
|---|---|---|
| **FR-049** | The system shall generate a transaction-level evidence checklist tracking each required supporting record category (e.g., Purchase Order, Invoice, Delivery Challan, Contract, Acceptance Record, Payment Proof). | Confirmed |
| **FR-050** | Each checklist item shall display one of four standardized states: `Available`, `Missing`, `Mismatch`, or `Needs Review`. | Confirmed |
| **FR-051** | The system shall support configurable checklist requirements based on transaction type (e.g., goods supply requiring PO, Invoice, and Delivery Challan vs. service delivery requiring Contract/PO, Invoice, and Acceptance Record). | Confirmed |
| **FR-052** | The system shall display an explicit disclaimer indicating that checklist completeness reflects organisational readiness only and is not a guarantee of legal sufficiency or dispute outcome. | Confirmed |

### 4.9 Evidence Timeline

| ID | Requirement | Status |
|---|---|---|
| **FR-053** | The system shall display key transaction events chronologically, including order (`PO`), dispatch, delivery (`Delivery Challan`), invoice issuance, due date (when present), acceptance, and payment events where evidence exists. | Confirmed |
| **FR-054** | Each timeline event shall link directly to its originating source document reference and page number (when available). | Confirmed |
| **FR-055** | The system shall explicitly highlight events that have missing dates, conflicting dates, or uncertain/unverified extraction status. | Confirmed |
| **FR-056** | The system shall never invent or interpolate missing event dates; undated records must appear in a clearly labelled undated/needs-review section or state. | Confirmed |

### 4.10 Communication Copilot

| ID | Requirement | Status |
|---|---|---|
| **FR-057** | The system shall generate editable draft payment-follow-up messages grounded solely in verified/flagged transaction facts (invoice reference, dates, balance, and missing/conflicting items). | Confirmed |
| **FR-058** | The system shall generate editable draft clarification messages asking a buyer to confirm or supply specific missing or conflicting documents/details (e.g., quantity mismatch or missing delivery acknowledgement). | Confirmed |
| **FR-059** | The system shall allow users to edit, copy, regenerate, or discard generated message drafts within the transaction workspace. | Confirmed |
| **FR-060** | The system shall never send messages automatically to buyers via email, WhatsApp, or any external channel; explicit human review and approval are required before any external use. | Confirmed |

### 4.11 Evidence Pack Export

| ID | Requirement | Status |
|---|---|---|
| **FR-061** | The system shall generate a downloadable PDF Evidence Pack for a selected transaction using server-side Python PDF generation. | Confirmed |
| **FR-062** | The exported PDF Evidence Pack shall include: transaction summary, buyer and seller information, invoice details, document index (filename, category, upload date, hash/ID), extracted information with provenance references, evidence timeline, discrepancy report, payment summary (where available), human-review status, and an informational disclaimer. | Confirmed |
| **FR-063** | The system shall record an audit event whenever an Evidence Pack PDF is generated or exported (including user ID, organisation ID, transaction ID, and timestamp). | Confirmed |
| **FR-064** | Exporting an Evidence Pack shall not alter, merge over, or delete original uploaded documents; all originals must remain preserved separately in secure storage. | Confirmed |

---

## 5. Non-Functional Requirements

### 5.1 Security

| ID | Requirement | Status |
|---|---|---|
| **NFR-001** | All protected API endpoints shall require a valid, unexpired JWT bearer token authenticated by the FastAPI backend. | Confirmed |
| **NFR-002** | Passwords shall be hashed using a modern slow cryptographic hash (`bcrypt` or `Argon2`) with per-user salts; minimum password length and strength rules shall be enforced via Pydantic validation. | Confirmed |
| **NFR-003** | Organisation-level tenant isolation shall be enforced at the service and database query layers so a guessed ID cannot expose another organisation's records or documents. | Confirmed |
| **NFR-004** | Uploaded files shall be stored privately outside the public web root and served only through authenticated, authorised backend access checks. | Confirmed |
| **NFR-005** | All incoming request payloads, query parameters, and path identifiers shall be validated via Pydantic models to prevent injection, malformed payloads, and mass-assignment issues. | Confirmed |
| **NFR-006** | File uploads shall enforce extension allowlists, MIME/magic-byte verification, file-size limits, and randomised internal storage filenames to prevent path traversal or executable uploads. | Confirmed |
| **NFR-007** | All secrets, API keys (Groq/OpenRouter), JWT signing keys, and database credentials shall be loaded exclusively from environment variables and never hardcoded or committed to Git. | Confirmed |
| **NFR-008** | Production deployments shall serve all frontend and API traffic exclusively over HTTPS/TLS. | Confirmed |

### 5.2 Privacy

| ID | Requirement | Status |
|---|---|---|
| **NFR-009** | Development, testing, and internship demo workflows shall use only synthetic or properly redacted documents. Real customer invoices, bank statements, or GST records shall not be uploaded without documented permission. | Confirmed |
| **NFR-010** | Document retention and deletion expectations shall be clearly defined so users or administrators can understand how long uploaded files and derived records remain stored and request deletion of test/tenant data. | Confirmed |
| **NFR-011** | Before sending extracted text to external AI providers (Groq or OpenRouter), the system shall minimize unnecessary personal information and send only the text/context required for classification, extraction, or drafting. | Confirmed |
| **NFR-012** | External AI provider data-handling terms shall be reviewed and disclosed clearly before any real business documents are permitted in a post-MVP pilot. | Confirmed |

### 5.3 Reliability

| ID | Requirement | Status |
|---|---|---|
| **NFR-013** | Extraction failures (e.g., API timeout, rate limit, or OCR failure) shall fail gracefully, update the document processing status to a clear error state, and allow manual retry or manual data entry without losing the uploaded file. | Confirmed |
| **NFR-014** | Unreadable, blank, or low-resolution scanned documents shall be flagged clearly as `Needs Review` or `Extraction Failed` rather than producing fabricated or empty success states. | Confirmed |
| **NFR-015** | Malformed, corrupted, or password-protected files shall be rejected or quarantined cleanly with actionable user feedback and without crashing the backend service. | Confirmed |
| **NFR-016** | All LLM responses shall be validated against strict Pydantic schemas; invalid JSON or schema-mismatched payloads shall be discarded/logged and never persisted as verified extracted fields. | Confirmed |
| **NFR-017** | The system shall never silently overwrite original uploaded documents or previously audited human corrections during re-extraction or re-matching runs. | Confirmed |
| **NFR-018** | Source provenance links (document ID and page number when available) shall remain intact across extraction, discrepancy flagging, timeline generation, and PDF export. | Confirmed |

### 5.4 Performance

> **Note:** All figures below are **proposed MVP targets** for planning and verification during the 14-day sprint — they are **not** measured production benchmarks.

| ID | Requirement | Status |
|---|---|---|
| **NFR-019** | Authentication requests (login/registration) should respond within **1.5 seconds (p95)** under typical single-team MVP load (up to 10 concurrent users). | Proposed |
| **NFR-020** | Transaction list and transaction detail retrieval should respond within **1.0 second (p95)** for transactions containing up to 25 documents. | Proposed |
| **NFR-021** | Document upload acceptance and validation (files up to 10 MB) should complete within **3.0 seconds** on a standard broadband connection (excluding downstream OCR/AI extraction). | Proposed |
| **NFR-022** | Single-document extraction (digital PDF text parsing + LLM structuring) should complete within **15 seconds**, and scanned-image OCR + structuring within **30 seconds**; longer jobs should expose a clear processing state. | Proposed |
| **NFR-023** | Evidence Pack PDF generation for a typical transaction (up to 25 documents and 100 extracted fields) should complete within **10 seconds**. | Proposed |

### 5.5 Maintainability

| ID | Requirement | Status |
|---|---|---|
| **NFR-024** | The Python/FastAPI backend shall follow a modular layered architecture separating configuration, authentication, routes, schemas, business/reconciliation logic, AI/OCR adapters, and persistence. | Confirmed |
| **NFR-025** | The React/Vite/Tailwind frontend shall use reusable components and consistent state management for forms, status badges, tables, document previews, and discrepancy views. | Confirmed |
| **NFR-026** | All REST API inputs, outputs, and error shapes shall follow clear, documented contracts validated by FastAPI/Pydantic (and reflected in `docs/technical/api-design.md`). | Confirmed |
| **NFR-027** | Error handling shall be centralized in FastAPI exception handlers returning consistent, structured error responses without leaking stack traces or secrets to clients. | Confirmed |
| **NFR-028** | Environment-specific settings (DB URI, JWT secret, AI provider keys, CORS origins, upload limits, storage paths) shall be configurable via environment variables with a safe `.env.example` template. | Confirmed |
| **NFR-029** | Core deterministic validation, arithmetic reconciliation, authentication, and extraction-schema validation modules shall be covered by automated tests (`pytest` for backend). | Confirmed |

### 5.6 Usability

| ID | Requirement | Status |
|---|---|---|
| **NFR-030** | The web interface shall be responsive and usable across standard desktop (`1280px+`) and tablet/mobile viewports without horizontal overflow on core workflows. | Confirmed |
| **NFR-031** | Discrepancy states (`Available`, `Missing`, `Mismatch`, `Needs Review`, `Resolved`) shall be visually distinct using clear text labels, icons, and accessible color contrast (never relying on color alone). | Confirmed |
| **NFR-032** | Extracted fields shall display their value alongside source document reference, page number (when available), confidence indicator, and review status so users can quickly verify facts. | Confirmed |
| **NFR-033** | The primary workflow (create transaction → upload documents → review extractions → inspect discrepancies & timeline → export PDF) shall be navigable cleanly with minimal clicks and clear progress indicators. | Confirmed |
| **NFR-034** | All validation, upload, extraction, and export errors shall present human-friendly, actionable messages rather than raw system tracebacks or HTTP status codes alone. | Confirmed |

---

## 6. Business Rules

| ID | Rule Statement | Enforcement Layer |
|---|---|---|
| **BR-001** | Every transaction must belong to exactly one organisation. | Backend service & query scoping |
| **BR-002** | Every transaction must be associated with an existing buyer belonging to the same organisation. | Backend validation |
| **BR-003** | Every uploaded document must be linked to an appropriate transaction within the same organisation. | Backend validation |
| **BR-004** | Original uploaded documents are immutable once stored; no edit, extraction, or export operation may modify original file bytes. | Storage & backend service policy |
| **BR-005** | Every extracted field must maintain source provenance (source document ID, page number when available, extraction method, confidence metadata when available, and review status). | Extraction pipeline & Pydantic validation |
| **BR-006** | Any extracted field with low confidence (below configured threshold) or missing/ambiguous source evidence must be flagged as `Needs Review` and requires human verification before being treated as confirmed. | Matching engine & UI workflow |
| **BR-007** | Missing, unreadable, or absent values must never be fabricated or guessed; they must be recorded as `null` / `Not found` and surfaced for review. | AI prompt contract, schema validation & deterministic engine |
| **BR-008** | All financial calculations, tax checks, quantity comparisons, and payment balance reconciliations must be computed by deterministic Python code, never by an LLM. | Deterministic validation engine |
| **BR-009** | Every manual override, extracted-field confirmation, discrepancy resolution, and evidence-pack export must write an immutable audit log entry capturing actor, timestamp, and change details. | Backend audit service |
| **BR-010** | Evidence readiness indicators (e.g., checklist `Available` state) reflect document completeness only and must never be represented as legal validity, tax compliance certification, or guaranteed payment recovery. | UI copy, PDF export & disclaimers |
| **BR-011** | All outbound payment-follow-up or clarification messages drafted by the Communication Copilot require explicit human review and manual sending; automated buyer messaging is strictly prohibited. | Product architecture & UI controls |
| **BR-012** | Only synthetic or properly redacted documents may be used in the internship MVP demo and repository sample datasets. | Process, documentation & QA gate |

---

## 7. Data Requirements

This section defines the logical domain entities needed to support the SRS. Detailed MongoDB collection structures, field types, indexing strategies, and relationships will be finalized separately in `docs/technical/database-design.md`.

| Entity | Purpose | Key Information to Store |
|---|---|---|
| **Organisation** | Represents a tenant MSME business account and isolation boundary. | Unique ID, organisation name, optional GSTIN/business details, contact metadata, creation timestamp, status. |
| **User** | Represents an authenticated person belonging to an organisation. | Unique ID, organisation ID, full name, email, hashed password, role (`owner`, `staff`, optional `admin`), active status, timestamps. |
| **Buyer** | Represents a B2B customer associated with transactions. | Unique ID, organisation ID, buyer name, optional GSTIN, billing address, contact person/email/phone, notes, timestamps. |
| **Transaction** | Core evidence workspace grouping all files and checks for a commercial deal. | Unique ID, organisation ID, buyer ID, invoice reference label, transaction type, currency, expected/invoiced amount summary, evidence status, notes, owner ID, timestamps. |
| **Document** | Tracks metadata for each immutable uploaded file. | Unique ID, organisation ID, transaction ID, original filename, internal storage key, MIME type, file size, content hash, category, page count, processing status, uploader ID, upload timestamp. |
| **ExtractedField** | Stores each structured value extracted or manually overridden from a document with full provenance. | Unique ID, organisation ID, transaction ID, document ID, field name, extracted/raw value, normalized value (when applicable), page number, extraction method, confidence score, review status, override value (if corrected), reviewer ID, review timestamp. |
| **PaymentEntry** | Represents recorded or extracted payment evidence tied to a transaction. | Unique ID, organisation ID, transaction ID, source document ID (if backed by proof), payment date, amount, payment method, reference/UTR, match/verification status, reviewer timestamp. |
| **Discrepancy** | Tracks detected mismatches, missing prerequisites, duplicates, or uncertain values. | Unique ID, organisation ID, transaction ID, discrepancy type, severity, involved document IDs, involved field names/values, explanation text, status (`Open`, `Under Review`, `Resolved`, `Dismissed`), resolution note, reviewer ID, timestamps. |
| **TimelineEvent** | Represents a chronological event derived from transaction documents. | Unique ID, organisation ID, transaction ID, event type (`order`, `dispatch`, `delivery`, `invoice`, `due`, `acceptance`, `payment`), event date (nullable), date-certainty flag, description, source document ID, page number, verification status. |
| **EvidenceChecklist** | Stores configurable completeness requirements and live state for a transaction. | Unique ID, organisation ID, transaction ID, transaction type template, list of checklist items (category, required flag, status: `Available`/`Missing`/`Mismatch`/`Needs Review`, linked document/discrepancy references), last evaluated timestamp. |
| **AuditLog** | Provides an immutable record of critical actions and human overrides. | Unique ID, organisation ID, transaction ID (when applicable), actor user ID, action type, target entity type/ID, previous value snapshot, new value snapshot, note/reason, timestamp. |

---

## 8. External System and Integration Requirements

| Integration / Dependency | Purpose | Status | Notes |
|---|---|---|---|
| **MongoDB** | Primary operational database for all domain entities and audit logs. | **Confirmed** | Managed cloud (e.g., MongoDB Atlas) vs. local instance to be finalized during environment setup. |
| **Python 3.11 + FastAPI + Pydantic** | Approved backend runtime, REST API framework, and schema validation. | **Confirmed** | Explicitly replaces Node.js + Express suggested in the original README brief. |
| **React.js + Vite + Tailwind CSS** | Web client UI for responsive transaction workspaces and evidence review. | **Confirmed** | Communicates with backend solely via REST APIs over JSON/multipart uploads. |
| **PyMuPDF (`fitz`)** | Digital PDF text extraction with page-level provenance. | **Confirmed** | Primary extractor before falling back to OCR for scanned pages. |
| **Groq or OpenRouter (LLM API)** | Schema-constrained document classification, structured field extraction, and draft message generation. | **Confirmed (Category) / Pending (Final Provider)** | Exact provider and model selection remain configurable via environment variables. |
| **OCR Engine (Tesseract or Alternative)** | Text extraction from scanned PDFs and image uploads (`JPG`, `JPEG`, `PNG`). | **Pending Final Selection** | Tesseract is approved as the baseline option; cloud OCR remains optional if local accuracy is insufficient. |
| **Secure File Storage** | Private storage of immutable original uploaded documents and generated PDF exports. | **Pending Final Selection** | Local private directory (for MVP dev/demo) vs. private object storage (e.g., S3-compatible/Supabase/Cloudflare R2) to be finalized. |
| **Server-Side PDF Generation Library** | Creates downloadable Evidence Pack PDF dossiers. | **Pending Final Selection** | Python library options include ReportLab or WeasyPrint; to be selected during technical design. |
| **Frontend-to-Backend REST API** | Authenticated JSON and multipart file communication between React UI and FastAPI. | **Confirmed** | Exact endpoint contracts will be defined in `docs/technical/api-design.md`. |

---

## 9. Error Handling Requirements

| ID | Scenario | Expected System Behaviour |
|---|---|---|
| **EH-001** | **Invalid login credentials** | Reject authentication with an unambiguous generic error (`Invalid email or password`) without revealing whether the email exists. Do not issue a token. |
| **EH-002** | **Expired or invalid JWT** | Reject protected requests with an authentication-required response (`401`). Prompt the user cleanly to sign in again without exposing token internals. |
| **EH-003** | **Unsupported file format** | Reject upload prior to storage, display the list of supported formats (`PDF`, `JPG`, `JPEG`, `PNG`, `XLSX`, `CSV`), and record no broken document entry. |
| **EH-004** | **File exceeds maximum size** | Reject upload prior to full processing, inform the user of the configured size limit, and preserve workspace state. |
| **EH-005** | **Corrupt or unreadable PDF** | Catch parser exceptions safely, mark the document as `Processing Failed / Unreadable`, explain that the file could not be read, preserve the original upload for inspection/removal, and offer manual entry or re-upload. |
| **EH-006** | **OCR failure** | Mark processing status as `OCR Failed / Needs Review`, retain the original image/PDF safely, avoid inserting fabricated text, and allow retry or manual entry. |
| **EH-007** | **AI service unavailable / timeout / rate-limited** | Catch upstream network/provider errors gracefully, mark extraction as `Extraction Deferred / Provider Unavailable`, retain extracted raw text (if available), and offer retry without losing uploaded documents. |
| **EH-008** | **Invalid AI JSON or schema mismatch** | Reject the malformed response via Pydantic validation, log the diagnostic safely (without leaking secrets/sensitive content), mark extraction as `Needs Review / Extraction Failed`, and never persist unvalidated fields. |
| **EH-009** | **Database connectivity or write failure** | Return a generic service-error message to the client, log diagnostic context internally, and avoid reporting false success for unsaved records or partial mutations. |
| **EH-010** | **Unauthorised or cross-organisation document/record access** | Deny access strictly (`403` or `404` policy consistent across API design) and never leak existence, metadata, or file bytes belonging to another organisation. |
| **EH-011** | **PDF Evidence Pack export failure** | Return a clear error informing the user that export generation failed, preserve all transaction data and original files intact, and allow retry. |
| **EH-012** | **Missing referenced buyer or transaction** | Reject the request cleanly before saving orphaned documents or transactions, explaining which reference is missing or inaccessible. |

---

## 10. Acceptance Criteria

### 10.1 Module-Level Acceptance Criteria

| Module | Acceptance Criteria |
|---|---|
| **Authentication & Isolation** | Users can register, log in, receive a JWT, access only their own organisation's records, and are blocked from viewing another organisation's transactions or files. |
| **Buyer & Transaction Management** | Users can create/update buyers, create transactions linked to buyers, assign invoice references, and view accurate transaction status summaries. |
| **Document Management** | Valid `PDF`, `JPG`, `JPEG`, `PNG`, `XLSX`, and `CSV` files upload and persist immutably with metadata; invalid types and oversized files are rejected cleanly. |
| **Document Extraction** | Key fields are extracted from sample digital PDFs, scanned images (via OCR), and spreadsheets; every saved extracted field displays source document reference, page number (when available), extraction method, confidence/status, or `Not found`. |
| **Matching & Deterministic Validation** | PO vs. Invoice, Invoice vs. Delivery Challan, and Invoice vs. Payment Proof comparisons execute via deterministic Python logic and correctly detect seeded quantity, amount, date, tax, and duplicate mismatches. |
| **Discrepancy Management & Audit Trail** | Discrepancies display conflicting values and clear explanations; users can override extracted fields and mark discrepancies resolved/unresolved, creating verifiable audit log entries. |
| **Evidence Checklist & Timeline** | Checklist displays `Available`, `Missing`, `Mismatch`, and `Needs Review` states with disclaimer; timeline orders dated events chronologically with source links and flags missing/uncertain dates without inventing them. |
| **Communication Copilot** | Users can generate and edit payment-follow-up and clarification drafts based on transaction facts; no automated outbound sending exists anywhere in the UI or backend. |
| **Evidence Pack PDF Export** | Downloading a transaction's Evidence Pack produces a readable PDF containing summary, parties, invoice details, document index, extracted data, timeline, discrepancies, payment summary, review status, and disclaimer, while original files remain preserved separately. |

### 10.2 Project Brief MVP Targets

| Metric / Deliverable | Target Threshold |
|---|---|
| **Synthetic Transaction Packs** | At least **6** realistic, fictional Indian B2B transaction packs covering clean, missing-document, mismatch, partial-payment, and scanned-document cases. |
| **Sample Documents** | At least **30** synthetic sample documents across supported types (`PDF`, images, `XLSX`/`CSV`). |
| **Functional Test Cases** | At least **15** documented and executed functional test cases, including negative, missing-data, duplicate, corrupt-file, and low-confidence scenarios. |
| **Provenance Traceability** | **100%** of important extracted fields include either a valid source document reference (and page number where available) or an explicit `Unverified / Not found` status. |
| **Deterministic Calculations** | **100%** of line totals, tax totals, and payment balances are calculated in Python code (zero reliance on LLM arithmetic). |
| **Auditability** | **100%** of human-reviewed field overrides and discrepancy status updates produce persisted audit log entries. |
| **Sample Evidence Pack PDF** | At least **1** complete sample Evidence Pack PDF generated from a synthetic transaction pack (e.g., fictional `INV-104 | ABC Industries | ₹2,40,000` scenario). |
| **Extraction Accuracy Report** | Documented evaluation comparing extracted values against manually labelled sample data, reporting exact-match rates for key fields and known failure modes. |
| **Customer Validation Gate *(Process)*** | Per the project brief, proceed to full MVP pilot validation based on interviewing 10 MSMEs (target: ≥ 5 reporting recurring evidence-coordination pain, ≥ 3 willing to test with synthetic/redacted data). |

---

## 11. MVP Prioritization (14-Day Internship Sprint)

| Priority | Meaning | Requirements Included | Target Sprint Window |
|---|---|---|---|
| **P0 — Essential for MVP Demo** | Must be working end-to-end for the internship submission and demo. | `FR-001`–`FR-006` (Auth & isolation), `FR-007`–`FR-010` (Core buyers), `FR-012`–`FR-018` (Transactions), `FR-019`–`FR-026` (Document upload/management/immutability), `FR-027`–`FR-033` (Extraction + OCR + provenance), `FR-034`–`FR-039`, `FR-041` (Core matching & deterministic checks), `FR-042`–`FR-048` (Discrepancies & audit trail), `FR-049`–`FR-050`, `FR-052` (Checklist core states & disclaimer), `FR-053`–`FR-056` (Timeline), `FR-057`–`FR-060` (Communication copilot drafts, no auto-send), `FR-061`–`FR-064` (Evidence Pack PDF export). | Days 4–12 (QA/hardening Days 13–14) |
| **P1 — Important if Time Permits** | Valuable polish and robustness enhancements once all P0 flows pass QA. | `FR-011` (Extended buyer business metadata), `FR-040` (Advanced fuzzy duplicate detection beyond file hash), `FR-051` (Configurable checklist templates for multiple transaction types beyond core goods/service defaults), multi-user staff invitation UI, richer inline PDF preview highlighting. | Day 13 buffer |
| **P2 — Future Enhancement** | Explicitly deferred beyond the 14-day internship MVP. | Server-side JWT revocation list / refresh-token rotation enhancements, external cloud object-storage migration (if local private storage is used for demo), multi-language OCR tuning for regional scripts, analytics dashboards, future ERP/accounting connectors (only post-validation). | Post-MVP Roadmap |

---

## 12. Assumptions, Dependencies and Open Questions

### 12.1 Assumptions
1. Users will initially interact with InvoiceProof AI via a desktop or tablet web browser using English-language business documents (standard Indian B2B tax invoices, POs, and challans).
2. All MVP demonstrations, screenshots, tests, and repository datasets use strictly **synthetic or properly redacted** documents.
3. Each organisation initially operates with one owner or a small team sharing transaction visibility inside the same tenant boundary.
4. Indian Rupee (`INR`) and Indian GST terminology (GSTIN, CGST, SGST, IGST) represent the primary MVP context.
5. Human reviewers retain final responsibility for confirming extracted data, resolving discrepancies, communicating externally, and deciding how to use exported PDFs.

### 12.2 Technical Dependencies
- Python 3.11 runtime and virtual environment (`backend/.venv`).
- MongoDB availability (local instance or Atlas cluster) reachable via environment variable.
- Valid API key for either **Groq** or **OpenRouter** with JSON/schema-constrained output support.
- `PyMuPDF` for PDF text parsing and `Tesseract` binary (or selected OCR provider) available in the runtime environment.
- Node.js/npm/Vite environment for building the React + Tailwind CSS **frontend** (not for the backend).
- Selected Python PDF generation package for Evidence Pack export.

### 12.3 Decisions Already Approved
- **Backend stack:** Python 3.11 + FastAPI + Pydantic + JWT authentication (explicitly overriding the original Node.js + Express suggestion in `README.md`).
- **Frontend stack:** React.js + Vite + Tailwind CSS.
- **Database:** MongoDB.
- **AI & Parsing direction:** Groq or OpenRouter for structured extraction; PyMuPDF for PDF text; OCR for scanned files; deterministic Python code for all financial arithmetic and reconciliation.
- **MVP Boundaries:** No accounting, invoice generation, bank linking, GST scraping, Aadhaar collection, automatic legal notices/filing, WhatsApp automation, or auto-sending messages.

### 12.4 Pending Decisions
1. **Final LLM Provider & Model:** Groq vs. OpenRouter (and specific fallback model if rate-limited during demo).
2. **OCR Engine Finalization:** Local Tesseract OCR vs. a hosted OCR API for challenging scanned documents.
3. **File Storage Backend:** Local private filesystem storage for MVP demo vs. private S3-compatible object storage.
4. **PDF Generation Library:** ReportLab vs. WeasyPrint (or equivalent Python library) based on deployment environment compatibility.
5. **MongoDB Hosting:** MongoDB Atlas free/dev tier vs. local MongoDB service for deployment.
6. **Exact Confidence Threshold & File Size Limit:** Confirming proposed defaults (`0.75` review threshold and `10 MB` upload cap).

### 12.5 Risks and Open Questions
- **OCR Accuracy Risk:** Low-resolution phone photos or handwritten Indian delivery challans may yield poor OCR output. How will the team clearly communicate partial extraction failures in the UI?
- **LLM Rate Limits / Latency:** Free or trial tiers on Groq/OpenRouter may throttle during batch uploads of 30+ sample documents. Should extraction run synchronously for single files or via simple background tasks?
- **Multi-Currency / Rounding Edge Cases:** Indian GST invoices occasionally include round-off adjustments (`± ₹1.00`). What deterministic rounding tolerance should be configured before flagging an arithmetic mismatch?
- **Multi-User Roles in MVP:** Will the 14-day demo require full user-invitation flows for `Staff Member`, or simply seeded accounts demonstrating `Owner` vs. `Staff` and cross-organisation isolation?
- **Customer Validation Outcome:** If discovery interviews indicate MSMEs prefer a narrower workflow (e.g., only PO–Invoice–Payment reconciliation), scope may be simplified accordingly.

---

## 13. Traceability Matrix

| Requirement ID | Requirement Summary | Module | Priority | Related User Workflow |
|---|---|---|---|---|
| **FR-001** | Register user and create organisation | Authentication & Users | P0 | WF-01: Account Onboarding & Sign-In |
| **FR-002** | Authenticate user and issue JWT | Authentication & Users | P0 | WF-01: Account Onboarding & Sign-In |
| **FR-003** | Hash passwords securely | Authentication & Users | P0 | WF-01: Account Onboarding & Sign-In |
| **FR-004** | Logout and token expiry handling | Authentication & Users | P0 | WF-01: Account Onboarding & Sign-In |
| **FR-005** | Enforce organisation-level isolation | Authentication & Users | P0 | WF-01: Account Onboarding & Sign-In |
| **FR-006** | Enforce role-based access to transactions | Authentication & Users | P0 | WF-01: Account Onboarding & Sign-In |
| **FR-007** | Create buyer record | Buyer Management | P0 | WF-02: Buyer & Transaction Setup |
| **FR-008** | View/search buyers | Buyer Management | P0 | WF-02: Buyer & Transaction Setup |
| **FR-009** | Update buyer information | Buyer Management | P0 | WF-02: Buyer & Transaction Setup |
| **FR-010** | Link buyer to transaction | Buyer Management | P0 | WF-02: Buyer & Transaction Setup |
| **FR-011** | Store extended buyer business metadata | Buyer Management | P1 | WF-02: Buyer & Transaction Setup |
| **FR-012** | Create transaction record | Transaction Management | P0 | WF-02: Buyer & Transaction Setup |
| **FR-013** | Assign buyer to transaction | Transaction Management | P0 | WF-02: Buyer & Transaction Setup |
| **FR-014** | Associate invoice reference & type | Transaction Management | P0 | WF-02: Buyer & Transaction Setup |
| **FR-015** | Store transaction metadata | Transaction Management | P0 | WF-02: Buyer & Transaction Setup |
| **FR-016** | View transaction workspace details | Transaction Management | P0 | WF-02: Buyer & Transaction Setup |
| **FR-017** | Update permitted transaction metadata | Transaction Management | P0 | WF-02: Buyer & Transaction Setup |
| **FR-018** | Display transaction status | Transaction Management | P0 | WF-02: Buyer & Transaction Setup |
| **FR-019** | Support PDF, JPG, JPEG, PNG, XLSX, CSV uploads | Document Management | P0 | WF-03: Document Intake & Classification |
| **FR-020** | Validate file type, signature, and size | Document Management | P0 | WF-03: Document Intake & Classification |
| **FR-021** | Associate documents with transactions | Document Management | P0 | WF-03: Document Intake & Classification |
| **FR-022** | Classify document categories with manual override | Document Management | P0 | WF-03: Document Intake & Classification |
| **FR-023** | Store document metadata and hash | Document Management | P0 | WF-03: Document Intake & Classification |
| **FR-024** | View and download documents securely | Document Management | P0 | WF-03: Document Intake & Classification |
| **FR-025** | Prevent unauthorised document access | Document Management | P0 | WF-03: Document Intake & Classification |
| **FR-026** | Preserve immutable original documents | Document Management | P0 | WF-03: Document Intake & Classification |
| **FR-027** | Extract PDF text with PyMuPDF and page refs | Document Extraction | P0 | WF-04: Extraction & Provenance Review |
| **FR-028** | Run OCR on scanned PDFs and images | Document Extraction | P0 | WF-04: Extraction & Provenance Review |
| **FR-029** | Parse XLSX/CSV deterministically | Document Extraction | P0 | WF-04: Extraction & Provenance Review |
| **FR-030** | Extract required commercial and payment fields | Document Extraction | P0 | WF-04: Extraction & Provenance Review |
| **FR-031** | Record provenance metadata per extracted field | Document Extraction | P0 | WF-04: Extraction & Provenance Review |
| **FR-032** | Validate LLM output against Pydantic schema | Document Extraction | P0 | WF-04: Extraction & Provenance Review |
| **FR-033** | Represent missing/uncertain values explicitly | Document Extraction | P0 | WF-04: Extraction & Provenance Review |
| **FR-034** | Compare PO vs. Invoice | Matching & Validation | P0 | WF-05: Cross-Document Reconciliation |
| **FR-035** | Compare Invoice vs. Delivery Challan | Matching & Validation | P0 | WF-05: Cross-Document Reconciliation |
| **FR-036** | Compare Invoice total vs. Payment Proof | Matching & Validation | P0 | WF-05: Cross-Document Reconciliation |
| **FR-037** | Compare document and event dates | Matching & Validation | P0 | WF-05: Cross-Document Reconciliation |
| **FR-038** | Perform deterministic tax and total arithmetic | Matching & Validation | P0 | WF-05: Cross-Document Reconciliation |
| **FR-039** | Classify matching/missing/conflicting/uncertain | Matching & Validation | P0 | WF-05: Cross-Document Reconciliation |
| **FR-040** | Detect duplicate documents | Matching & Validation | P1 | WF-05: Cross-Document Reconciliation |
| **FR-041** | Flag low-confidence values for review | Matching & Validation | P0 | WF-05: Cross-Document Reconciliation |
| **FR-042** | Generate discrepancy records | Discrepancy Management | P0 | WF-06: Discrepancy Review & Override |
| **FR-043** | Store discrepancy type, severity, and values | Discrepancy Management | P0 | WF-06: Discrepancy Review & Override |
| **FR-044** | Explain why discrepancy was flagged | Discrepancy Management | P0 | WF-06: Discrepancy Review & Override |
| **FR-045** | Link source documents during review | Discrepancy Management | P0 | WF-06: Discrepancy Review & Override |
| **FR-046** | Mark discrepancy resolved or unresolved | Discrepancy Management | P0 | WF-06: Discrepancy Review & Override |
| **FR-047** | Prevent silent conflict resolution | Discrepancy Management | P0 | WF-06: Discrepancy Review & Override |
| **FR-048** | Maintain audit trail for corrections | Discrepancy Management | P0 | WF-06: Discrepancy Review & Override |
| **FR-049** | Generate transaction evidence checklist | Evidence Checklist | P0 | WF-07: Evidence Readiness & Timeline |
| **FR-050** | Track Available/Missing/Mismatch/Needs Review | Evidence Checklist | P0 | WF-07: Evidence Readiness & Timeline |
| **FR-051** | Configure checklist by transaction type | Evidence Checklist | P1 | WF-07: Evidence Readiness & Timeline |
| **FR-052** | Display non-legal-sufficiency disclaimer | Evidence Checklist | P0 | WF-07: Evidence Readiness & Timeline |
| **FR-053** | Display chronological transaction events | Evidence Timeline | P0 | WF-07: Evidence Readiness & Timeline |
| **FR-054** | Link timeline events to source documents | Evidence Timeline | P0 | WF-07: Evidence Readiness & Timeline |
| **FR-055** | Highlight missing or uncertain event dates | Evidence Timeline | P0 | WF-07: Evidence Readiness & Timeline |
| **FR-056** | Prevent invention of missing dates | Evidence Timeline | P0 | WF-07: Evidence Readiness & Timeline |
| **FR-057** | Draft payment-follow-up messages | Communication Copilot | P0 | WF-08: Draft Buyer Communication |
| **FR-058** | Draft clarification messages | Communication Copilot | P0 | WF-08: Draft Buyer Communication |
| **FR-059** | Allow editing, copying, and discarding drafts | Communication Copilot | P0 | WF-08: Draft Buyer Communication |
| **FR-060** | Prohibit auto-sending; require human approval | Communication Copilot | P0 | WF-08: Draft Buyer Communication |
| **FR-061** | Generate downloadable PDF Evidence Pack | Evidence Pack Export | P0 | WF-09: Evidence Pack Generation |
| **FR-062** | Include required dossier sections in PDF | Evidence Pack Export | P0 | WF-09: Evidence Pack Generation |
| **FR-063** | Audit evidence-pack generation/exports | Evidence Pack Export | P0 | WF-09: Evidence Pack Generation |
| **FR-064** | Preserve original files separately on export | Evidence Pack Export | P0 | WF-09: Evidence Pack Generation |

---

*End of Software Requirements Specification — InvoiceProof AI (v1.0 MVP Baseline).*
