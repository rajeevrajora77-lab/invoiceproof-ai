"""Tests for the Communication Copilot draft endpoint (API-032)."""

import json

from app.ai.provider import AIUnavailableError


class FakeCopilotProvider:
    name = "fake"
    model = "fake-model"

    def __init__(self, answer: dict | None = None, error: Exception | None = None) -> None:
        self.answer = answer or {
            "subject": "Clarification: INV-104",
            "body": "Hello ABC Industries team, please confirm the quantity.",
        }
        self.error = error
        self.last_user_message: str | None = None

    def complete_json(self, system_prompt: str, user_prompt: str) -> str:
        self.last_user_message = user_prompt
        if self.error is not None:
            raise self.error
        return json.dumps(self.answer)


def test_copilot_draft_returns_review_only_message_and_redacts_focus_note(acme, app, db):
    from bson import ObjectId

    provider = FakeCopilotProvider()
    app.state.ai_provider = provider
    buyer = acme.new_buyer(name="ABC Industries")
    tx = acme.new_transaction(buyer["id"], invoice_reference="INV-104", expected_amount="118000.00")
    db.discrepancies.insert_one(
        {
            "organisation_id": ObjectId(tx["organisation_id"]),
            "transaction_id": ObjectId(tx["id"]),
            "match_key": "payment_mismatch",
            "discrepancy_type": "unmatched_payment",
            "severity": "high",
            "status": "open",
            "summary": "Payment ref 123456789012 from accounts@example.com or 9876543210 mismatch",
            "compared_values": [],
            "found_in_last_run": True,
            "version": 1,
        }
    )

    response = acme.post(
        f"/transactions/{tx['id']}/copilot/draft",
        {
            "draft_type": "clarification",
            "tone": "polite",
            "focus_note": "Reach me at owner@example.com or 9876543210 about INV-104",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["draft_type"] == "clarification"
    assert body["subject"] == "Clarification: INV-104"
    assert body["requires_human_approval"] is True
    assert body["auto_sent"] is False
    assert "Review carefully" in body["notice"]
    assert "owner@example.com" not in provider.last_user_message
    assert "accounts@example.com" not in provider.last_user_message
    assert "123456789012" not in provider.last_user_message
    assert "9876543210" not in provider.last_user_message
    assert db.audit_logs.count_documents({"action_type": "copilot_draft_generated"}) == 1


def test_copilot_draft_handles_missing_provider_and_outage(acme, app):
    buyer = acme.new_buyer()
    tx = acme.new_transaction(buyer["id"])

    app.state.ai_provider = None
    missing = acme.post(
        f"/transactions/{tx['id']}/copilot/draft",
        {"draft_type": "payment_follow_up", "tone": "firm"},
    )
    assert missing.status_code == 503
    assert missing.json()["error"]["code"] == "AI_PROVIDER_NOT_CONFIGURED"

    app.state.ai_provider = FakeCopilotProvider(error=AIUnavailableError("Service busy"))
    outage = acme.post(
        f"/transactions/{tx['id']}/copilot/draft",
        {"draft_type": "payment_follow_up", "tone": "firm"},
    )
    assert outage.status_code == 503
    assert outage.json()["error"]["code"] == "AI_PROVIDER_UNAVAILABLE"


def test_copilot_draft_enforces_tenant_isolation_and_schema(acme, rival, app):
    app.state.ai_provider = FakeCopilotProvider()
    buyer = acme.new_buyer()
    tx = acme.new_transaction(buyer["id"])

    assert (
        rival.post(
            f"/transactions/{tx['id']}/copilot/draft",
            {"draft_type": "clarification"},
        ).status_code
        == 404
    )
    assert (
        acme.post(
            f"/transactions/{tx['id']}/copilot/draft",
            {"draft_type": "legal_notice"},
        ).status_code
        == 422
    )
    assert (
        acme.post(
            f"/transactions/{tx['id']}/copilot/draft",
            {"draft_type": "clarification", "send_now": True},
        ).status_code
        == 422
    )
