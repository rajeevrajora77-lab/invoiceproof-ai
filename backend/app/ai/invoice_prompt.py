"""The prompt for supplier invoices."""

from app.ai.document_prompts import AMOUNT_FIELDS, build_prompt
from app.schemas.extraction import InvoiceProposal

INVOICE_PROMPT = build_prompt(
    "supplier invoice",
    f"""\
- invoice_number: not a PO, order, challan or e-way bill number.
- po_number: the buyer's purchase order number, if the invoice mentions it.
- seller_name and seller_gstin: the business that issued the invoice.
- buyer_name and buyer_gstin: the business billed ("Bill to"), not the delivery address.
- invoice_date: not a PO, order, challan, delivery or due date.
- due_date: only if a date is printed, not payment terms such as "30 days".
{AMOUNT_FIELDS}
- total_amount: the final invoice total, including tax.
- line_items: one entry per billed row, in order. "rate" is the price of one unit and "amount" is
  the printed amount of the row. Include returned and repeated rows. Leave out discount, tax,
  subtotal and total rows.""",
    InvoiceProposal,
)
