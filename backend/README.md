# InvoiceProof AI backend

FastAPI and MongoDB service. It covers `API-001` to `API-022` of
[the API design](../docs/technical/api-design.md): health check, registration, login, buyers,
transactions, document upload and AI extraction of invoices.

## Run it on Windows (PowerShell)

You need Python 3.11 and a MongoDB server, either installed locally or on Atlas.

```powershell
cd backend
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
creates them again. The text of an extracted invoice is sent to the AI service, so use synthetic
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
| `app/ai/` | AI service adapter and the invoice prompt |
| `app/validation/` | Parsing, arithmetic and review rules, without AI |
| `app/storage/` | Private file storage |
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

## Known limitations

- Matching and PDF export are not built yet, so the summary totals stay `null` and the discrepancy
  count stays `0`.
- Only invoices are extracted, from PDF, JPG and PNG files of up to 20 pages.
- A correction does not re-run the checks (totals, tax), and a corrected CGST or SGST does not
  recompute the tax total. The review reasons stay as the record of why a field was flagged.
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
