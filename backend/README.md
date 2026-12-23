# InvoiceProof AI backend

FastAPI and MongoDB service. This first part covers `API-001` to `API-019` of
[the API design](../docs/technical/api-design.md): health check, registration, login, buyers,
transactions and document upload.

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

## Layout

| Path | Contents |
|---|---|
| `app/main.py` | App factory |
| `app/core/` | Settings, errors, logging, passwords and tokens |
| `app/db/` | MongoDB client, indexes, organisation-scoped repository |
| `app/api/` | Routes and shared dependencies |
| `app/schemas/` | Request and response models |
| `app/processing/` | File type checks |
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

## Known limitations

- Extraction, matching and PDF export are not built yet, so the summary totals stay `null` and the
  discrepancy count stays `0`.
- Files are not scanned for viruses.
- Local storage is lost on hosts with a temporary disk. Use a persistent disk or object storage
  there.
- Login has no rate limit. Add one before a public deployment.
- Logout does not revoke the token. It stays valid until it expires (60 minutes by default).
- The audit entry is written just after the change it describes, not in one database transaction.
  If the database fails between the two, the change is saved without its audit entry.
- GSTIN is checked for format only, not for its check digit.
