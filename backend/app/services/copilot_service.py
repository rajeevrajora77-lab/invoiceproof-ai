"""Draft editable clarification and payment follow-up messages (API-032).

Drafts are never sent automatically. Personal details are removed before calling the AI service.
"""

import json
import logging

from pydantic import ValidationError
from pymongo.database import Database

from app.ai.provider import AIIncompleteAnswerError, AIProvider, AIUnavailableError
from app.ai.redaction import remove_personal_details
from app.core.errors import ServiceUnavailableError
from app.schemas.copilot import CopilotDraftRequest, _DraftPayload
from app.services import (
    audit_service,
    buyer_service,
    checklist_service,
    discrepancy_service,
    transaction_service,
)

logger = logging.getLogger("invoiceproof.copilot")

_SYSTEM_PROMPT = (
    "You draft concise, professional business emails for Indian MSME suppliers. "
    "Return JSON with exactly two string keys: 'subject' and 'body'. "
    "Never invent dates, invoice numbers, amounts, or payment promises that are not provided. "
    "Do not make legal threats or claim legal conclusions."
)


def generate_draft(
    db: Database,
    provider: AIProvider | None,
    user: dict,
    transaction_id: str,
    payload: CopilotDraftRequest,
) -> dict:
    organisation_id = user["organisation_id"]
    transaction = transaction_service.get(db, organisation_id, transaction_id)
    if provider is None:
        raise ServiceUnavailableError(
            "AI_PROVIDER_NOT_CONFIGURED",
            "AI drafting is not set up. Add AI_API_KEY and AI_MODEL to the backend's .env file.",
        )
    buyer = buyer_service.get(db, organisation_id, str(transaction["buyer_id"]))
    open_discrepancies = [
        item
        for item in discrepancy_service.list_for_transaction(
            db, organisation_id, str(transaction["_id"]), None, None
        )["items"]
        if item["status"] in checklist_service.OPEN_STATUSES
    ]
    context = {
        "draft_type": payload.draft_type,
        "tone": payload.tone,
        "buyer_name": buyer["name"],
        "invoice_reference": transaction.get("invoice_reference"),
        "currency": transaction["currency"],
        "expected_amount": _format_amount(transaction.get("expected_amount")),
        "summary_invoice_total": _format_amount(transaction.get("summary_invoice_total")),
        "summary_total_paid": _format_amount(transaction.get("summary_total_paid")),
        "summary_balance_due": _format_amount(transaction.get("summary_balance_due")),
        "open_issues": [
            {
                "type": item["discrepancy_type"],
                "message": remove_personal_details(item["summary"]),
            }
            for item in open_discrepancies[:10]
        ],
        "focus_note": remove_personal_details(payload.focus_note) if payload.focus_note else None,
    }
    user_message = (
        "Draft a message using only the facts in this JSON. If a value is null, omit it:\n"
        f"{json.dumps(context, ensure_ascii=False)}"
    )
    try:
        raw = provider.complete_json(_SYSTEM_PROMPT, user_message)
        draft = _DraftPayload.model_validate_json(raw)
    except (AIUnavailableError, AIIncompleteAnswerError) as error:
        raise ServiceUnavailableError("AI_PROVIDER_UNAVAILABLE", str(error)) from error
    except ValidationError as error:
        logger.warning("copilot_answer_invalid errors=%s", error.error_count())
        raise ServiceUnavailableError(
            "AI_PROVIDER_UNAVAILABLE",
            "The AI's draft was not usable. Try again.",
        ) from error

    audit_service.record(
        db,
        organisation_id,
        user["_id"],
        "copilot_draft_generated",
        "transactions",
        transaction["_id"],
        transaction_id=transaction["_id"],
        new_value={"draft_type": payload.draft_type, "tone": payload.tone},
    )
    return {
        "draft_type": payload.draft_type,
        "subject": draft.subject.strip(),
        "body": draft.body.strip(),
        "requires_human_approval": True,
        "auto_sent": False,
        "notice": "Draft only. Review carefully before copying and sending externally.",
    }


def _format_amount(value) -> str | None:
    if value is None:
        return None
    if hasattr(value, "to_decimal"):
        value = value.to_decimal()
    return f"{value:.2f}"
