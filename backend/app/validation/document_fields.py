"""The kinds of documents that can be extracted, each with its prompt, answer and rules."""

from dataclasses import dataclass

from app.ai.document_prompts import (
    DELIVERY_CHALLAN_PROMPT,
    PAYMENT_PROOF_PROMPT,
    PURCHASE_ORDER_PROMPT,
)
from app.ai.invoice_prompt import INVOICE_PROMPT
from app.schemas.document import DocumentCategory
from app.schemas.extraction import (
    DeliveryChallanProposal,
    InvoiceProposal,
    PaymentProofProposal,
    PurchaseOrderProposal,
)
from app.validation import payment_reference
from app.validation.invoice_fields import (
    AMOUNTS,
    INVOICE,
    PARTIES,
    TAX_PARTS,
    DocumentRules,
    Proposal,
    date_field,
    money_field,
    text_field,
)

_GSTINS = {"seller_gstin", "buyer_gstin"}

PURCHASE_ORDER = DocumentRules(
    scalars=[
        text_field("po_number"),
        date_field("po_date", "document_date"),
        *PARTIES,
        *AMOUNTS,
    ],
    numbers={"po_number": "po"},
    dates={"document_date": "order"},
    # Many orders are printed without tax.
    optional=frozenset({"taxable_value", "tax_amount", *TAX_PARTS, *_GSTINS}),
    issuer="buyer",
)
DELIVERY_CHALLAN = DocumentRules(
    scalars=[
        text_field("challan_number"),
        date_field("challan_date", "document_date"),
        date_field("delivery_date", "delivery_date"),
        text_field("po_number"),
        text_field("invoice_number"),
        *PARTIES,
    ],
    numbers={"challan_number": "challan", "po_number": "po", "invoice_number": "invoice"},
    dates={"document_date": "challan", "delivery_date": "delivery"},
    optional=frozenset({"delivery_date", "po_number", "invoice_number", *_GSTINS}),
    has_prices=False,
)
PAYMENT_PROOF = DocumentRules(
    scalars=[
        date_field("payment_date", "document_date"),
        money_field("amount_paid"),
        text_field("payment_method"),
        text_field("invoice_number"),
    ],
    numbers={"invoice_number": "invoice"},
    dates={"document_date": "payment"},
    # Many receipts do not print the invoice. The matching asks a person about those.
    optional=frozenset({"payment_method", "invoice_number"}),
    has_prices=False,
    has_rows=False,
    read_locally=(payment_reference.FIELD,),
)


@dataclass(frozen=True)
class DocumentKind:
    prompt: str
    proposal: type[Proposal]
    rules: DocumentRules


KINDS: dict[str, DocumentKind] = {
    DocumentCategory.INVOICE: DocumentKind(INVOICE_PROMPT, InvoiceProposal, INVOICE),
    DocumentCategory.PURCHASE_ORDER: DocumentKind(
        PURCHASE_ORDER_PROMPT, PurchaseOrderProposal, PURCHASE_ORDER
    ),
    DocumentCategory.DELIVERY_CHALLAN: DocumentKind(
        DELIVERY_CHALLAN_PROMPT, DeliveryChallanProposal, DELIVERY_CHALLAN
    ),
    DocumentCategory.PAYMENT_PROOF: DocumentKind(
        PAYMENT_PROOF_PROMPT, PaymentProofProposal, PAYMENT_PROOF
    ),
}


def extracted_as(document: dict) -> str:
    """The category whose fields the document has. Before orders and challans, only invoices."""
    return document.get("extracted_category") or DocumentCategory.INVOICE.value
