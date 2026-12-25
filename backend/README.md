# InvoiceProof AI backend

FastAPI and MongoDB service. It covers `API-001` to `API-030`, `API-033` and `API-034` of
[the API design](../docs/technical/api-design.md): health check, registration, login, buyers,
transactions, document upload, AI extraction, review, matching of documents and payments, and the
Evidence Pack PDF. The timeline (`API-031`) and message drafts (`API-032`) are not built yet.

## Run it on Windows (PowerShell)

You need Python 3.11 and a MongoDB server, either installed locally or on Atlas.

```powershell
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Paste the printed value into `.env` as `JWT_SECRET_KEY`. If you use Atlas, set `MONGODB_URI` too.
Then start the server:

```powershell
uvicorn app.main:create_app --factory --reload
```

Open <http://localhost:8000/docs> to try the API. Indexes are created at startup, or on their
own with `python -m scripts.init_db`.

## Set up AI extraction

Everything else works without this step.

1. Create an API key at [Groq](https://console.groq.com/keys) or
   [OpenRouter](https://openrouter.ai/keys).
2. Add these lines to `.env`, then restart the server:

   ```
   AI_PROVIDER=groq
   AI_API_KEY=your-key
   AI_MODEL=openai/gpt-oss-120b
   ```

3. To read scans and photos too, download the language file and add `TESSDATA_DIR=tessdata` to
   `.env`. Tesseract itself does not need to be installed.

   ```powershell
   mkdir tessdata
   Invoke-WebRequest https://github.com/tesseract-ocr/tessdata_fast/raw/main/eng.traineddata -OutFile tessdata/eng.traineddata
   ```

Try it with the made-up invoices in `sample-data/invoices/`. `python -m scripts.make_sample_invoices`
creates them again. To try matching, upload the three files of one folder in `sample-data/packs/`
with the right categories: `1-clean` has no problems, and `2-quantity-mismatch` has an invoice for 120
bolts when 100 were ordered and delivered. `3-part-payment` and `4-unmatched-payment` also have a
payment proof: one pays 58,000 of 1,18,000, the other pays another invoice
(`python -m scripts.make_sample_packs`). Create the
transaction with the buyer "ABC Industries". The text of an extracted document is sent to the AI service, so use synthetic
documents only.

## Tests

```powershell
pytest
ruff check .
ruff format --check .
```

Tests need no database: they use `mongomock`, an in-memory substitute. To run them against a real
server, set `TEST_MONGODB_URI` first. Each test uses its own temporary database and drops it.

```powershell
$env:TEST_MONGODB_URI = "mongodb://localhost:27017"; pytest
```

The OCR test is skipped unless `TEST_TESSDATA_DIR` names a folder with `eng.traineddata`. No test
calls a real AI service.

## Layout

| Path | Contents |
|---|---|
| `app/main.py` | App factory |
| `app/core/` | Settings, errors, logging, passwords and tokens |
| `app/db/` | MongoDB client, indexes, organisation-scoped repository |
| `app/api/` | Routes and shared dependencies |
| `app/schemas/` | Request and response models |
| `app/processing/` | File type checks, PDF text and OCR |
| `app/ai/` | AI service adapter and one prompt for each kind of document |
| `app/validation/` | Parsing, arithmetic, review and matching rules, without AI |
| `app/storage/` | Private file storage |
| `app/export/` | Layout and fonts of the Evidence Pack PDF |
| `app/services/` | Business rules and audit trail |

## Choices the design documents left open

- Database driver: `PyMongo`, used from synchronous routes.
- Password hashing: Argon2. Passwords need 10 to 128 characters, with a letter and a number or symbol.
- An archived transaction cannot be edited (`400 TRANSACTION_ARCHIVED`).
- Uploaded files are kept in `backend/storage/`, which Git ignores. `STORAGE_ROOT` changes this.
- A file is never overwritten. Every open or download compares its SHA-256 with the one saved at
  upload, and refuses the file if they differ.
- `audit_logs` records who uploaded (`document_uploaded`), opened (`document_viewed`) and downloaded
  (`document_downloaded`) each file.
- `duplicate_detected` means the same bytes appear more than once in the organisation.
- Changing the transaction type switches the evidence checklist template.

### Extraction

- The AI only copies printed text. Python then looks for that text in the document, and drops the
  value if it is not there. Python also converts it to a number or date and finds the page.
- All arithmetic is done in Python. `tax_amount` is CGST + SGST or IGST when no tax total is printed.
  Its `extraction_method` is then `computed`.
- `extracted_fields` has three fields that the database design does not list: `source_text` (as
  printed), `review_reasons` and `extraction_run_id`.
- `extraction_runs` is a new collection. It keeps every attempt, with the text that was read and the
  AI's raw answer.
- Numeric dates are read day first: `05-12-2026` is 5 December.
- Emails, UPI IDs, and phone, account, IFSC, PAN and Aadhaar numbers are removed from the text before
  it is sent to the AI service, with or without a label (`app/ai/redaction.py`). When a number could
  be private or not, it is removed, and the field it might have been is flagged for review.
- A value that is printed but looks wrong is kept and flagged: seller and buyer swapped or the same, a
  PO number as the invoice number, a due, PO or delivery date as the invoice date, a lost minus
  sign, or a tax rate taken as an amount (`app/validation/suspicion.py`).
- The rows are added up and compared with the taxable amount, or with the total when the rows include
  tax. Printed discounts, charges and round-off can explain a difference. Missing and repeated rows
  are flagged too. Without a known tax, the totals are checked only against the tax lines that are
  printed, and nothing is flagged if there are none (`app/validation/printed_totals.py`).
- Minus signs, brackets, `(-)` and `Cr` make an amount negative. An amount with an unclear sign, such
  as `--500`, is not read. A total below zero is kept and flagged.
- A tax that is printed at several rates without one total stays empty and is flagged.
- `POST /documents/{id}/extract` answers `409 ALREADY_EXTRACTED` for a finished document, unless
  `force_reextract` is true. Fields marked `confirmed` or `corrected` are never replaced.
- A failed save marks the document as `failed`. An attempt that is still `processing` after 5 minutes
  was cut off, for example by a restart. The API then reports it as `failed`, and it can be started
  again.
- When the AI service is busy, over its usage limit or not answering, the request is sent up to 3
  times. The wait is the one the service asks for in `Retry-After`, or else a few seconds that
  double each time. No attempt starts more than 2 minutes after the first. If the limit lasts
  longer, the document gets `extraction_deferred` at once, and **Try again** stays available.
- Each request sets its own output limit: at least 3,072 tokens, and more for a longer document. If
  the service says that an answer was cut off, it is asked for again, with less reasoning on GPT-OSS
  models or a higher limit on others. If that is cut off too, the document is marked `failed`
  (`AI_RESPONSE_INCOMPLETE` in `extraction_runs`), nothing is saved from it, and **Try again** stays
  available.
- OpenRouter requests ask for companies that do not collect the data they receive.

- Purchase orders and delivery challans are extracted in the same way as invoices, with their own
  prompt and fields (`app/validation/document_fields.py`). A challan has no amounts. A PO number that
  an invoice or challan does not print is not flagged.
- A document keeps `extracted_category`. If its category changes later, it can be extracted again
  without `force_reextract`, and its old fields are not used.
- Payment proofs are extracted too: date, amount, method, the invoice they mention, and the UTR or
  other reference number. The reference looks like a bank account number, so `redaction.py` removes
  it before the text goes to the AI service, and nothing in that filter was relaxed. Python reads the
  reference on the server instead, next to its label (`app/validation/payment_reference.py`). Without
  a known label, or with two different references, the field is flagged for review.
- Invoices that were extracted before `po_number` existed need **Extract again** once.

### Confirm and correct (API-023 and API-024)

- `POST /api/v1/extracted-fields/{field_id}/confirm` accepts the AI's value. The body is optional:
  `note` and `extraction_run_id`. An empty field can be confirmed too: "not printed on this invoice".
- `PATCH /api/v1/extracted-fields/{field_id}/correct` takes `override_value`, `note` and
  `extraction_run_id`. A `null` value rejects the field and needs a `note`.
- `extracted_value`, `source_text`, `page_number`, `confidence_score` and `review_reasons` are never
  changed by a review. The correction is kept in `override_value`, and `effective_value` shows it.
- Typed values are checked on the server by field type, with `422 INVALID_VALUE`: text 1 to 500
  characters, GSTIN format for GSTIN fields, dates as `YYYY-MM-DD`, amounts as decimal strings with at
  most 2 decimals (negative allowed, for credit notes), and 1 to 300 line-item rows with a
  description each.
- A field of another organisation answers `404`, an archived transaction `400`, a document being
  extracted `409 EXTRACTION_IN_PROGRESS`. If `extraction_run_id` is not the field's current one, or the
  field changed while it was being saved, the answer is `409 FIELD_CHANGED` and nothing is saved.
- Each review writes `extracted_field_confirmed` or `extracted_field_corrected` to `audit_logs`,
  with the old and new status and values and the note. If that write fails, the review is undone.
- A repeat extraction never replaces a confirmed or corrected field, its override or its reviewer.
- Reviews do not change the document's status. The screen counts the fields that still need review.

### Matching (API-025 to API-030)

- `POST /transactions/{id}/match` compares the PO with the invoice, and the invoice with all challans
  together. The rules are plain Python in `app/validation/matching.py`. The AI takes no part.
- A check ends as `matching`, `missing`, `conflicting`, `duplicate` or `uncertain`. A field that needs
  review is never counted as matching. A match on values that nobody confirmed says so.
- Corrected values are used instead of the AI's values. After a corrected CGST, SGST or IGST the tax
  is added up again.
- Tolerance: `ROUNDING_TOLERANCE_INR` for amounts, ₹0.01 for unit prices, none for quantities.
- High severity: billed more than ordered, delivered less than billed, an item that was not ordered
  or not delivered, another unit price, a wrong reference number or GSTIN, a missing required document.
  Billing or delivering in parts is medium. A total that differs because an item differs is medium.
- Items are paired by description. An equal description is a pair. A similar one is only suggested as
  `uncertain`, and different sizes such as M8 and M10 are never paired.
- Nothing is chosen between two invoices or two POs: they are reported and not compared. Two different
  files with one challan number are not added up. An identical file is counted once.
- A challan that is dated after the invoice is not flagged. A PO that is dated after them is.
- A run can be repeated. It never closes a discrepancy: one that is gone gets
  `found_in_last_run: false`. A closed one opens again only if its values changed.
- `PATCH /discrepancies/{id}` needs a note for `resolved` and `dismissed`. With an old `version` it
  answers `409 DISCREPANCY_CHANGED`. Each decision is in `audit_logs`, and is undone if that fails.
- `is_stale` in the summary means that a document, field or buyer changed after the run.
- A payment counts only if its invoice number is this invoice's. An equal amount alone proves nothing:
  a proof that names no invoice is `uncertain` until a person enters the number in its fields. One for
  another invoice is an unmatched payment (high) and is not counted.
- The due amount is the invoice total minus the payments, within `ROUNDING_TOLERANCE_INR`. Part payment
  is medium, because it can be TDS, and paying too much is high. A payment before the invoice date is
  low, because it can be an advance.
- Two files with the same payment reference are not added up. Neither are two with the same amount and
  date when a reference is missing.
- The paid and due amounts are `null`, never zero, when there is no proof for this invoice, or a proof
  or its values are still in doubt.
- The transaction is `discrepancies_open` while a problem is open. Without one it is
  `ready_for_export`, also when nothing is paid yet, and it goes back to `in_review` when a document,
  a field or the transaction type changes.
- Results from before payments were checked are shown as out of date. Run the checks again.

### Evidence Pack (API-033 and API-034)

- PDF library: ReportLab, because it needs no system libraries on Windows. The DejaVu Sans fonts are in
  `app/export/fonts/`, because the built-in fonts have no rupee sign.
- `POST /transactions/{id}/evidence-pack` works in every status, also when archived. The first page
  says how many problems are open, whether the checks are out of date, and how many values nobody
  reviewed. While a document is being extracted it answers `409 EXTRACTION_IN_PROGRESS`.
- `ready_for_export` does not mean paid or reviewed. The amount still due is printed, or "Not known".
- Each export is a new private file. The new collection `evidence_packs` records it, and
  `GET .../evidence-pack/download` returns the newest one after checking its SHA-256.
- `audit_logs` gets `evidence_pack_exported` and `evidence_pack_downloaded`. An export whose audit
  entry fails is removed again.
- The full payment reference (UTR) is printed, so share the PDF with care.
- The AI's confidence is left out, because it is not a safety signal.

## Known limitations

- The Evidence Pack prints Latin letters only. Names in Indian scripts appear as empty boxes, and the
  PDF says so. The original files are not affected.
- The organisation's profile cannot be edited yet, so the Evidence Pack shows no GSTIN or address for
  it. The seller and buyer that the invoice names are in a row of their own, with a warning when a
  name differs.
- The timeline is only in the Evidence Pack. `GET /transactions/{id}/timeline` (API-031) and its
  screen are not built yet. Contracts and acceptance records have no date in it.
- Payments are read from their proofs each time. The `payment_entries` collection of the database
  design is not used, and a payment cannot be typed in without a proof.
- The payer and payee of a payment are not compared, and one payment for several invoices cannot be
  split. The same proof used in two transactions is only noticed if it is the same file.
- A change to the buyer marks the checks as out of date, but does not take `ready_for_export` back.
- Units are not stored, so 100 Nos and 100 Kg count as the same quantity.
- Contracts and acceptance records are only checked for being there.
- Invoices, purchase orders, delivery challans and payment proofs are extracted, from PDF, JPG and PNG files of up to
  20 pages. Spreadsheets are not.
- A correction does not change the review reasons or the shown tax total. Run the matching checks to
  see whether the corrected values add up. The review reasons stay as the record of why a field was flagged.
- The screen cannot mark where a value is printed on the page, because positions are not stored.
  Search the "Printed as" text with Ctrl+F in the viewer.
- There is no undo button or history screen for reviews. The history is in `audit_logs`.
- Groq retry and usage limit: a cut-off answer and its retry can together exceed 8,000 tokens a
  minute. Waiting for that limit uses up the same 3 attempts, so a person may have to press
  **Try again**. No data is lost.
- The checks for wrong values rely on what is printed around them, so some wrong values still pass. A
  person has to check every field.
- A plain "Date" next to a wide gap counts as the invoice date, even when it belongs to the PO number
  before it. A missing row is found only if the taxable amount or the row numbers show it.
- The invoice and its answer must fit in the AI account's tokens per minute. With Groq's 8,000 that is
  roughly 80 to 90 rows. A longer invoice is refused with a message, and nothing is saved.
- The AI's confidence is not a safety signal. It is often 1.0 for wrong values.
- Names and postal addresses are sent to the AI service, and so is the PAN inside a GSTIN. An account
  number of 8 digits or fewer is removed only when it has a label, because HSN codes look the same.
- The fields of one document are not saved in one database transaction. If a repeat extraction fails
  while saving, old and new values can be mixed until it is tried again. The document says so.
- Files are not scanned for viruses.
- Local storage is lost on hosts with a temporary disk. Use a persistent disk or object storage
  there.
- Login has no rate limit. Add one before a public deployment.
- Logout does not revoke the token. It stays valid until it expires (60 minutes by default).
- The audit entry is written just after the change it describes, not in one database transaction.
  If the database fails between the two, the change is saved without its audit entry.
- GSTIN is checked for format only, not for its check digit.
