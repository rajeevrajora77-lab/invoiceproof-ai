"""Lays out the Evidence Pack PDF (FR-062). It only formats what evidence_pack_service collected.

Nothing is calculated here, apart from counting. What is not known is written as "Not known" or
"Not found", never as zero or as a guess.
"""

import io
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from bson import Decimal128, ObjectId
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Flowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.schemas.extraction import ReviewStatus
from app.schemas.matching import DiscrepancyStatus, Outcome
from app.schemas.transaction import TransactionStatus
from app.services.checklist_service import OPEN_STATUSES

DISCLAIMER = (
    "This Evidence Pack is an informational summary of the documents and values recorded in "
    "InvoiceProof AI. It is not legal, tax or accounting advice, and it does not guarantee that "
    "the evidence is sufficient or how a dispute will end. Values marked as not reviewed were "
    "read by software and may be wrong. The original files are kept separately and unchanged. "
    "Compare important values with them before you rely on this document."
)

# ReportLab's built-in fonts have no rupee sign.
_FONTS = Path(__file__).parent / "fonts"
_REGULAR = TTFont("DejaVuSans", str(_FONTS / "DejaVuSans.ttf"))
pdfmetrics.registerFont(_REGULAR)
pdfmetrics.registerFont(TTFont("DejaVuSans-Bold", str(_FONTS / "DejaVuSans-Bold.ttf")))
pdfmetrics.registerFontFamily("DejaVuSans", normal="DejaVuSans", bold="DejaVuSans-Bold")

# A fixed offset, because Windows has no time zone database. India has no daylight saving time.
_IST = timezone(timedelta(hours=5, minutes=30))
_MARGIN = 16 * mm
_WIDTH = A4[0] - 2 * _MARGIN
_TEAL, _GREY, _LINE = HexColor("#115e59"), HexColor("#475569"), HexColor("#cbd5e1")
_SHADE, _AMBER, _AMBER_LINE = HexColor("#f1f5f9"), HexColor("#fffbeb"), HexColor("#f59e0b")

_BODY = ParagraphStyle("body", fontName="DejaVuSans", fontSize=8.5, leading=12)
_CELL = ParagraphStyle("cell", _BODY, fontSize=7.5, leading=10)
_SMALL = ParagraphStyle("small", _CELL, textColor=_GREY)
_HASH = ParagraphStyle("hash", _SMALL, fontSize=6, leading=8)
_TITLE = ParagraphStyle("title", _BODY, fontName="DejaVuSans-Bold", fontSize=17, leading=23)
_HEADING = ParagraphStyle(
    "heading",
    _BODY,
    fontName="DejaVuSans-Bold",
    fontSize=11.5,
    leading=16,
    spaceBefore=14,
    spaceAfter=5,
    textColor=_TEAL,
    keepWithNext=1,
)
_SUBHEADING = ParagraphStyle(
    "subheading",
    _BODY,
    fontName="DejaVuSans-Bold",
    spaceBefore=8,
    spaceAfter=3,
    keepWithNext=1,
)

_STATUSES = {
    TransactionStatus.DRAFT: "Draft",
    TransactionStatus.IN_REVIEW: "In review",
    TransactionStatus.DISCREPANCIES_OPEN: "Discrepancies open",
    TransactionStatus.READY_FOR_EXPORT: "Ready for export",
    TransactionStatus.ARCHIVED: "Archived",
}
_REVIEW = {
    ReviewStatus.UNVERIFIED: "Not reviewed",
    ReviewStatus.NEEDS_REVIEW: "Needs review",
    ReviewStatus.CONFIRMED: "Confirmed",
    ReviewStatus.CORRECTED: "Corrected",
}
_METHODS = {
    "pdf_text": "PDF text",
    "ocr": "OCR",
    "llm_structured": "AI",
    "computed": "Calculated",
}
_FIELDS = {
    "challan_number": "Challan number",
    "invoice_number": "Invoice number",
    "po_number": "PO number",
    "document_date": "Document date",
    "delivery_date": "Delivery date",
    "due_date": "Due date",
    "amount_paid": "Amount paid",
    "payment_method": "Payment method",
    "reference_number": "UTR or reference number",
    "seller_name": "Seller name",
    "seller_gstin": "Seller GSTIN",
    "buyer_name": "Buyer name",
    "buyer_gstin": "Buyer GSTIN",
    "taxable_value": "Taxable amount",
    "cgst_amount": "CGST",
    "sgst_amount": "SGST or UTGST",
    "igst_amount": "IGST",
    "tax_amount": "Tax amount",
    "total_amount": "Total amount",
    "line_items": "Line items",
}
_INVOICE_DETAILS = (
    "invoice_number",
    "po_number",
    "document_date",
    "due_date",
    "taxable_value",
    "cgst_amount",
    "sgst_amount",
    "igst_amount",
    "tax_amount",
    "total_amount",
)
_EVENTS = {
    "order": "Purchase order",
    "dispatch": "Delivery challan",
    "delivery": "Delivery",
    "invoice": "Invoice",
    "due": "Payment due",
    "acceptance": "Acceptance",
    "payment": "Payment",
}
_DATE_STATUSES = {
    "verified": "Verified by a person",
    "unverified": "Not verified",
    "missing": "Date not found",
    "conflict": "Date conflict",
}


@dataclass(frozen=True)
class PackDocument:
    record: dict
    # In display order, each with its effective_value.
    fields: list[dict]
    # Why the fields are missing or incomplete.
    problem: str | None


@dataclass(frozen=True)
class PackData:
    generated_at: datetime
    generated_by: str
    organisation: dict
    buyer: dict
    transaction: dict
    documents: list[PackDocument]
    checklist: dict
    timeline: dict
    discrepancies: list[dict]
    # The last run of the checks, or None.
    result: dict | None
    # True when something changed after that run.
    is_stale: bool
    # Full names by user id.
    reviewers: dict[ObjectId, str]


def render(data: PackData) -> bytes:
    return _Pack(data).render()


# --- Formatting --------------------------------------------------------------


def format_money(amount: Any, currency: str) -> str:
    """Group the digits the Indian way: 12,34,567.89."""
    amount = amount.to_decimal() if isinstance(amount, Decimal128) else amount
    sign = "-" if amount < 0 else ""
    whole, _, cents = f"{abs(amount):.2f}".partition(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    symbol = "₹" if currency == "INR" else f"{currency} "
    return f"{sign}{symbol}{','.join([*groups, tail])}.{cents}"


def _date(iso: str) -> str:
    try:
        return _day(date.fromisoformat(iso))
    except ValueError:
        return iso


def _day(value: date) -> str:
    # %b would follow the language of the server.
    month = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[value.month - 1]
    return f"{value.day} {month} {value.year}"


def _time(value: datetime) -> str:
    local = value.astimezone(_IST)
    return f"{_day(local)}, {local:%H:%M} IST"


def _letters(name: str) -> str:
    """The name without case, spaces and punctuation, for comparing."""
    return "".join(char for char in name.casefold() if char.isalnum())


def _title(name: str) -> str:
    return name.replace("_", " ").capitalize()


def _number(value: Any) -> str:
    if value is None:
        return "-"
    return format(value.to_decimal() if isinstance(value, Decimal128) else Decimal(value), "f")


class _PageNumbers(Canvas):
    """Writes "Page 2 of 5", so that a missing page is noticed. The total is known at the end."""

    def __init__(self, *args: Any, footer: str, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._footer = footer
        self._pages: list[dict] = []

    def showPage(self) -> None:  # noqa: N802
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        for page in self._pages:
            self.__dict__.update(page)
            self.setFont("DejaVuSans", 6.5)
            self.setFillColor(_GREY)
            self.drawString(_MARGIN + 6, 9 * mm, self._footer)
            number = f"Page {self._pageNumber} of {len(self._pages)}"
            self.drawRightString(A4[0] - _MARGIN - 6, 9 * mm, number)
            super().showPage()
        super().save()


# --- The document ------------------------------------------------------------


class _Pack:
    def __init__(self, data: PackData) -> None:
        self._data = data
        self._currency = data.transaction["currency"]
        self._names = {
            item.record["_id"]: item.record["original_filename"] for item in data.documents
        }
        self._has_unprintable = False

    def render(self) -> bytes:
        data = self._data
        story = [
            *self._summary(),
            *self._parties(),
            *self._invoice(),
            *self._payment(),
            *self._checklist(),
            *self._documents(),
            *self._timeline(),
            *self._discrepancies(),
            *self._extracted(),
            Paragraph("Disclaimer", _HEADING),
            self._text(DISCLAIMER, _BODY),
        ]
        if self._has_unprintable:
            note = "Some letters, for example of Indian scripts, cannot be printed here. They "
            story.append(self._text(f"{note}appear as empty boxes. See the original files.", _BODY))
        reference = data.transaction["invoice_reference"] or str(data.transaction["_id"])
        footer = f"Evidence Pack {reference[:60]} · Created {_time(data.generated_at)}"
        output = io.BytesIO()
        SimpleDocTemplate(
            output,
            pagesize=A4,
            leftMargin=_MARGIN,
            rightMargin=_MARGIN,
            topMargin=_MARGIN,
            bottomMargin=_MARGIN,
            title=f"Evidence Pack {reference}",
            author=data.organisation["name"],
        ).build(story, canvasmaker=lambda *args, **kw: _PageNumbers(*args, footer=footer, **kw))
        return output.getvalue()

    # Building blocks

    def _text(self, text: Any, style: ParagraphStyle = _CELL, *, bold: bool = False) -> Paragraph:
        """The only way stored text gets into the PDF: ReportLab reads "<" and "&" as markup."""
        text = "".join(char for char in str(text) if char.isprintable() or char == "\n")
        glyphs = _REGULAR.face.charToGlyph
        if any(ord(char) not in glyphs for char in text if char != "\n"):
            self._has_unprintable = True
        markup = escape(text).replace("\n", "<br/>")
        return Paragraph(f"<b>{markup}</b>" if bold else markup, style)

    def _table(self, header: list[str], rows: list[list], widths: list[float]) -> Table:
        """The widths are parts of the page width."""
        cells = [[self._text(name, bold=True) for name in header]]
        for row in rows:
            cells.append([self._cell(cell) for cell in row])
        table = Table(
            cells,
            [width * _WIDTH / sum(widths) for width in widths],
            repeatRows=1,
            # A long note can be higher than a page.
            splitInRow=1,
            hAlign="LEFT",
        )
        table.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.4, _LINE),
                    ("BACKGROUND", (0, 0), (-1, 0), _SHADE),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        return table

    def _cell(self, cell: Any) -> Flowable | list[Flowable]:
        return cell if isinstance(cell, Flowable | list) else self._text(cell)

    def _facts(self, facts: list[tuple[str, str]]) -> Table:
        table = Table(
            [[self._text(label, _SMALL), self._text(value)] for label, value in facts],
            [0.3 * _WIDTH, 0.7 * _WIDTH],
            splitInRow=1,
            hAlign="LEFT",
        )
        table.setStyle(
            TableStyle(
                [
                    ("LINEBELOW", (0, 0), (-1, -1), 0.4, _LINE),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        return table

    def _source(self, document_id: ObjectId | None, page: int | None) -> str:
        name = self._names.get(document_id, "Deleted document") if document_id else "-"
        return f"{name}, page {page}" if page else name

    def _money(self, amount: Any) -> str:
        return "Not known" if amount is None else format_money(amount, self._currency)

    def _value(self, field: dict, key: str = "effective_value") -> str:
        value = field[key]
        if value is None:
            return "Not found"
        if field["value_type"] == "line_items" or isinstance(value, list):
            return "1 row" if len(value) == 1 else f"{len(value)} rows"
        if isinstance(value, Decimal128):
            return format_money(value, self._currency)
        return _date(value) if field["value_type"] == "date" else str(value)

    # Sections

    def _open(self) -> int:
        return sum(item["status"] in OPEN_STATUSES for item in self._data.discrepancies)

    def _review_label(self) -> str:
        status, count = self._data.transaction["status"], self._open()
        if count:
            return f"Open problems: {count}"
        if self._data.result is None:
            return "Review not finished. The checks have not been run"
        if self._data.is_stale:
            return "Review not finished. Something changed after the last checks"
        if status in (TransactionStatus.READY_FOR_EXPORT, TransactionStatus.ARCHIVED):
            return "Checks done, no open problems"
        return "Review not finished"

    def _summary(self) -> list[Flowable]:
        data, transaction = self._data, self._data.transaction
        values = [
            field
            for document in data.documents
            for field in document.fields
            if field["effective_value"] is not None
        ]
        reviewed = (ReviewStatus.CONFIRMED, ReviewStatus.CORRECTED)
        unseen = sum(field["review_status"] not in reviewed for field in values)
        lines = [
            self._text(self._review_label(), _BODY, bold=True),
            self._text(f"Status: {_STATUSES[transaction['status']]}"),
        ]
        if values:
            lines.append(
                self._text(f"{unseen} of {len(values)} extracted values were not checked by anyone")
            )
        else:
            lines.append(self._text("No values were extracted from the documents"))
        if data.result is not None and data.is_stale:
            lines.append(self._text("The checks are out of date"))
        is_done = not self._open() and data.result is not None and not data.is_stale
        box = Table([[lines]], [_WIDTH], hAlign="LEFT")
        box.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), _SHADE if is_done else _AMBER),
                    ("LINEBEFORE", (0, 0), (0, -1), 3, _TEAL if is_done else _AMBER_LINE),
                    ("LEFTPADDING", (0, 0), (-1, -1), 10),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ]
            )
        )
        expected = transaction["expected_amount"]
        facts = [
            ("Invoice reference", transaction["invoice_reference"] or "Not set"),
            ("Transaction type", _title(transaction["transaction_type"])),
            ("Expected amount", "Not set" if expected is None else self._money(expected)),
            ("Transaction ID", transaction["_id"]),
            ("Created by", f"{data.generated_by}, {_time(data.generated_at)}"),
        ]
        return [
            Paragraph("Evidence Pack", _TITLE),
            Spacer(1, 6),
            box,
            Paragraph("Transaction summary", _HEADING),
            self._facts(facts),
        ]

    def _parties(self) -> list[Flowable]:
        seller, buyer = self._data.organisation, self._data.buyer

        def shown(value: str | None) -> str:
            return value or "Not provided"

        rows = [
            ["Name", seller["name"], buyer["name"]],
            ["GSTIN", shown(seller["gstin"]), shown(buyer["gstin"])],
            ["Address", shown(seller["address"]), shown(buyer["billing_address"])],
        ]
        story: list[Flowable] = [Paragraph("Seller and buyer", _HEADING)]
        invoice = self._only_invoice()
        fields = self._by_name(invoice) if invoice else {}
        if invoice:
            # A row of its own, because the invoice can name another company than the account.
            rows.append(
                [
                    "On the invoice",
                    *(self._printed_party(fields, who) for who in ("seller", "buyer")),
                ]
            )
        story.append(self._table(["", "Seller", "Buyer"], rows, [16, 42, 42]))
        for who, party in (("seller", seller), ("buyer", buyer)):
            field = fields.get(f"{who}_name")
            name = field["effective_value"] if field else None
            if name and _letters(name) != _letters(party["name"]):
                text = f"Check the {who}: the invoice names {name}, not {party['name']}."
                story += [Spacer(1, 3), self._text(text, bold=True)]
        return story

    def _printed_party(self, fields: dict[str, dict], who: str) -> list[Flowable]:
        parts = []
        for name, label in ((f"{who}_name", ""), (f"{who}_gstin", "GSTIN ")):
            if name in fields:
                review = _REVIEW[fields[name]["review_status"]].lower()
                parts.append(self._text(f"{label}{self._value(fields[name])} ({review})"))
        return parts or [self._text("Not found")]

    def _invoices(self) -> list[PackDocument]:
        """The invoices whose fields can be used. The same file twice counts once."""
        found = {
            item.record["sha256_hash"]: item
            for item in reversed(self._data.documents)
            if item.record["category"] == "invoice" and item.fields
        }
        return list(found.values())

    def _only_invoice(self) -> PackDocument | None:
        invoices = self._invoices()
        return invoices[0] if len(invoices) == 1 else None

    @staticmethod
    def _by_name(document: PackDocument) -> dict[str, dict]:
        return {field["field_name"]: field for field in document.fields}

    def _invoice(self) -> list[Flowable]:
        story: list[Flowable] = [Paragraph("Invoice details", _HEADING)]
        invoice = self._only_invoice()
        if invoice is None:
            count = len(self._invoices())
            text = (
                f"There are {count} different invoices. None was chosen. Their values are under "
                "Extracted information."
                if count
                else "No invoice was read."
            )
            return [*story, self._text(text, _BODY)]
        fields = self._by_name(invoice)
        rows = [
            [
                "Invoice date" if name == "document_date" else _FIELDS[name],
                self._value(fields[name]),
                self._source(invoice.record["_id"], fields[name]["page_number"]),
                _REVIEW[fields[name]["review_status"]],
            ]
            for name in _INVOICE_DETAILS
            if name in fields
        ]
        story.append(self._table(["Field", "Value", "Source", "Review"], rows, [24, 30, 30, 16]))
        return [*story, *self._line_items(fields)]

    def _line_items(self, fields: dict[str, dict]) -> list[Flowable]:
        field = fields.get("line_items")
        if not field or not field["effective_value"]:
            return []

        def money(value: Any) -> str:
            return "-" if value is None else self._money(value)

        rows = [
            [row["description"] or "-", _number(row["quantity"]), money(row["rate"])]
            + [money(row["amount"])]
            for row in field["effective_value"]
        ]
        title = f"Line items ({_REVIEW[field['review_status']].lower()})"
        return [
            Paragraph(title, _SUBHEADING),
            self._table(["Description", "Quantity", "Rate", "Amount"], rows, [46, 14, 19, 21]),
        ]

    def _payment(self) -> list[Flowable]:
        transaction = self._data.transaction
        amounts = [
            ("Invoice total", transaction["summary_invoice_total"]),
            ("Paid", transaction["summary_total_paid"]),
            ("Still due", transaction["summary_balance_due"]),
        ]
        old = " (out of date)" if self._data.is_stale else ""
        rows = [
            [
                self._text(label, _BODY),
                self._text(
                    self._money(amount) + (old if amount is not None else ""), _BODY, bold=True
                ),
            ]
            for label, amount in amounts
        ]
        story: list[Flowable] = [
            Paragraph("Payment summary", _HEADING),
            self._table(["", "Amount"], rows, [30, 70]),
        ]
        if any(amount is None for _, amount in amounts):
            note = "Not known means that a document is missing or a value is in doubt. "
            story.append(self._text(f"{note}It does not mean zero.", _SMALL))
        return story

    def _checklist(self) -> list[Flowable]:
        checklist = self._data.checklist
        rows = [
            [_title(item["category"]), "Yes" if item["required"] else "Optional"]
            + [_title(item["state"])]
            for item in checklist["items"]
        ]
        return [
            Paragraph("Evidence checklist", _HEADING),
            self._table(["Document", "Required", "State"], rows, [46, 24, 30]),
            self._text(checklist["disclaimer"], _SMALL),
        ]

    def _documents(self) -> list[Flowable]:
        story: list[Flowable] = [Paragraph("Document index", _HEADING)]
        if not self._data.documents:
            return [*story, self._text("No documents were uploaded.", _BODY)]
        rows = []
        for number, document in enumerate(self._data.documents, 1):
            record = document.record
            name = [
                self._text(record["original_filename"]),
                self._text(f"SHA-256 {record['sha256_hash']}", _HASH),
                self._text(f"ID {record['_id']}", _HASH),
            ]
            if record["duplicate_detected"]:
                name.append(self._text("The same file was uploaded more than once.", _SMALL))
            pages = record["page_count"] or "-"
            category, uploaded = _title(record["category"]), _time(record["uploaded_at"])
            rows.append([number, name, category, uploaded, pages])
        header = ["No.", "File", "Category", "Uploaded", "Pages"]
        return [*story, self._table(header, rows, [6, 50, 18, 18, 8])]

    def _timeline(self) -> list[Flowable]:
        timeline = self._data.timeline
        story: list[Flowable] = [Paragraph("Evidence timeline", _HEADING)]
        header = ["Date", "Event", "Source", "Date status"]
        widths = [16, 36, 30, 18]
        for title, events in (
            (None, timeline["events"]),
            ("Undated, needs review", timeline["undated_events"]),
        ):
            if not events:
                if title is None:
                    story.append(self._text("No dated events were found.", _BODY))
                continue
            if title:
                story.append(Paragraph(title, _SUBHEADING))
            rows = [
                [
                    _date(event["event_date"]) if event["event_date"] else "Not found",
                    self._event(event),
                    self._source(event["source_document_id"], event["page_number"]),
                    _DATE_STATUSES[event["date_status"]],
                ]
                for event in events
            ]
            story.append(self._table(header, rows, widths))
        return story

    def _event(self, event: dict) -> str:
        text = _EVENTS[event["event_type"]]
        if event["event_type"] != "payment":
            return f"{text} {event['number']}" if event["number"] else text
        if event["amount"] is not None:
            text += f" of {self._money(event['amount'])}"
        invoice = f"for invoice {event['number']}" if event["number"] else "without invoice number"
        return f"{text} {invoice}"

    def _discrepancies(self) -> list[Flowable]:
        data = self._data
        story: list[Flowable] = [Paragraph("Discrepancy report", _HEADING)]
        if data.result is None:
            # Without this line, an empty list would look like a clean result.
            story.append(self._text("The checks have not been run yet.", _BODY))
        else:
            counts = data.result["counts"]
            matching, total = counts[Outcome.MATCHING.value], len(data.result["checks"])
            when = _time(data.result["matched_at"])
            text = f"{total} checks were run on {when}. {matching} matched."
            if data.is_stale:
                text += " Something changed after that, so they are out of date."
            story.append(self._text(text, _BODY))
        if not data.discrepancies and data.result is not None:
            story.append(self._text("No problems were found.", _BODY))
        for number, item in enumerate(data.discrepancies, 1):
            story += self._discrepancy(number, item)
        return story

    def _discrepancy(self, number: int, item: dict) -> list[Flowable]:
        status = _title(item["status"])
        heading = self._text(
            f"{number}. {item['label']} ({_title(item['severity'])}, {status.lower()})", _SUBHEADING
        )
        story: list[Flowable] = [heading, self._text(item["explanation"])]
        if not item["found_in_last_run"]:
            text = "The last run no longer found this."
            is_open = item["status"] in OPEN_STATUSES
            story.append(self._text(f"{text} Nobody has closed it yet." if is_open else text))
        if item["compared_values"]:
            rows = [
                [value["label"], self._compared(value)]
                + [self._source(value["document_id"], value["page_number"])]
                for value in item["compared_values"]
            ]
            story += [
                Spacer(1, 3),
                self._table(["Compared", "Value", "Source"], rows, [34, 30, 36]),
            ]
        if item["reviewed_at"]:
            who = self._data.reviewers.get(item["reviewed_by"], "a former user")
            is_closed = item["status"] in (DiscrepancyStatus.RESOLVED, DiscrepancyStatus.DISMISSED)
            verb = status if is_closed else "Last reviewed"
            story += [Spacer(1, 3), self._text(f"{verb} by {who}, {_time(item['reviewed_at'])}")]
        if item["resolution_note"]:
            story.append(self._text(f"Note: {item['resolution_note']}"))
        return story

    def _compared(self, value: dict) -> str:
        if value["value"] is None:
            return "Not found"
        if value["kind"] == "money":
            return format_money(Decimal(value["value"]), self._currency)
        return _date(value["value"]) if value["kind"] == "date" else value["value"]

    def _extracted(self) -> list[Flowable]:
        story: list[Flowable] = [Paragraph("Extracted information", _HEADING)]
        if not self._data.documents:
            return [*story, self._text("No documents were uploaded.", _BODY)]
        invoice = self._only_invoice()
        for number, document in enumerate(self._data.documents, 1):
            record = document.record
            title = f"{number}. {record['original_filename']} ({_title(record['category'])})"
            story.append(self._text(title, _SUBHEADING))
            if document.problem:
                story.append(self._text(document.problem))
            if document.fields:
                rows = [self._field_row(field) for field in document.fields]
                header = ["Field", "Value", "Page", "Method", "Review"]
                story.append(self._table(header, rows, [22, 34, 8, 12, 24]))
                # The rows of the only invoice are under Invoice details already.
                if document is not invoice:
                    story += self._line_items(self._by_name(document))
            elif not document.problem:
                story.append(self._text("The values of this kind of document are not read."))
        return story

    def _field_row(self, field: dict) -> list:
        status = field["review_status"]
        value = [self._text(self._value(field))]
        if status == ReviewStatus.CORRECTED:
            if field["effective_value"] is None:
                value = [self._text("Rejected by the reviewer")]
            value.append(self._text(f"Read by AI: {self._value(field, 'extracted_value')}", _SMALL))
        review = [self._text(_REVIEW[status])]
        if field["reviewed_by"]:
            who = self._data.reviewers.get(field["reviewed_by"], "a former user")
            review.append(self._text(f"{who}, {_time(field['reviewed_at'])}", _SMALL))
        method = field["extraction_method"]
        return [
            _FIELDS.get(field["field_name"], _title(field["field_name"])),
            value,
            field["page_number"] or "-",
            _METHODS.get(method, _title(method)),
            review,
        ]
