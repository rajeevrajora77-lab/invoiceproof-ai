# User Workflow Design — InvoiceProof AI

| Metadata | Value |
|---|---|
| **Product Name** | InvoiceProof AI |
| **Document Type** | End-to-End User Workflow Specification |
| **Version** | 1.0 (MVP Baseline) |
| **Status** | Draft for Review |
| **Primary Baseline** | [requirements.md](file:///c:/AIML/invoiceproof-ai/docs/product/requirements.md) (`FR-001`–`FR-064`) |
| **Target Users** | Indian MSMEs (B2B Suppliers, Manufacturers, Distributors, Service Providers) |
| **Approved Stack** | React + Vite + Tailwind CSS · Python 3.11 + FastAPI · MongoDB |

> **Core Product Rule:** Human users remain in full control of confirming extracted values, overriding errors, resolving discrepancies, approving outbound message drafts, and deciding how to use exported PDF Evidence Packs.

---

## 1. Purpose and Scope

This document defines the end-to-end user workflows for the **InvoiceProof AI** MVP. It translates the functional requirements (`FR-001`–`FR-064`) and business rules (`BR-001`–`BR-012`) from the Software Requirements Specification (SRS) into step-by-step journeys that clearly separate **user actions** from **automated system actions**.

### Scope Covered
- Account onboarding, authentication, and organisation isolation.
- Buyer creation and transaction workspace setup.
- Document intake, validation, classification, extraction, and provenance-backed human review.
- Cross-document deterministic matching and discrepancy resolution.
- Evidence checklist tracking and chronological timeline review.
- Human-controlled communication draft generation.
- Evidence Pack PDF compilation and export.
- Error, exception, and edge-case flows.

### Explicit Non-Goals
The workflows intentionally exclude accounting/bookkeeping, invoice generation, automatic payment collection, bank-account linking, GST portal scraping, Aadhaar collection, automatic legal notices or dispute filing, WhatsApp automation, and automatic sending of any buyer communication.

---

## 2. User Personas and Actors

| Actor | Role in Workflows | Key Goals | Restrictions |
|---|---|---|---|
| **Organisation Owner / Business Owner** | Primary decision-maker in an MSME (e.g., proprietor, partner, or director). | See whether an invoice's proof is complete, resolve conflicts before delays turn into disputes, and export review-ready PDFs. | Cannot access other organisations' data, alter immutable original files, or auto-send buyer messages. |
| **Organisation User / Staff Member** | Accounts/operations assistant handling day-to-day document uploads and verification. | Upload POs, invoices, challans, and payment proofs quickly; check extracted values; prepare clarification drafts. | Same tenant boundary; cannot alter system settings or other users' accounts; cannot bypass audit trails. |
| **System Administrator** *(Optional / MVP Maintenance)* | Technical maintainer monitoring platform health and extraction errors. | Keep MongoDB, FastAPI, OCR, and AI provider integrations healthy during MVP testing. | Should not casually view tenant document contents outside documented troubleshooting. |
| **InvoiceProof AI Backend (System)** | Automated orchestration layer (FastAPI + Python deterministic logic). | Enforce JWT auth, validate files, run PyMuPDF/OCR, validate Pydantic schemas, execute deterministic comparisons, record audit logs, generate PDFs. | Never fabricates missing data, never runs financial math via LLM, never auto-resolves conflicts, never sends external messages. |
| **AI Extraction Service** | External LLM provider (Groq or OpenRouter). | Propose document categories, structured field extractions, and editable draft messages. | No direct database/storage access; outputs are strictly validated and treated as proposals until reviewed. |

---

## 3. User Journey Overview

The MVP centers around a single repeatable workflow that takes a scattered set of transaction documents and turns them into a structured, verifiable evidence dossier.

```mermaid
flowchart LR
    A["WF-001/002: Register & Sign In"] --> B["WF-003: Add Buyer"]
    B --> C["WF-004: Create Transaction"]
    C --> D["WF-005/006: Upload & Classify Documents"]
    D --> E["WF-007: Automated Extraction & OCR"]
    E --> F["WF-008: Human Extraction Review"]
    F --> G["WF-009: Deterministic Matching"]
    G --> H{"Discrepancies Found?"}
    H -- "Yes" --> I["WF-010: Review & Resolve Discrepancies"]
    H -- "No" --> J["WF-011/012: Checklist & Timeline"]
    I --> J
    J --> K["WF-013: Draft Communication (Optional)"]
    J --> L["WF-014: Export PDF Evidence Pack"]
    K --> L
```

### Standard Workflow Status Progression

| Stage | Transaction Status | Meaning |
|---|---|---|
| Setup | `draft` | Transaction created; no or minimal documents uploaded yet. |
| Processing & Review | `in_review` | Documents uploaded, extracted, and awaiting human verification. |
| Conflicts Present | `discrepancies_open` | Deterministic checks found mismatches, missing prerequisites, or duplicates requiring human action. |
| Export Ready | `ready_for_export` | Critical discrepancies reviewed/resolved and checklist evaluated; PDF can still be exported at earlier stages with clear status labels. |
| Closed | `archived` | Transaction retained read-only for record-keeping. |

---

## 4. Account Registration and Login Workflow

### `WF-001` — Account Registration and Login

| Attribute | Detail |
|---|---|
| **Objective** | Allow a new MSME owner to register an isolated account and authenticate via JWT, or allow an existing user to sign in and sign out safely. |
| **Actor** | Organisation Owner / Organisation User / System |
| **Preconditions** | User has access to the InvoiceProof AI web app and a valid email address. |
| **Trigger** | User selects **Register** or **Sign In** from the landing/auth page. |
| **Relevant Requirements** | `FR-001`, `FR-002`, `FR-003`, `FR-004`, `FR-005`, `FR-006`, `NFR-001`, `NFR-002`, `EH-001`, `EH-002` |

#### Step-by-Step Flow

| Step | User Action | Automated System Response |
|---|---|---|
| 1 | Opens the Register form and enters full name, email, password, and organisation name. | Client validates required fields and password length before submitting. |
| 2 | Clicks **Create Account**. | FastAPI validates payload via Pydantic, checks email uniqueness, hashes password (`bcrypt`/`Argon2`), creates `organisations` and `users` records (role: `owner`), writes an audit event, and issues a signed JWT. |
| 3 | *(Returning user)* Opens Sign In, enters email and password, and clicks **Sign In**. | FastAPI verifies email and hashed password. On match, issues a signed JWT containing `user_id`, `organisation_id`, and `role`. |
| 4 | Lands on the protected Dashboard. | Frontend attaches JWT as `Authorization: Bearer <token>` on all subsequent requests; backend scopes every query to `organisation_id`. |
| 5 | *(Sign Out)* Clicks **Logout**. | Frontend clears the stored JWT and redirects to Sign In. Expired/invalid tokens trigger automatic redirect to Sign In with a clear session-expired notice. |

- **Success Outcome:** User is authenticated inside an isolated organisation workspace.
- **Failure Outcome:** Duplicate email, weak password, invalid credentials (`Invalid email or password`), or expired token blocks access cleanly without revealing sensitive details.

```mermaid
sequenceDiagram
    actor User
    participant UI as React Frontend
    participant API as FastAPI Backend
    participant DB as MongoDB

    User->>UI: Submit Login / Register form
    UI->>API: POST /api/v1/auth/register or /login
    API->>API: Validate via Pydantic
    API->>DB: Lookup user / create org + user
    alt Credentials valid
        API->>API: Verify/Hash password & sign JWT
        API-->>UI: 200/201 JWT + user + organisation summary
        UI->>UI: Store token & navigate to Dashboard
    else Invalid credentials or duplicate email
        API-->>UI: 401/409 structured error message
        UI-->>User: Display friendly error
    end
```

---

## 5. Organisation Setup Workflow

### `WF-002` — Organisation Profile Review

| Attribute | Detail |
|---|---|
| **Objective** | Confirm the tenant organisation profile used as the seller context in transactions and exported Evidence Packs. |
| **Actor** | Organisation Owner |
| **Preconditions** | User is authenticated via `WF-001`. |
| **Trigger** | First login after registration, or selecting **Organisation** in workspace settings. |
| **Relevant Requirements** | `FR-001`, `FR-005`, `FR-062` |

| Step | User Action | Automated System Response |
|---|---|---|
| 1 | Opens the organisation profile summary. | System displays `organisation_name`, optional GSTIN, address, and contact email/phone scoped to the authenticated `organisation_id`. |
| 2 | Optionally reviews or updates missing seller metadata (e.g., synthetic GSTIN for demo). | System validates input format and saves updates with UTC `updated_at`. |

- **Success Outcome:** Seller organisation details are ready to populate transaction summaries and PDF Evidence Packs.
- **Failure Outcome:** Validation errors prevent saving malformed fields; cross-organisation modifications are blocked.

---

## 6. Buyer Creation and Management Workflow

### `WF-003` — Buyer Creation and Management

| Attribute | Detail |
|---|---|
| **Objective** | Create, view, search, and update B2B buyer records within the organisation before or during transaction creation. |
| **Actor** | Organisation Owner / Organisation User |
| **Preconditions** | User is authenticated (`WF-001`). |
| **Trigger** | User navigates to **Buyers** or clicks **+ Add Buyer** inside the transaction creation form. |
| **Relevant Requirements** | `FR-007`, `FR-008`, `FR-009`, `FR-010`, `FR-011`, `BR-002` |

| Step | User Action | Automated System Response |
|---|---|---|
| 1 | Clicks **New Buyer** and enters buyer name (required) and optional GSTIN, billing address, contact person, email, and phone. | Frontend validates required name and basic format checks. |
| 2 | Clicks **Save Buyer**. | FastAPI validates payload, binds `organisation_id` from JWT, inserts record into `buyers`, and records `updated_by` / UTC timestamps. |
| 3 | Searches or opens an existing buyer from the buyer list. | System queries only buyers matching `organisation_id` and displays linked transaction counts. |
| 4 | Edits contact or address details and saves. | System updates the buyer record and timestamps without mutating past immutable documents. |

- **Success Outcome:** Buyer exists in the organisation and can be assigned to one or more transactions.
- **Failure Outcome:** Missing buyer name or invalid field format shows inline validation errors; buyers from another organisation cannot be viewed or linked.

---

## 7. Transaction Creation Workflow

### `WF-004` — Create Transaction Workspace

| Attribute | Detail |
|---|---|
| **Objective** | Create a dedicated transaction evidence workspace linking one buyer, an invoice reference, and a transaction type. |
| **Actor** | Organisation Owner / Organisation User |
| **Preconditions** | At least one buyer exists in the organisation (or user creates one inline via `WF-003`). |
| **Trigger** | User clicks **New Transaction** from the Dashboard or Transactions list. |
| **Relevant Requirements** | `FR-012`, `FR-013`, `FR-014`, `FR-015`, `FR-016`, `FR-017`, `FR-018`, `BR-001`, `BR-002` |

| Step | User Action | Automated System Response |
|---|---|---|
| 1 | Selects an existing **Buyer** from the dropdown. | List contains only buyers belonging to the user's organisation. |
| 2 | Enters optional invoice reference label (e.g., `INV-104`), selects transaction type (`goods_supply` or `service_delivery`), currency (`INR` default), expected amount (optional), and notes. | Client validates inputs. |
| 3 | Clicks **Create Transaction**. | FastAPI verifies buyer ownership (`organisation_id`), creates the `transactions` record with status `draft`, initializes a default `evidence_checklists` document based on transaction type, writes an `audit_logs` entry, and opens the Transaction Workspace. |

- **Success Outcome:** Empty transaction workspace opens with tabs/panels for Documents, Extracted Fields, Discrepancies, Evidence Checklist, Timeline, Communication Drafts, and Export.
- **Failure Outcome:** Missing or cross-organisation `buyer_id` returns an error (`EH-012`) and prevents creating an orphaned transaction.

---

## 8. Document Upload Workflow

### `WF-005` — Upload Transaction Documents

| Attribute | Detail |
|---|---|
| **Objective** | Upload supporting commercial documents into a transaction workspace securely while preserving immutable originals. |
| **Actor** | Organisation Owner / Organisation User |
| **Preconditions** | Transaction workspace exists (`WF-004`). |
| **Trigger** | User drags and drops files or clicks **Upload Document** inside the transaction workspace. |
| **Relevant Requirements** | `FR-019`, `FR-020`, `FR-021`, `FR-023`, `FR-024`, `FR-025`, `FR-026`, `BR-003`, `BR-004`, `EH-003`, `EH-004`, `EH-010` |

| Step | User Action | Automated System Response |
|---|---|---|
| 1 | Selects one or more files (`PDF`, `JPG`, `JPEG`, `PNG`, `XLSX`, `CSV`) and optionally picks a document category hint. | UI checks extension and displays selected file sizes. |
| 2 | Clicks **Upload**. | FastAPI authenticates JWT, verifies transaction belongs to `organisation_id`, validates extension, MIME/signature, and size limit (`≤ 10 MB` proposed). |
| 3 | *(Internal processing)* | Backend computes SHA-256 content hash, generates a randomized internal storage key, saves raw bytes to private storage (never publicly accessible), counts PDF pages if applicable, and inserts metadata into `documents` with `processing_status: uploaded`. |
| 4 | Views the uploaded file row in the Transaction Documents list. | UI shows filename, category, size, upload time, processing status, duplicate hash warning (if identical file exists), and secure **Preview / Download** action. |

- **Success Outcome:** Original file bytes are safely stored immutably and linked to the transaction.
- **Failure Outcome:** Unsupported format (`EH-003`), oversized file (`EH-004`), or unauthorised transaction (`EH-010`) rejects upload cleanly without creating broken records.

```mermaid
flowchart TD
    A["User Opens Transaction Workspace"] --> B["Select File(s) & Optional Category"]
    B --> C["POST /transactions/{id}/documents"]
    C --> D{"JWT & Org Ownership Valid?"}
    D -- "No" --> E["401/403/404 Access Denied"]
    D -- "Yes" --> F{"Format, MIME & Size <= 10 MB?"}
    F -- "No" --> G["400/413 Reject With Clear Message"]
    F -- "Yes" --> H["Compute SHA-256 & Save Private Immutable Copy"]
    H --> I["Save Document Metadata in MongoDB"]
    I --> J{"Duplicate Hash Detected?"}
    J -- "Yes" --> K["Flag Potential Duplicate Notice"]
    J -- "No" --> L["Ready for Classification & Extraction"]
    K --> L
```

---

## 9. Document Classification Workflow

### `WF-006` — Document Category Classification and Override

| Attribute | Detail |
|---|---|
| **Objective** | Assign every uploaded document to the correct business category so matching rules and the evidence checklist apply accurately. |
| **Actor** | Organisation Owner / Organisation User / AI Extraction Service |
| **Preconditions** | Document is uploaded (`WF-005`). |
| **Trigger** | Automatic classification during extraction, or manual category selection by the user. |
| **Relevant Requirements** | `FR-022`, `FR-023`, `BR-005`, `BR-009` |

Supported categories: `purchase_order`, `invoice`, `delivery_challan`, `contract`, `acceptance_record`, `payment_proof`, `other`.

| Step | User Action | Automated System Response |
|---|---|---|
| 1 | Leaves category as **Auto-detect** (or chooses a known category at upload). | During extraction, backend proposes a category based on parsed text/AI classification and displays it with status (`suggested` or `manual`). |
| 2 | Reviews the assigned category badge in the Documents table. | If uncertain or `other`, UI prompts user to confirm or change it. |
| 3 | Changes category if needed (e.g., `other` → `delivery_challan`). | Backend updates `documents.category`, logs an `audit_logs` entry (old vs. new category), and marks the checklist for re-evaluation. |

- **Success Outcome:** Document carries an accurate, human-verifiable category without altering original file bytes.
- **Failure Outcome:** Invalid category enum rejected via Pydantic validation.

---

## 10. Document Extraction Workflow

### `WF-007` — Automated Text Parsing, OCR, and Structured Extraction

| Attribute | Detail |
|---|---|
| **Objective** | Extract structured commercial and payment fields from uploaded documents with full source provenance. |
| **Actor** | Organisation Owner / Organisation User / Document Processing Service / AI Extraction Service |
| **Preconditions** | Document is uploaded (`WF-005`). |
| **Trigger** | User clicks **Extract Fields** on a document (or triggers batch extraction for a transaction). |
| **Relevant Requirements** | `FR-027`, `FR-028`, `FR-029`, `FR-030`, `FR-031`, `FR-032`, `FR-033`, `BR-005`, `BR-006`, `BR-007`, `EH-005`, `EH-006`, `EH-007`, `EH-008` |

| Step | User Action | Automated System Response |
|---|---|---|
| 1 | Clicks **Extract** on one or more uploaded documents. | Backend updates `processing_status` to `processing` and returns current job state (`202` or synchronous MVP response). |
| 2 | *(No action — automated)* | **Digital PDF:** `PyMuPDF` extracts text per page. **Scanned PDF / Image:** OCR adapter (`Tesseract`) extracts text with page references. **XLSX / CSV:** Deterministic Python parser extracts tabular headers and rows. |
| 3 | *(No action — automated)* | Backend constructs a schema-constrained prompt containing only necessary extracted text and calls **Groq or OpenRouter**. LLM returns candidate JSON for `buyer_name`, `seller_name`, `gstin`, `invoice_number`, `po_number`, `document_date`, `due_date`, line items, `taxable_value`, GST details, `total_amount`, and payment details. |
| 4 | *(No action — automated)* | Backend validates LLM JSON strictly against **Pydantic** schemas. Missing/unreadable fields remain `null` / `Not found`. Low-confidence fields (`< 0.75` proposed) receive `review_status: needs_review`. |
| 5 | *(No action — automated)* | Backend persists validated `extracted_fields` (with `document_id`, `page_number`, `extraction_method`, `confidence_score`, and `review_status`) and any `payment_entries`, updates `processing_status` to `completed` (or `needs_review` / `failed`), and updates transaction status to `in_review`. |

- **Success Outcome:** Structured field proposals appear in the transaction workspace with exact source document and page references.
- **Failure Outcome:** Corrupt PDF (`EH-005`), OCR failure (`EH-006`), AI outage (`EH-007`), or malformed JSON (`EH-008`) never fabricates data; original document remains intact with a clear error status and **Retry** or **Manual Entry** option.

---

## 11. Human Extraction Review Workflow

### `WF-008` — Review, Confirm, or Correct Extracted Fields

| Attribute | Detail |
|---|---|
| **Objective** | Enable users to verify AI-proposed values directly against the original source document and correct mistakes with an immutable audit trail. |
| **Actor** | Organisation Owner / Organisation User |
| **Preconditions** | At least one document has completed extraction (`WF-007`). |
| **Trigger** | User opens the **Extracted Fields** tab or clicks a `Needs Review` badge. |
| **Relevant Requirements** | `FR-031`, `FR-033`, `FR-041`, `FR-048`, `BR-005`, `BR-006`, `BR-007`, `BR-009` |

| Step | User Action | Automated System Response |
|---|---|---|
| 1 | Inspects extracted fields grouped by document alongside value, source filename, page number, extraction method, confidence badge, and review status. | Highlights `needs_review` and `null` / `Not found` values clearly. |
| 2 | Opens the secure document preview/download for the referenced page to verify accuracy visually. | Backend serves the immutable file bytes after verifying JWT and organisation scope. |
| 3 | Clicks **Confirm** for an accurate field. | Backend updates `review_status` to `confirmed`, records `reviewed_by` and `reviewed_at`, and appends an `audit_logs` entry. |
| 4 | Clicks **Edit / Override** for an incorrect or missing field, enters corrected value and optional reason note, and saves. | Backend preserves the original `extracted_value`, stores `override_value`, sets `review_status: corrected`, updates `reviewed_by`/`reviewed_at`, and writes an immutable `audit_logs` snapshot of old vs. new value. |

- **Success Outcome:** Critical fields are human-verified or corrected with full traceability; original extracted values and files are never erased.
- **Failure Outcome:** Invalid numeric/date format is rejected via Pydantic; missing review notes (if required by policy) show inline prompt.

```mermaid
flowchart LR
    A["Document Parsed (PyMuPDF / OCR / CSV-XLSX)"] --> B["LLM Structured Proposal (Groq / OpenRouter)"]
    B --> C{"Pydantic Schema Valid?"}
    C -- "No" --> D["Reject Payload & Set Status: failed / needs_review"]
    C -- "Yes" --> E{"Confidence >= Threshold & Present?"}
    E -- "No" --> F["Save With review_status: needs_review"]
    E -- "Yes" --> G["Save With review_status: unverified"]
    F --> H["Human Reviewer Opens Source Page"]
    G --> H
    H --> I{"Matches Original?"}
    I -- "Yes" --> J["Confirm Field + Audit Log"]
    I -- "No" --> K["Save Override Value + Keep Original + Audit Log"]
```

---

## 12. Cross-Document Matching Workflow

### `WF-009` — Run Deterministic Matching and Validation

| Attribute | Detail |
|---|---|
| **Objective** | Compare PO, Invoice, Delivery Challan, and Payment Proof records using deterministic Python logic to detect conflicts, missing references, duplicates, and arithmetic errors. |
| **Actor** | Organisation Owner / Organisation User / Backend Validation Engine |
| **Preconditions** | Transaction has uploaded/extracted documents (or manually entered/corrected fields). |
| **Trigger** | User clicks **Run Checks / Match Records** (or triggered automatically after extraction completion if enabled). |
| **Relevant Requirements** | `FR-034`, `FR-035`, `FR-036`, `FR-037`, `FR-038`, `FR-039`, `FR-040`, `FR-041`, `BR-008` |

| Step | User Action | Automated System Response |
|---|---|---|
| 1 | Clicks **Run Validation Checks**. | Backend gathers the latest effective value per field (`override_value` if present, else `extracted_value`) for all transaction documents. |
| 2 | *(No action — automated)* | **Deterministic Python Engine** executes: (a) PO vs. Invoice (buyer/seller, PO ref, items, qty, unit price, tax, total); (b) Invoice vs. Delivery Challan (items, qty, delivery date); (c) Invoice Total vs. Payment Proofs (remaining balance using Decimal arithmetic); (d) line/tax/total arithmetic checks; (e) chronological date validation; (f) duplicate hash / key-identifier checks; (g) low-confidence flags. |
| 3 | *(No action — automated)* | Engine produces check outcomes (`matching`, `missing`, `conflicting`, `duplicate`, `uncertain`), creates/updates `discrepancies` (without silently resolving human-reviewed records), refreshes `evidence_checklists` and `timeline_events`, and updates transaction status (`discrepancies_open` if unresolved issues exist). |
| 4 | Views summary counts for Matched, Missing, Conflicting, Duplicate, and Needs Review items. | UI presents each result with exact compared values and source document links. |

- **Success Outcome:** Authoritative deterministic validation results populate Discrepancies, Checklist, and Timeline.
- **Failure Outcome:** If insufficient documents exist (e.g., only an invoice uploaded), engine reports missing PO/delivery/payment evidence rather than assuming a match.

---

## 13. Discrepancy Identification and Resolution Workflow

### `WF-010` — Inspect and Resolve Discrepancies

| Attribute | Detail |
|---|---|
| **Objective** | Review flagged mismatches, missing records, duplicates, or arithmetic errors and record explicit human resolution decisions. |
| **Actor** | Organisation Owner / Organisation User |
| **Preconditions** | Deterministic matching (`WF-009`) has generated one or more discrepancy records. |
| **Trigger** | User opens the **Discrepancies** tab or clicks a mismatch alert in the workspace. |
| **Relevant Requirements** | `FR-042`, `FR-043`, `FR-044`, `FR-045`, `FR-046`, `FR-047`, `FR-048`, `BR-009` |

| Step | User Action | Automated System Response |
|---|---|---|
| 1 | Filters discrepancies by status (`open`, `under_review`, `resolved`, `dismissed`) or severity (`high`, `medium`, `low`). | UI displays discrepancy type, severity badge, human-readable explanation, conflicting values side-by-side, and linked source document references. |
| 2 | Clicks linked source document references to verify originals. | Backend serves the immutable files securely for side-by-side inspection. |
| 3 | Either corrects the wrong extracted field (`WF-008`) and re-runs matching (`WF-009`), OR chooses **Update Status** (`resolved` or `dismissed`) with a resolution note explaining the decision. | Backend updates discrepancy status, records `reviewed_by`, `reviewed_at`, and `resolution_note`, appends an immutable `audit_logs` entry, and re-evaluates the Evidence Checklist. |

- **Success Outcome:** Every discrepancy reflects an explicit human disposition with an auditable explanation; nothing is silently dismissed.
- **Failure Outcome:** Unauthorised or cross-organisation updates are blocked (`EH-010`).

```mermaid
flowchart TD
    A["Run Deterministic Matching Engine"] --> B["Compare PO vs Invoice, Invoice vs Challan, Payments, Dates, Math"]
    B --> C{"Any Conflict / Missing / Duplicate / Low Confidence?"}
    C -- "No" --> D["Mark Checks Matching & Refresh Checklist"]
    C -- "Yes" --> E["Create Discrepancy Record (Open) With Explanation & Sources"]
    E --> F["User Inspects Conflicting Values & Original Files"]
    F --> G{"Action Chosen"}
    G -- "Fix Extraction Error" --> H["Override Field (Audit Log) & Re-run Matching"]
    G -- "Valid Business Exception" --> I["Mark Resolved / Dismissed With Note (Audit Log)"]
    H --> B
    I --> J["Re-evaluate Checklist & Transaction Status"]
```

---

## 14. Evidence Checklist Workflow

### `WF-011` — Review Evidence Completeness Checklist

| Attribute | Detail |
|---|---|
| **Objective** | Give the user an instant, transparent snapshot of which supporting documents are available, missing, mismatched, or awaiting review. |
| **Actor** | Organisation Owner / Organisation User |
| **Preconditions** | Transaction exists (`WF-004`). |
| **Trigger** | User opens the **Checklist** tab inside the transaction workspace. |
| **Relevant Requirements** | `FR-049`, `FR-050`, `FR-051`, `FR-052`, `BR-010` |

| Step | User Action | Automated System Response |
|---|---|---|
| 1 | Views checklist rows tailored to transaction type (e.g., Goods Supply: PO, Invoice, Delivery Challan, Payment Proof; Service Delivery: Contract/PO, Invoice, Acceptance Record, Payment Proof). | Each item shows one of four states: **`Available`**, **`Missing`**, **`Mismatch`**, or **`Needs Review`**, plus links to matching documents or open discrepancies. |
| 2 | Reads the non-legal-sufficiency disclaimer displayed alongside the checklist. | UI clearly states that checklist completeness indicates **organisational readiness only**, not legal validity or guaranteed recovery. |
| 3 | Clicks **Upload** directly from a `Missing` item row to jump to `WF-005`, or clicks a `Mismatch` link to jump to `WF-010`. | System routes user directly to the relevant action and refreshes checklist state after updates. |

- **Success Outcome:** User sees an accurate, actionable readiness overview for the transaction.
- **Failure Outcome:** Missing records remain flagged `Missing`; uncertain records remain `Needs Review`.

---

## 15. Evidence Timeline Workflow

### `WF-012` — Review Chronological Evidence Timeline

| Attribute | Detail |
|---|---|
| **Objective** | Present key transaction milestones in chronological order with source links while flagging missing or uncertain dates. |
| **Actor** | Organisation Owner / Organisation User |
| **Preconditions** | Transaction has documents/extracted fields (or is empty). |
| **Trigger** | User opens the **Timeline** tab in the transaction workspace. |
| **Relevant Requirements** | `FR-053`, `FR-054`, `FR-055`, `FR-056`, `BR-007` |

| Step | User Action | Automated System Response |
|---|---|---|
| 1 | Views events sorted ascending by verified/extracted date (`Order / PO`, `Dispatch`, `Delivery`, `Invoice Issued`, `Due Date`, `Acceptance`, `Payment`). | Each event displays date, short description, verification badge, and clickable source document + page reference. |
| 2 | Reviews any flagged **Date Conflict** or **Undated / Needs Review** section. | Records lacking dates are listed separately without inventing or interpolating dates. Illogical sequences (e.g., invoice before PO or delivery after disputed acceptance) are highlighted. |

- **Success Outcome:** User can verify the exact factual sequence of the transaction against original documents.
- **Failure Outcome:** Empty transactions show an instructive empty state rather than placeholder dates.

---

## 16. Communication Copilot Workflow

### `WF-013` — Draft Payment Follow-Up or Clarification Messages

| Attribute | Detail |
|---|---|
| **Objective** | Help users quickly draft clear, factual, editable payment-follow-up or clarification messages without ever sending messages automatically. |
| **Actor** | Organisation Owner / Organisation User / AI Extraction Service |
| **Preconditions** | Transaction exists (`WF-004`). |
| **Trigger** | User opens the **Communication Drafts** tab and selects **Draft Payment Follow-Up** or **Draft Clarification**. |
| **Relevant Requirements** | `FR-057`, `FR-058`, `FR-059`, `FR-060`, `BR-011` |

| Step | User Action | Automated System Response |
|---|---|---|
| 1 | Chooses draft type (`payment_follow_up` or `clarification`) and optional tone/notes (e.g., polite reminder mentioning pending balance or requesting confirmation of delivery challan quantity). | Backend gathers strictly grounded transaction facts (invoice reference, due date, balance calculated in Python, open discrepancy summaries) — never inventing amounts or threats. |
| 2 | Clicks **Generate Draft**. | Backend calls Groq/OpenRouter to generate an editable message draft and displays it inside an editable text box with a clear **"Not sent — review and copy manually"** banner. |
| 3 | Edits wording, copies the text to clipboard, regenerates, or discards the draft. | System never triggers email, SMS, or WhatsApp sending. |

- **Success Outcome:** User obtains a factual, human-reviewed draft they can paste into their preferred external communication channel.
- **Failure Outcome:** If AI provider is unavailable (`EH-007`), system shows a clear error and offers retry without losing transaction state.

---

## 17. Evidence Pack PDF Export Workflow

### `WF-014` — Generate and Download Evidence Pack PDF

| Attribute | Detail |
|---|---|
| **Objective** | Compile a structured, portable, review-ready PDF dossier summarizing the transaction while preserving all original uploaded documents separately. |
| **Actor** | Organisation Owner / Organisation User |
| **Preconditions** | Transaction exists (`WF-004`); recommended (not blocked) to complete human review of key discrepancies first. |
| **Trigger** | User clicks **Export Evidence Pack (PDF)** inside the transaction workspace. |
| **Relevant Requirements** | `FR-061`, `FR-062`, `FR-063`, `FR-064`, `BR-004`, `BR-009`, `BR-010`, `EH-011` |

| Step | User Action | Automated System Response |
|---|---|---|
| 1 | Clicks **Generate Evidence Pack PDF**. | Backend gathers transaction summary, organisation (seller) and buyer metadata, invoice details, document index (filename, category, upload date, hash/ID), extracted fields with provenance, chronological timeline, discrepancy report, payment summary (computed deterministically), review statuses, and non-legal-sufficiency disclaimer. |
| 2 | *(No action — automated)* | Python PDF generator compiles the PDF, stores it privately (or streams securely), writes an `audit_logs` entry (`evidence_pack_exported`), and leaves all original uploaded documents untouched. |
| 3 | Clicks **Download PDF**. | FastAPI authenticates JWT + `organisation_id`, then streams the PDF securely with `Content-Disposition: attachment`. |

- **Success Outcome:** User downloads a complete, readable PDF Evidence Pack summarizing the transaction and its review state.
- **Failure Outcome:** Export error (`EH-011`) displays a friendly retry message without mutating transaction records or original files.

```mermaid
flowchart LR
    A["User Clicks Export Evidence Pack"] --> B["POST /transactions/{id}/evidence-pack"]
    B --> C["Verify JWT & Org Ownership"]
    C --> D["Gather Summary, Docs, Fields, Discrepancies, Timeline, Payments"]
    D --> E["Compute Balances Deterministically (Python Decimal)"]
    E --> F["Render PDF + Disclaimer (Originals Untouched)"]
    F --> G["Write Audit Log Entry"]
    G --> H["Stream / Secure Download Link"]
```

---

## 18. Error and Exception Workflows

| Scenario | Workflow Affected | User-Facing Behaviour | Reference |
|---|---|---|---|
| **Invalid login credentials** | `WF-001` | Generic message (`Invalid email or password`); user stays on Sign In page. | `EH-001` |
| **Expired / invalid JWT** | All protected workflows | Clear `Session expired, please sign in again` message and redirect to Sign In. | `EH-002` |
| **Unsupported file type** | `WF-005` | Upload rejected before storage; lists supported formats (`PDF`, `JPG`, `JPEG`, `PNG`, `XLSX`, `CSV`). | `EH-003` |
| **File too large (`> 10 MB`)** | `WF-005` | Upload rejected with file-size limit explanation. | `EH-004` |
| **Corrupt / password-protected PDF** | `WF-007` | Document flagged `failed / unreadable`; user can inspect metadata, re-upload, or enter data manually. | `EH-005` |
| **OCR fails on blurred image** | `WF-007` | Document flagged `needs_review / ocr_failed`; original preserved; zero fabricated text. | `EH-006` |
| **LLM provider unavailable / rate-limited** | `WF-007`, `WF-013` | Clear `Provider temporarily unavailable` notice; raw text preserved; **Retry** button enabled. | `EH-007` |
| **Malformed AI JSON output** | `WF-007` | Pydantic rejects payload; nothing saved as verified; flagged `needs_review`. | `EH-008` |
| **Cross-organisation ID access** | All resource workflows | Strictly denied (`403`/`404`) without revealing whether record exists. | `EH-010` |
| **PDF export fails** | `WF-014` | Error shown with **Retry Export**; transaction and original documents remain intact. | `EH-011` |

---

## 19. Alternative and Edge-Case Scenarios

1. **Duplicate File Upload:** Uploading the exact same file twice inside a transaction triggers a SHA-256 hash warning and marks a duplicate discrepancy rather than silently hiding or deleting either file.
2. **Partial Delivery & Partial Payment:** When a Delivery Challan covers fewer units than the Invoice, or Payment Proofs sum to less than the Invoice total, deterministic checks flag the exact quantity/balance difference without marking the transaction fully matched.
3. **Missing Purchase Order (Verbal / Email Order):** When no PO exists, the checklist marks `Purchase Order` as `Missing`, and matching skips PO comparisons cleanly while still checking Invoice vs. Delivery Challan and Payment Proofs.
4. **Scanned Invoice With Missing Dates:** Missing dates remain `null` / `Not found`, appear under an `Undated / Needs Review` timeline group, and never receive guessed dates.
5. **GST Rounding Difference (`± ₹1.00`):** Configurable deterministic tolerance (pending final mentor confirmation) prevents false-positive mismatch noise on legitimate Indian invoice round-offs while flagging genuine discrepancies.
6. **Re-Extraction After Manual Override:** Re-running extraction must never silently overwrite a field already marked `confirmed` or `corrected` by a human reviewer; overrides remain preserved with audit history.

---

## 20. MVP User Journey Summary

| Workflow ID | Name | Priority | Key Outputs |
|---|---|---|---|
| `WF-001` | Account Registration & Login | **P0** | Authenticated JWT session, isolated organisation |
| `WF-002` | Organisation Profile Review | **P0** | Seller metadata ready for exports |
| `WF-003` | Buyer Creation & Management | **P0** (`FR-011` P1) | Buyer records scoped to organisation |
| `WF-004` | Transaction Creation | **P0** | Dedicated workspace + initial checklist |
| `WF-005` | Document Upload | **P0** | Immutable stored originals + metadata + hash |
| `WF-006` | Document Classification | **P0** | Categorized documents with manual override |
| `WF-007` | Automated Extraction & OCR | **P0** | Schema-validated fields with source provenance |
| `WF-008` | Human Extraction Review | **P0** | Confirmed / overridden fields + audit trail |
| `WF-009` | Cross-Document Matching | **P0** (`FR-040` fuzzy P1) | Deterministic comparisons & balance math |
| `WF-010` | Discrepancy Resolution | **P0** | Explicit human dispositions + audit trail |
| `WF-011` | Evidence Checklist | **P0** (`FR-051` P1) | `Available`/`Missing`/`Mismatch`/`Needs Review` + disclaimer |
| `WF-012` | Evidence Timeline | **P0** | Chronological source-linked events + undated section |
| `WF-013` | Communication Copilot | **P0** | Editable follow-up/clarification drafts (no auto-send) |
| `WF-014` | Evidence Pack PDF Export | **P0** | Downloadable PDF dossier + audit event |

---

*End of User Workflow Design — InvoiceProof AI (v1.0 MVP Baseline).*
