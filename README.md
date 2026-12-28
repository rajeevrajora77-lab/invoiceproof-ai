<p align="center">
  <a href="https://rajora.live/">
    <strong>RAJORA AI</strong>
  </a>
  <br />
  <em>Intelligence, engineered for the real world.</em>
  <br /><br />
  <a href="https://rajora.live/"><img src="https://img.shields.io/badge/RAJORA_AI-Official_Website-0B1F3A?style=for-the-badge" alt="Rajora AI Official Website" /></a>
  <a href="https://tools.guide.rajora.live/"><img src="https://img.shields.io/badge/RAJORA_AI-Tool_Guide-0E8F85?style=for-the-badge" alt="Rajora AI Tool Guide" /></a>
</p>

<h1 align="center">InvoiceProof AI</h1>
<h3 align="center">Transaction Evidence Intelligence for Indian MSMEs</h3>

<p align="center">
  <strong>Turn scattered transaction documents into one structured, traceable evidence dossier.</strong>
  <br />
  A product initiative by <a href="https://rajora.live/"><strong>Rajora AI</strong></a>
</p>

<p align="center">
  <a href="https://rajora.live/">Company Website</a> •
  <a href="https://tools.guide.rajora.live/">AI & Developer Tools</a> •
  <a href="https://github.com/rajeevrajora77-lab">GitHub</a> •
  <a href="mailto:hello@rajora.live">Contact Rajora AI</a>
</p>

---

## Overview

**InvoiceProof AI** is an evidence-intelligence workflow designed for Indian micro, small and medium enterprises (MSMEs), especially B2B suppliers, manufacturers, distributors and service providers.

Business transactions often leave evidence scattered across purchase orders, invoices, delivery challans, contracts, acceptance records, emails, messaging apps and payment records. When a payment is delayed or a transaction is questioned, teams may have to search across these sources to understand what happened.

InvoiceProof AI aims to bring those records together in a single transaction workspace. It helps users organise documents, extract important fields with source references, compare related records, identify missing or conflicting information, review a transaction timeline and export a review-ready evidence pack.

> **Product thesis:** Prepare and understand transaction evidence as business happens—before a payment delay becomes a dispute.

This repository is the development workspace for the InvoiceProof AI MVP challenge by Rajora AI.

## The Problem

A supplier may need to establish what was ordered, what was delivered, what was invoiced and what has been paid. The supporting information may be spread across multiple files and systems.

Common challenges include:

- Purchase orders, invoices, delivery records and payment confirmations stored separately.
- Differences in buyer details, PO references, item descriptions, quantities, dates, tax values or totals.
- Missing, unreadable, duplicated or incomplete supporting records.
- Difficulty tracing an extracted value back to the original document and page.
- Time-consuming preparation of a clear transaction history for internal review or professional consultation.

InvoiceProof AI focuses on the evidence-coordination layer. It is **not** intended to replace accounting, billing, receivables or official dispute-resolution systems.

## Core Capabilities

The MVP is planned around the following workflow:

| Module | Purpose |
|---|---|
| Transaction workspace | Create a buyer and a unique transaction/case record. |
| Document intake | Upload and organise purchase orders, invoices, delivery challans, contracts, acceptance records and payment proof. |
| AI-assisted extraction | Propose structured fields such as buyer/seller details, GSTIN, references, dates, item descriptions, quantities, taxable values, taxes and totals. |
| Cross-document matching | Compare PO vs invoice, invoice vs delivery record, and payment entries vs outstanding balance. |
| Discrepancy review | Highlight mismatches, duplicates, missing fields and low-confidence extraction for human review. |
| Evidence timeline | Present order, dispatch, delivery, invoice and payment events in date order with source links. |
| Evidence checklist | Show records as Available, Missing, Mismatch or Needs review, with configurable requirements for each transaction. |
| Communication copilot | Draft editable clarification and payment-follow-up messages. Users must review and approve every message. |
| Evidence pack export | Generate a PDF summary and document index for internal review or professional consultation. |

## How It Works

1. **Create a transaction** — Set up the supplier/buyer context and transaction record.
2. **Add documents** — Upload the relevant PO, invoice, delivery, contract, acceptance and payment files.
3. **Extract information** — Review proposed fields along with their source document, page reference and confidence metadata.
4. **Compare records** — Run deterministic checks to identify differences in references, dates, quantities, values and payment balances.
5. **Review the timeline** — Confirm the order of key transaction events and inspect the source behind each event.
6. **Export the evidence pack** — Produce a chronological summary, discrepancy log and document index while preserving original documents separately.

## Suggested Technology Architecture

The assignment brief proposes the following implementation. These are **recommended architecture choices**, not a claim that every component is already implemented in this repository.

| Layer | Suggested technology | Responsibility |
|---|---|---|
| Web client | React, Vite, Tailwind CSS | Responsive workspace, upload flow, review screens and dashboard |
| API and authentication | Node.js, Express, JWT | Tenant-aware APIs, validation, role checks and audit events |
| File storage | Private object storage | Secure storage of original documents |
| Extraction | PDF text parser and OCR for scanned files | Text extraction and page references |
| AI structuring | Groq or OpenRouter with schema-constrained output | Document classification and structured field proposals |
| Validation engine | Deterministic TypeScript logic | Comparisons, arithmetic, duplicate checks and thresholds |
| Database | MongoDB | Organisations, transactions, documents, extracted fields, checks and audit logs |
| Export | Server-side PDF generation | Review-ready dossier and document index |

**What this repository uses instead:** the backend is Python 3.11 with FastAPI, and the validation
engine is deterministic Python, not Node.js, Express and TypeScript. The reasons are in the
[architecture document](docs/technical/architecture.md). Files are kept on a private local disk, and
object storage is not set up yet.

### Data model direction

The proposed core entities are:

`Organisation`, `User`, `Buyer`, `Transaction`, `Invoice`, `Document`, `ExtractedField`, `PaymentEntry`, `Discrepancy`, `TimelineEvent`, `EvidenceChecklist` and `AuditLog`.

Each extracted field should retain its value, source document ID, page number (when available), extraction method, confidence score, review status and reviewer timestamp.

## AI, Accuracy and Traceability Principles

InvoiceProof AI is designed around explainable, reviewable outputs:

- Use structured AI output and validate it against a schema before saving.
- Never invent missing dates, names, amounts, acceptance or delivery evidence. Represent unavailable information as `null` or `Not found` and flag it for review.
- Preserve original uploaded documents. Store corrections as user-reviewed overrides with an audit trail.
- Use deterministic application code—not an LLM—as the source of truth for financial arithmetic and reconciliation.
- Display the originating document and page beside important extracted facts and discrepancies.
- Treat confidence as a review aid, not a guarantee of correctness.
- Keep a human reviewer in control of corrections, outbound messages and evidence-pack decisions.

## Privacy and Security

The internship prototype should use synthetic or properly redacted documents. Real customer invoices, bank statements or GST records must not be uploaded without documented permission.

The intended baseline includes:

- Authentication and organisation-level access isolation.
- Private file storage, HTTPS and least-privilege access.
- Access, export and correction audit events.
- Defined document retention and deletion behaviour.
- Review of external AI provider data-handling terms and appropriate user consent.
- Redaction of personal or sensitive information that is not required for the task.

### Explicit MVP boundaries

The MVP does **not** include:

- Bank-account linking or bank API integrations.
- GST portal scraping.
- Aadhaar data collection.
- Automatic legal notices, legal conclusions or case filing.
- Automatic messages to buyers.
- A lending marketplace or accounting/billing replacement.

The product may point users to relevant official processes, but eligibility, procedure and legal strategy require independent verification.

## Market and Product Positioning

InvoiceProof AI is intended to complement existing accounting, receivables and dispute-resolution systems—not duplicate them.

Its proposed differentiation is continuous, pre-dispute transaction preparation through:

1. Cross-document linking across a transaction.
2. Field-level source provenance and human review.
3. Deterministic comparisons and balance checks.
4. Configurable evidence completeness tracking.
5. Portable, chronological evidence output.

The market problem is a hypothesis to validate with real MSMEs. National delayed-payment statistics do not, by themselves, prove demand for this particular product.

## 14-Day MVP Build Plan

| Days | Focus | Expected outcome |
|---|---|---|
| 1–2 | Customer discovery | Interview 10 MSME owners/operators and document workflows, pain points and willingness to pilot. |
| 3 | Scope and UX | Select one validated segment, define the user journey and prepare clickable UI/architecture notes. |
| 4–5 | Core application | Authentication, transaction workspace, upload flow and secure storage. |
| 6–7 | Document extraction | PDF/image parsing, OCR where needed, schema-based extraction and source metadata. |
| 8–9 | Matching engine | PO/invoice/delivery/payment comparisons and discrepancy flags. |
| 10 | Evidence view | Transaction timeline, completeness checklist and human-review states. |
| 11 | Communication copilot | Editable clarification and follow-up drafts; no automatic sending. |
| 12 | Evidence export | PDF dossier with summary, chronology, findings and document index. |
| 13 | QA and hardening | Functional tests, priority fixes, permission review and output verification. |
| 14 | Deployment and demo | Live MVP, repository documentation, demo video and final presentation. |

## Definition of Done

The internship MVP submission is expected to include:

- A working, responsive web application with a live deployment.
- A GitHub repository with readable code, setup instructions and an environment-variable example.
- At least **6 synthetic transaction packs** and **30 sample documents** across supported types.
- At least **15 functional test cases**, including negative, missing-data and low-confidence cases.
- An extraction accuracy report against manually labelled sample data, including exact-match rates for key fields and known failure patterns.
- Architecture diagram, API notes, data model and basic threat/privacy checklist.
- A short end-to-end demo video and final product presentation.
- A customer discovery summary with interview themes, contradictory evidence and a Go/No-Go recommendation.

### Customer validation gate

Proceed to the full MVP only if at least **5 of 10 interviewees** independently describe recurring document-coordination or evidence-preparation pain, and at least **3** agree to test a prototype using synthetic or properly redacted documents. Record negative and disconfirming feedback as carefully as positive feedback.

## Illustrative Demo Scenario

**Fictional transaction:** Invoice INV-104 | ABC Industries | ₹2,40,000

The PO and invoice are available, and a delivery challan is uploaded. InvoiceProof AI should flag a quantity difference between the PO and invoice and identify a payment entry that has not been confidently matched. The reviewer checks the original files before correcting or confirming any field.

All names, values and records in this example are fictional and for prototype demonstration only.

## Getting Started

You need Python 3.11, Node.js 20.19 or newer (or 22.12 or newer), and MongoDB, local or on Atlas.

1. Set up and start the API: [backend/README.md](backend/README.md).
2. Start the web client: [frontend/README.md](frontend/README.md).
3. Try it with the made-up documents in `sample-data/packs/`.

Working now: sign-in, buyers and transactions, document upload, AI extraction with human review,
matching of purchase orders, invoices, delivery challans and payment proofs, the evidence checklist,
and the Evidence Pack PDF. Not built yet: the timeline screen, the communication copilot and
spreadsheet extraction. Both README files list the known limitations.

When contributing or running the application, follow these principles:

1. Use synthetic or properly redacted sample documents.
2. Never commit API keys, credentials, customer records or private documents.
3. Keep secrets in environment variables and provide only safe example placeholders in `.env.example`.
4. Preserve source references and human-review states in extracted data.
5. Add tests for missing, conflicting, duplicate and low-quality document inputs.

## Project Status

**Stage:** MVP development / internship build challenge  
**Build duration:** 14 calendar days  
**Primary users:** Indian B2B suppliers, manufacturers, distributors and service providers  
**Product owner:** Rajora AI

Unless [Getting Started](#getting-started) lists a feature as working now, this README describes the intended MVP scope and architecture. It does not confirm that a feature is implemented or production-ready.

## Disclaimer

InvoiceProof AI is an organisational and evidence-review aid. It does not provide legal, tax, accounting or financial advice; determine legal sufficiency; guarantee payment recovery; or replace lawyers, accountants or official dispute-resolution channels. Evidence requirements depend on the transaction, contract, facts and applicable law. Users remain responsible for reviewing source documents and deciding how to use an exported evidence pack.

## About Rajora AI

**Rajora AI** is an AI-first technology company building practical AI products, agentic workflows and digital infrastructure for real-world use cases.

**Official Rajora AI links:**

- **Company website and product ecosystem:** [https://rajora.live](https://rajora.live)
- **Rajora AI Tool Guide:** [https://tools.guide.rajora.live](https://tools.guide.rajora.live)
- **GitHub organisation / developer profile:** [https://github.com/rajeevrajora77-lab](https://github.com/rajeevrajora77-lab)
- **Email:** [hello@rajora.live](mailto:hello@rajora.live)

Visit the [Rajora AI website](https://rajora.live) to explore the company's current products, platforms and projects.

**Prepared by:** Er. Rajeev Rajora  
**Role:** Founder & AI Infrastructure Architect, Rajora AI

---

<p align="center">
  <a href="https://rajora.live/"><strong>RAJORA AI</strong></a><br />
  <em>Intelligence, engineered for the real world.</em><br />
  <sub>Build something that solves a real business problem.</sub><br /><br />
  <a href="https://rajora.live/">Website</a> •
  <a href="https://tools.guide.rajora.live/">Tool Guide</a> •
  <a href="mailto:hello@rajora.live">Contact</a>
</p>
