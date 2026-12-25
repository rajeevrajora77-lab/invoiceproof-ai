# Database Design — InvoiceProof AI (MongoDB)

| Metadata | Value |
|---|---|
| **Product Name** | InvoiceProof AI |
| **Document Type** | MongoDB Database Design Specification |
| **Version** | 1.0 (MVP Baseline) |
| **Status** | Draft for Technical Review |
| **Database** | MongoDB **[Confirmed]** |
| **Primary Baseline** | [requirements.md](file:///c:/AIML/invoiceproof-ai/docs/product/requirements.md) · [architecture.md](file:///c:/AIML/invoiceproof-ai/docs/technical/architecture.md) |

> **Core Storage Rules:** Every tenant-owned record carries `organisation_id` (`ObjectId`). All timestamps are UTC (`ISODate`). All monetary amounts use BSON `Decimal128` (never IEEE floating-point `double`) for deterministic financial precision. Original uploaded file bytes are stored **separately** in private file storage, referenced only by private `storage_key`.

---

## 1. Database Overview

InvoiceProof AI uses **MongoDB** to persist tenant metadata, buyers, transactions, document metadata, provenance-tracked extracted fields, payment entries, discrepancies, timeline events, evidence checklists, and immutable audit logs. The schema follows pragmatic document-oriented modeling tuned for a 14-day MVP: keeping the exact **11 core collections** defined in the SRS, referencing entities that grow unboundedly or require independent queries, and embedding only small, tightly coupled sub-objects.

---

## 2. Database Design Goals

- **Tenant Isolation First:** Every collection (except `organisations` itself) stores `organisation_id` indexed as the leading prefix on major queries.
- **Immutable Evidence & Provenance:** Extracted values link back to `document_id` and `page_number`; human overrides preserve original `extracted_value`.
- **Financial Precision:** Monetary figures use `Decimal128` and convert cleanly to Python `decimal.Decimal` for validation and reconciliation.
- **Auditability:** All manual corrections, status transitions, and exports append to `audit_logs`.
- **MVP Simplicity:** No unnecessary microservices, event stores, or redundant collections.

---

## 3. MongoDB Database and Collection Organization

- **Database Name:** Configurable via `MONGODB_DB_NAME` (default: `invoiceproof_ai`).
- **Collections (11 total):**

| # | Collection | Tenant Scoped | Primary Purpose |
|---|---|---|---|
| 1 | `organisations` | Root tenant | MSME seller organisation account |
| 2 | `users` | `organisation_id` | Authenticated users & roles |
| 3 | `buyers` | `organisation_id` | B2B customer master records |
| 4 | `transactions` | `organisation_id` | Core transaction evidence workspace |
| 5 | `documents` | `organisation_id` | Immutable uploaded file metadata |
| 6 | `extracted_fields` | `organisation_id` | Provenance-tracked extracted & overridden values |
| 7 | `payment_entries` | `organisation_id` | Payment records linked to payment proof docs |
| 8 | `discrepancies` | `organisation_id` | Flagged conflicts, missing items, duplicates |
| 9 | `timeline_events` | `organisation_id` | Derived chronological events + undated flags |
| 10 | `evidence_checklists` | `organisation_id` | Transaction evidence readiness checklist |
| 11 | `audit_logs` | `organisation_id` | Immutable action & override history |

---

## 4. Entity Overview & Relationships

```mermaid
erDiagram
    ORGANISATIONS ||--o{ USERS : employs
    ORGANISATIONS ||--o{ BUYERS : manages
    ORGANISATIONS ||--o{ TRANSACTIONS : owns
    ORGANISATIONS ||--o{ AUDIT_LOGS : records
    BUYERS ||--o{ TRANSACTIONS : associated_with
    TRANSACTIONS ||--o{ DOCUMENTS : contains
    DOCUMENTS ||--o{ EXTRACTED_FIELDS : yields
    TRANSACTIONS ||--o{ EXTRACTED_FIELDS : summarizes
    TRANSACTIONS ||--o{ PAYMENT_ENTRIES : tracks
    DOCUMENTS ||--o{ PAYMENT_ENTRIES : backs
    TRANSACTIONS ||--o{ DISCREPANCIES : flags
    TRANSACTIONS ||--o{ TIMELINE_EVENTS : orders
    TRANSACTIONS ||--|| EVIDENCE_CHECKLISTS : evaluates
    USERS ||--o{ AUDIT_LOGS : performs
```

### Relationship Summary
- **Organisation → Users:** 1-to-many (`users.organisation_id` → `organisations._id`).
- **Organisation → Buyers:** 1-to-many (`buyers.organisation_id`).
- **Organisation → Transactions:** 1-to-many (`transactions.organisation_id`).
- **Buyer → Transactions:** 1-to-many (`transactions.buyer_id` → `buyers._id`).
- **Transaction → Documents:** 1-to-many (`documents.transaction_id` → `transactions._id`).
- **Document → Extracted Fields:** 1-to-many (`extracted_fields.document_id` → `documents._id`).
- **Transaction → Payment Entries:** 1-to-many (`payment_entries.transaction_id`).
- **Transaction → Discrepancies:** 1-to-many (`discrepancies.transaction_id`).
- **Transaction → Timeline Events:** 1-to-many (`timeline_events.transaction_id`).
- **Transaction → Evidence Checklist:** 1-to-1 (`evidence_checklists.transaction_id`, unique).
- **Organisation / User → Audit Logs:** 1-to-many (`audit_logs.organisation_id`, `audit_logs.actor_user_id`).

---

## 5. Collection Design & 6. Field-Level Schemas

> Every collection uses `_id` (`ObjectId`, required, auto-generated) as its primary key.

### 5.1 `organisations`
**Purpose:** Represents an isolated MSME tenant (seller business).

| Field | BSON Type | Req | Notes |
|---|---|---|---|
| `_id` | `ObjectId` | Yes | Primary key |
| `name` | `string` | Yes | Legal/display business name |
| `gstin` | `string \| null` | No | Optional GSTIN (15-char format when provided) |
| `address` | `string \| null` | No | Business address for Evidence Pack header |
| `contact_email` | `string \| null` | No | Contact email |
| `contact_phone` | `string \| null` | No | Contact phone |
| `status` | `string` | Yes | `active`, `inactive` |
| `created_at` | `date` (UTC) | Yes | Creation timestamp |
| `updated_at` | `date` (UTC) | Yes | Last update timestamp |

### 5.2 `users`
**Purpose:** Stores authenticated users scoped to an organisation.

| Field | BSON Type | Req | Notes |
|---|---|---|---|
| `_id` | `ObjectId` | Yes | Primary key |
| `organisation_id` | `ObjectId` | Yes | Ref → `organisations._id` |
| `full_name` | `string` | Yes | User display name |
| `email` | `string` | Yes | Normalized lowercase, globally unique |
| `password_hash` | `string` | Yes | Salted `bcrypt`/`Argon2` hash (never returned in APIs) |
| `role` | `string` | Yes | `owner`, `staff`, `admin` |
| `is_active` | `bool` | Yes | Default `true` |
| `created_at` | `date` (UTC) | Yes | Creation timestamp |
| `updated_at` | `date` (UTC) | Yes | Last update timestamp |

### 5.3 `buyers`
**Purpose:** Stores B2B customer records belonging to an organisation.

| Field | BSON Type | Req | Notes |
|---|---|---|---|
| `_id` | `ObjectId` | Yes | Primary key |
| `organisation_id` | `ObjectId` | Yes | Ref → `organisations._id` |
| `name` | `string` | Yes | Buyer legal/display name |
| `gstin` | `string \| null` | No | Optional GSTIN |
| `billing_address` | `string \| null` | No | Optional billing address |
| `contact_person` | `string \| null` | No | Primary contact name |
| `contact_email` | `string \| null` | No | Primary contact email |
| `contact_phone` | `string \| null` | No | Primary contact phone |
| `notes` | `string \| null` | No | Optional notes |
| `created_by` | `ObjectId` | Yes | Ref → `users._id` |
| `updated_by` | `ObjectId` | Yes | Ref → `users._id` |
| `created_at` | `date` (UTC) | Yes | UTC timestamp |
| `updated_at` | `date` (UTC) | Yes | UTC timestamp |

### 5.4 `transactions`
**Purpose:** Central evidence workspace grouping documents, checks, timeline, and export state for one commercial transaction.

| Field | BSON Type | Req | Notes |
|---|---|---|---|
| `_id` | `ObjectId` | Yes | Primary key |
| `organisation_id` | `ObjectId` | Yes | Ref → `organisations._id` |
| `buyer_id` | `ObjectId` | Yes | Ref → `buyers._id` (same org) |
| `invoice_reference` | `string \| null` | No | Human reference e.g. `INV-104` |
| `transaction_type` | `string` | Yes | `goods_supply`, `service_delivery`, `other` |
| `currency` | `string` | Yes | Default `"INR"` |
| `expected_amount` | `Decimal128 \| null` | No | Optional user-entered reference value |
| `summary_invoice_total` | `Decimal128 \| null` | No | Deterministic computed total from verified/effective invoice |
| `summary_total_paid` | `Decimal128 \| null` | No | Deterministic sum of linked payment entries |
| `summary_balance_due` | `Decimal128 \| null` | No | Deterministic `invoice_total - total_paid` |
| `status` | `string` | Yes | `draft`, `in_review`, `discrepancies_open`, `ready_for_export`, `archived` |
| `notes` | `string \| null` | No | Workspace notes |
| `owner_user_id` | `ObjectId` | Yes | Ref → `users._id` |
| `created_at` | `date` (UTC) | Yes | UTC timestamp |
| `updated_at` | `date` (UTC) | Yes | UTC timestamp |

### 5.5 `documents`
**Purpose:** Stores metadata for immutable uploaded files; raw bytes live in private storage.

| Field | BSON Type | Req | Notes |
|---|---|---|---|
| `_id` | `ObjectId` | Yes | Primary key |
| `organisation_id` | `ObjectId` | Yes | Ref → `organisations._id` |
| `transaction_id` | `ObjectId` | Yes | Ref → `transactions._id` |
| `original_filename` | `string` | Yes | Original client filename (sanitized for display) |
| `storage_key` | `string` | Yes | Private storage key (never a public URL) |
| `mime_type` | `string` | Yes | Verified MIME type |
| `file_extension` | `string` | Yes | `pdf`, `jpg`, `jpeg`, `png`, `xlsx`, `csv` |
| `file_size_bytes` | `int64` | Yes | Validated size (`<= 10 MB` proposed) |
| `sha256_hash` | `string` | Yes | Hex digest for duplicate detection & integrity |
| `category` | `string` | Yes | `purchase_order`, `invoice`, `delivery_challan`, `contract`, `acceptance_record`, `payment_proof`, `other` |
| `category_source` | `string` | Yes | `manual`, `ai_suggested` |
| `page_count` | `int32 \| null` | No | PDF page count when applicable |
| `processing_status` | `string` | Yes | `uploaded`, `processing`, `completed`, `needs_review`, `extraction_deferred`, `ocr_failed`, `failed` |
| `processing_error` | `string \| null` | No | Safe user-facing error code/summary |
| `uploaded_by` | `ObjectId` | Yes | Ref → `users._id` |
| `uploaded_at` | `date` (UTC) | Yes | Upload timestamp |
| `processed_at` | `date \| null` | No | Last extraction completion timestamp |

### 5.6 `extracted_fields`
**Purpose:** Stores every structured field proposed by parsing/AI along with provenance and optional human override.

| Field | BSON Type | Req | Notes |
|---|---|---|---|
| `_id` | `ObjectId` | Yes | Primary key |
| `organisation_id` | `ObjectId` | Yes | Ref → `organisations._id` |
| `transaction_id` | `ObjectId` | Yes | Ref → `transactions._id` |
| `document_id` | `ObjectId` | Yes | Ref → `documents._id` |
| `field_name` | `string` | Yes | e.g., `buyer_name`, `seller_name`, `buyer_gstin`, `seller_gstin`, `invoice_number`, `po_number`, `document_date`, `due_date`, `taxable_value`, `cgst_amount`, `sgst_amount`, `igst_amount`, `total_amount`, `line_items` |
| `extracted_value` | `string \| Decimal128 \| array \| null` | No | Raw/normalized proposed value; `null` if absent (`Not found`) |
| `override_value` | `string \| Decimal128 \| array \| null` | No | Human-corrected value; never erases `extracted_value` |
| `value_type` | `string` | Yes | `string`, `decimal`, `date`, `line_items` |
| `page_number` | `int32 \| null` | No | Originating 1-based page number if available |
| `extraction_method` | `string` | Yes | `pdf_text`, `ocr`, `llm_structured`, `spreadsheet_parse`, `manual` |
| `confidence_score` | `double \| null` | No | `0.0`–`1.0` review aid when provided (not monetary!) |
| `review_status` | `string` | Yes | `unverified`, `needs_review`, `confirmed`, `corrected` |
| `reviewed_by` | `ObjectId \| null` | No | Ref → `users._id` |
| `reviewed_at` | `date \| null` | No | UTC review timestamp |
| `created_at` | `date` (UTC) | Yes | UTC timestamp |
| `updated_at` | `date` (UTC) | Yes | UTC timestamp |

> **Effective Value Rule:** Validation, timeline, and export read `override_value` when `review_status == "corrected"`, otherwise `extracted_value`.

### 5.7 `payment_entries`
**Purpose:** Tracks payment records extracted from payment proof documents or entered manually.

| Field | BSON Type | Req | Notes |
|---|---|---|---|
| `_id` | `ObjectId` | Yes | Primary key |
| `organisation_id` | `ObjectId` | Yes | Ref → `organisations._id` |
| `transaction_id` | `ObjectId` | Yes | Ref → `transactions._id` |
| `source_document_id` | `ObjectId \| null` | No | Ref → `documents._id` |
| `payment_date` | `string \| null` | No | ISO date `YYYY-MM-DD` when present |
| `amount` | `Decimal128 \| null` | No | Payment amount (decimal-safe) |
| `currency` | `string` | Yes | Default `"INR"` |
| `payment_method` | `string \| null` | No | `neft`, `rtgs`, `imps`, `upi`, `cheque`, `bank_transfer`, `other` |
| `reference_number` | `string \| null` | No | UTR / transaction ref if present |
| `match_status` | `string` | Yes | `matched`, `unmatched`, `needs_review` |
| `review_status` | `string` | Yes | `unverified`, `needs_review`, `confirmed`, `corrected` |
| `reviewed_by` | `ObjectId \| null` | No | Ref → `users._id` |
| `reviewed_at` | `date \| null` | No | UTC timestamp |
| `created_at` | `date` (UTC) | Yes | UTC timestamp |

### 5.8 `discrepancies`
**Purpose:** Stores deterministic mismatch, missing-evidence, duplicate, arithmetic, and low-confidence flags.

| Field | BSON Type | Req | Notes |
|---|---|---|---|
| `_id` | `ObjectId` | Yes | Primary key |
| `organisation_id` | `ObjectId` | Yes | Ref → `organisations._id` |
| `transaction_id` | `ObjectId` | Yes | Ref → `transactions._id` |
| `rule_code` | `string` | Yes | Deterministic rule ID (e.g., `PO_INV_QTY_MISMATCH`) |
| `discrepancy_type` | `string` | Yes | `missing`, `mismatch`, `arithmetic_error`, `date_conflict`, `duplicate`, `low_confidence` |
| `severity` | `string` | Yes | `high`, `medium`, `low` |
| `source_document_ids` | `array<ObjectId>` | Yes | Linked document IDs |
| `compared_values` | `array<object>` | Yes | Small embedded array: `{ label, document_id, value, page_number }` |
| `explanation` | `string` | Yes | Human-readable reason flagged |
| `status` | `string` | Yes | `open`, `under_review`, `resolved`, `dismissed` |
| `resolution_note` | `string \| null` | No | Reviewer explanation when resolved/dismissed |
| `reviewed_by` | `ObjectId \| null` | No | Ref → `users._id` |
| `reviewed_at` | `date \| null` | No | UTC timestamp |
| `created_at` | `date` (UTC) | Yes | UTC timestamp |
| `updated_at` | `date` (UTC) | Yes | UTC timestamp |

### 5.9 `timeline_events`
**Purpose:** Stores derived chronological events linked to source documents, keeping undated records explicit.

| Field | BSON Type | Req | Notes |
|---|---|---|---|
| `_id` | `ObjectId` | Yes | Primary key |
| `organisation_id` | `ObjectId` | Yes | Ref → `organisations._id` |
| `transaction_id` | `ObjectId` | Yes | Ref → `transactions._id` |
| `event_type` | `string` | Yes | `order`, `dispatch`, `delivery`, `invoice`, `due`, `acceptance`, `payment` |
| `event_date` | `string \| null` | No | ISO `YYYY-MM-DD`; `null` if missing (never invented) |
| `date_status` | `string` | Yes | `verified`, `unverified`, `missing`, `conflict` |
| `description` | `string` | Yes | Short factual description |
| `source_document_id` | `ObjectId \| null` | No | Ref → `documents._id` |
| `page_number` | `int32 \| null` | No | Originating page number when available |
| `sort_order` | `int32` | Yes | Tie-breaker for same-day events |
| `updated_at` | `date` (UTC) | Yes | Last rebuild timestamp |

### 5.10 `evidence_checklists`
**Purpose:** Holds the 1-to-1 configurable readiness checklist for a transaction.

| Field | BSON Type | Req | Notes |
|---|---|---|---|
| `_id` | `ObjectId` | Yes | Primary key |
| `organisation_id` | `ObjectId` | Yes | Ref → `organisations._id` |
| `transaction_id` | `ObjectId` | Yes | Unique Ref → `transactions._id` |
| `transaction_type` | `string` | Yes | Template source (`goods_supply`, `service_delivery`, `other`) |
| `items` | `array<object>` | Yes | Embedded items: `{ category, required, state, document_ids, discrepancy_ids }` where `state` ∈ `available`, `missing`, `mismatch`, `needs_review` |
| `disclaimer` | `string` | Yes | Standard non-legal-sufficiency notice |
| `last_evaluated_at` | `date` (UTC) | Yes | UTC evaluation timestamp |

### 5.11 `audit_logs`
**Purpose:** Immutable, append-only history of critical user and system actions.

| Field | BSON Type | Req | Notes |
|---|---|---|---|
| `_id` | `ObjectId` | Yes | Primary key |
| `organisation_id` | `ObjectId` | Yes | Ref → `organisations._id` |
| `transaction_id` | `ObjectId \| null` | No | Ref → `transactions._id` when applicable |
| `actor_user_id` | `ObjectId` | Yes | Ref → `users._id` |
| `action_type` | `string` | Yes | e.g., `user_registered`, `transaction_created`, `document_uploaded`, `category_updated`, `field_confirmed`, `field_overridden`, `discrepancy_updated`, `evidence_pack_exported` |
| `target_entity` | `string` | Yes | Collection/entity name |
| `target_id` | `ObjectId` | Yes | ID of modified entity |
| `previous_value` | `object \| null` | No | Small snapshot before change |
| `new_value` | `object \| null` | No | Small snapshot after change |
| `note` | `string \| null` | No | Optional human reason |
| `created_at` | `date` (UTC) | Yes | UTC timestamp (append-only) |

---

## 7. Embedding vs Referencing Decisions

| Structure | Strategy | Justification |
|---|---|---|
| `extracted_fields` inside `documents` | **Referenced** (separate collection) | Allows direct per-field updates, independent indexing, cross-document matching queries, and avoids 16 MB document bloat on multi-page invoices. |
| `discrepancies` inside `transactions` | **Referenced** | Supports status filtering, pagination, and audit updates without locking the parent transaction doc. |
| `compared_values` inside `discrepancies` | **Embedded** | Bounded small array (usually 2–4 items) always read together with the discrepancy explanation. |
| `items` inside `evidence_checklists` | **Embedded** | Fixed small array (4–7 document categories) always fetched and replaced atomically on evaluation. |
| `audit_logs` inside entities | **Referenced** (append-only collection) | Preserves immutability and supports fast chronological inspection across a transaction or organisation. |
| Original file bytes | **External private storage** | Prevents MongoDB bloat; guarantees immutability and clean backup separation. |

---

## 8. Indexing Strategy & 9. Unique Constraints

| Collection | Index Keys | Options | Purpose |
|---|---|---|---|
| `users` | `{ email: 1 }` | `unique: true` | Prevent duplicate login emails; fast sign-in lookup |
| `users` | `{ organisation_id: 1, role: 1 }` | — | Tenant user listing |
| `buyers` | `{ organisation_id: 1, name: 1 }` | — | Buyer listing & search within tenant |
| `buyers` | `{ organisation_id: 1, gstin: 1 }` | `sparse: true` | Quick GSTIN lookup when provided |
| `transactions` | `{ organisation_id: 1, created_at: -1 }` | — | Dashboard recent transactions |
| `transactions` | `{ organisation_id: 1, status: 1, updated_at: -1 }` | — | Status-filtered transaction workspace lists |
| `transactions` | `{ organisation_id: 1, buyer_id: 1 }` | — | Buyer transaction history |
| `documents` | `{ organisation_id: 1, transaction_id: 1, uploaded_at: -1 }` | — | Transaction document listing |
| `documents` | `{ organisation_id: 1, sha256_hash: 1 }` | — | Exact duplicate file detection |
| `documents` | `{ organisation_id: 1, transaction_id: 1, category: 1 }` | — | Checklist & matching queries |
| `extracted_fields` | `{ organisation_id: 1, document_id: 1, field_name: 1 }` | — | Retrieve document fields |
| `extracted_fields` | `{ organisation_id: 1, transaction_id: 1, review_status: 1 }` | — | Filter `needs_review` items quickly |
| `payment_entries` | `{ organisation_id: 1, transaction_id: 1, payment_date: 1 }` | — | Payment balance & timeline queries |
| `discrepancies` | `{ organisation_id: 1, transaction_id: 1, status: 1, severity: 1 }` | — | Discrepancy dashboard filtering |
| `timeline_events` | `{ organisation_id: 1, transaction_id: 1, event_date: 1, sort_order: 1 }` | — | Chronological timeline ordering |
| `evidence_checklists` | `{ organisation_id: 1, transaction_id: 1 }` | `unique: true` | Enforce 1-to-1 checklist per transaction |
| `audit_logs` | `{ organisation_id: 1, transaction_id: 1, created_at: -1 }` | — | Transaction audit trail retrieval |

---

## 10. Data Validation

- **Application Layer (Primary):** FastAPI + Pydantic v2 validates every write, enum value, GSTIN format (optional), date string (`YYYY-MM-DD`), non-negative `Decimal` amounts, and LLM output schemas before persistence.
- **Database Layer (Defense-in-Depth):** Optional MongoDB `$jsonSchema` validators may enforce required fields (`organisation_id`, `created_at`, allowed status enums) during database initialization (`scripts/init_db.py`).

---

## 11. Tenant Isolation & 12. Audit Logging

- **Query Scoping Rule:** Every repository helper accepts `organisation_id: ObjectId` as a mandatory parameter extracted from the verified JWT — never omitted, never taken from client input.
- **Cross-Reference Checks:** Creating a `transaction` verifies `buyers` matches `{ _id: buyer_id, organisation_id }`; uploading a `document` verifies `transactions` matches `{ _id: transaction_id, organisation_id }`.
- **Append-Only Audit Trail:** `audit_logs` has **no update or delete endpoints** in the application API. Every human override, confirmation, category change, discrepancy status update, and PDF export writes one document.

---

## 13. Data Lifecycle and Retention

- **MVP Synthetic Data:** Internship demos use strictly synthetic/redacted documents (`BR-012`).
- **Archiving:** Transactions move to `status: archived` rather than hard-deleting evidence during normal workflows.
- **Deletion Requests:** Post-MVP tenant deletion removes private storage files first, then deletes tenant-scoped documents inside MongoDB in reverse dependency order, recording only minimal non-PII completion metadata where required.

---

## 14. Sample MongoDB Documents

*(Fictional demo data matching the README `INV-104 | ABC Industries | ₹2,40,000` scenario.)*

### `transactions` sample
```json
{
  "_id": { "$oid": "676500000000000000000104" },
  "organisation_id": { "$oid": "676500000000000000000001" },
  "buyer_id": { "$oid": "676500000000000000000050" },
  "invoice_reference": "INV-104",
  "transaction_type": "goods_supply",
  "currency": "INR",
  "expected_amount": { "$numberDecimal": "240000.00" },
  "summary_invoice_total": { "$numberDecimal": "240000.00" },
  "summary_total_paid": { "$numberDecimal": "100000.00" },
  "summary_balance_due": { "$numberDecimal": "140000.00" },
  "status": "discrepancies_open",
  "notes": "Synthetic demo pack for INV-104",
  "owner_user_id": { "$oid": "676500000000000000000010" },
  "created_at": { "$date": "2026-12-20T09:00:00Z" },
  "updated_at": { "$date": "2026-12-20T10:15:00Z" }
}
```

### `extracted_fields` sample
```json
{
  "_id": { "$oid": "676500000000000000000301" },
  "organisation_id": { "$oid": "676500000000000000000001" },
  "transaction_id": { "$oid": "676500000000000000000104" },
  "document_id": { "$oid": "676500000000000000000201" },
  "field_name": "total_amount",
  "extracted_value": { "$numberDecimal": "240000.00" },
  "override_value": null,
  "value_type": "decimal",
  "page_number": 1,
  "extraction_method": "llm_structured",
  "confidence_score": 0.96,
  "review_status": "confirmed",
  "reviewed_by": { "$oid": "676500000000000000000010" },
  "reviewed_at": { "$date": "2026-12-20T10:05:00Z" },
  "created_at": { "$date": "2026-12-20T09:30:00Z" },
  "updated_at": { "$date": "2026-12-20T10:05:00Z" }
}
```

### `discrepancies` sample
```json
{
  "_id": { "$oid": "676500000000000000000401" },
  "organisation_id": { "$oid": "676500000000000000000001" },
  "transaction_id": { "$oid": "676500000000000000000104" },
  "rule_code": "PO_INV_QTY_MISMATCH",
  "discrepancy_type": "mismatch",
  "severity": "high",
  "source_document_ids": [
    { "$oid": "676500000000000000000200" },
    { "$oid": "676500000000000000000201" }
  ],
  "compared_values": [
    { "label": "PO Quantity", "document_id": { "$oid": "676500000000000000000200" }, "value": "100", "page_number": 1 },
    { "label": "Invoice Quantity", "document_id": { "$oid": "676500000000000000000201" }, "value": "120", "page_number": 1 }
  ],
  "explanation": "Invoice quantity (120) exceeds Purchase Order quantity (100) by 20 units.",
  "status": "open",
  "resolution_note": null,
  "reviewed_by": null,
  "reviewed_at": null,
  "created_at": { "$date": "2026-12-20T10:10:00Z" },
  "updated_at": { "$date": "2026-12-20T10:10:00Z" }
}
```

---

## 15. Representative Query Examples

- **List tenant transactions with open discrepancies (newest first):**
  ```javascript
  db.transactions.find(
    { organisation_id: ObjectId(orgId), status: "discrepancies_open" }
  ).sort({ updated_at: -1 }).limit(20)
  ```
- **Check exact duplicate file inside an organisation:**
  ```javascript
  db.documents.findOne({
    organisation_id: ObjectId(orgId),
    sha256_hash: fileHash
  })
  ```
- **Fetch all `needs_review` extracted fields for a transaction:**
  ```javascript
  db.extracted_fields.find({
    organisation_id: ObjectId(orgId),
    transaction_id: ObjectId(txId),
    review_status: "needs_review"
  })
  ```
- **Fetch chronological timeline events:**
  ```javascript
  db.timeline_events.find({
    organisation_id: ObjectId(orgId),
    transaction_id: ObjectId(txId)
  }).sort({ event_date: 1, sort_order: 1 })
  ```

---

## 16. Data Consistency and Integrity

- **Monetary Precision:** Python converts `Decimal128` ↔ `decimal.Decimal` explicitly; API serializes monetary values as fixed-scale decimal strings (e.g., `"240000.00"`) so JSON parsers never lose precision.
- **No Floating-Point Math:** `double` is used solely for non-authoritative `confidence_score` (`0.0`–`1.0`).
- **Atomic Checklist Replacement:** Checklist evaluation updates the single `evidence_checklists` document per transaction atomically.
- **No Destructive Re-Extraction:** Re-extraction inserts or updates only `unverified`/`needs_review` records; `confirmed` and `corrected` records are preserved intact.

---

## 17. Future Database Improvements

1. Add MongoDB multi-document transactions (on replica sets / Atlas) when updating overrides + audit logs + transaction summaries together.
2. Add optional TTL indexes for temporary export caches or expired reset tokens (if introduced post-MVP).
3. Add text/Atlas Search indexes on buyer names and invoice references when transaction volume grows significantly.
4. Implement formal automated backup and point-in-time recovery policies prior to real customer pilots.

---

*End of Database Design — InvoiceProof AI (v1.0 MVP Baseline).*
