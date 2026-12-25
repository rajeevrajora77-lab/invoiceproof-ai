# InvoiceProof AI frontend

React, Vite and Tailwind CSS. It has registration, sign-in,
the transaction list, the new transaction form and document upload. On a transaction you can extract
invoices, purchase orders, delivery challans and payment proofs with AI, confirm or correct each
field, run the checks, decide about the problems they find, and export the Evidence Pack PDF.

You need Node.js 20.19 or newer (or 22.12 or newer). Start the [backend](../backend/README.md)
first, then run:

```powershell
cd frontend
npm install
npm run dev
```

Open <http://localhost:5173>. Port 5173 is the one the backend allows by default.

Checks: `npm test`, `npm run lint`, `npm run build`.

## Known limitations

- There is no timeline screen and no message drafting yet.
- On narrow screens the table of extracted fields has to be scrolled sideways to reach its actions.
- Buyers cannot be edited, and transactions cannot be edited or archived, from the screen yet. Use
  <http://localhost:8000/docs>.
- The buyer list in the new transaction form shows the first 100 buyers by name.
- The 10 MB check before upload is fixed. The backend enforces its own `MAX_UPLOAD_SIZE_MB`.
- The sign-in token is kept in `sessionStorage`, so closing the tab signs you out.
