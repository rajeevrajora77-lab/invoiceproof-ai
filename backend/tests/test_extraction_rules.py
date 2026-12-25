"""Unit tests for the parts of extraction that need no database."""

import json
from datetime import date
from decimal import Decimal

import httpx
import pytest
from pydantic import ValidationError

from app.ai.provider import (
    AIIncompleteAnswerError,
    AIUnavailableError,
    ChatCompletionsProvider,
    create_provider,
)
from app.processing.pdf_parser import PageText
from app.schemas.extraction import InvoiceProposal
from app.validation.invoice_fields import check_invoice
from app.validation.parsing import find_page, parse_date, parse_money, parse_quantity


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2,40,000.00", "240000.00"),
        ("240,000", "240000.00"),
        ("Rs. 2,36,000.00", "236000.00"),
        ("₹500/-", "500.00"),
        ("INR 1,800.5", "1800.50"),
        ("0.00", "0.00"),
        ("1.234,56", None),
        ("-500.00", "-500.00"),
        ("- 500.00", "-500.00"),
        ("\u2212500.00", "-500.00"),
        ("-Rs. 500.00", "-500.00"),
        ("Rs. -500.00", "-500.00"),
        ("\u20b9 - 1,500/-", "-1500.00"),
        ("(500.00)", "-500.00"),
        ("( 500.00 )", "-500.00"),
        ("Rs. (500.00)", "-500.00"),
        ("(Rs. 500.00)", "-500.00"),
        ("(-500.00)", "-500.00"),
        ("(-) 2,000.00", "-2000.00"),
        ("(-)\n2,000.00", "-2000.00"),
        ("500.00-", "-500.00"),
        ("500.00 (-)", "-500.00"),
        ("500.00 Cr", "-500.00"),
        ("500.00 Cr.", "-500.00"),
        ("-0.00", "0.00"),
        # Not clear enough to choose a sign.
        ("--500.00", None),
        ("-500.00-", None),
        ("(500.00", None),
        ("500.00)", None),
        ("500.00 Dr", None),
        ("500.005", None),
        ("12 500", None),
        ("9%", None),
        ("nil", None),
    ],
)
def test_parse_money(text, expected):
    assert parse_money(text) == (Decimal(expected) if expected else None)


def test_parse_quantity_accepts_a_unit():
    assert parse_quantity("1,000 Nos") == 1000
    assert parse_quantity("2.525 kg") == Decimal("2.525")
    assert parse_quantity("two") is None


@pytest.mark.parametrize(
    "text",
    ["-20 Nos", "- 20 Nos", "\u221220", "(20) Nos", "(20 Nos)", "(-) 20", "20- Nos", "Rs. -20"],
)
def test_a_returned_quantity_stays_negative(text):
    assert parse_quantity(text) == -20


def test_a_credit_mark_is_not_read_as_a_unit():
    assert parse_quantity("50.00 Cr") is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("05-12-2026", date(2026, 12, 5)),
        ("05/12/26", date(2026, 12, 5)),
        ("5.12.2026", date(2026, 12, 5)),
        ("2026-12-05", date(2026, 12, 5)),
        ("5th December, 2026", date(2026, 12, 5)),
        ("Dec 5, 2026", date(2026, 12, 5)),
        ("05-Dec-26", date(2026, 12, 5)),
        ("31-02-2026", None),
        ("12-25-2026", None),
        ("30 days", None),
    ],
)
def test_parse_date_reads_the_day_first(text, expected):
    assert parse_date(text) == expected


def test_find_page_needs_the_whole_value():
    pages = [PageText(1, "Total 2,500.00 INV-104", "pdf_text"), PageText(2, "500.00", "pdf_text")]
    assert find_page("500.00", pages, 1) == 2
    assert find_page("inv-104", pages, 2) == 1
    assert find_page("INV-10", pages, 1) is None


def test_spaces_around_a_sign_do_not_hide_an_amount():
    def find(value, printed):
        return find_page(value, [PageText(1, printed, "pdf_text")], 1, is_amount=True)

    assert find("-500.00", "Less - 500.00") == 1
    assert find("-500.00", "Less \u2212\n500.00") == 1
    assert find("(1,000.00)", "Return ( 1,000.00 )") == 1
    assert find("(-)500.00", "Less (-) 500.00") == 1
    # The AI cannot add a sign that is not printed.
    assert find("-500.00", "Total 500.00") is None
    assert find("(500.00)", "Total 500.00") is None
    assert find("-500.00", "Less - 1,500.00") is None


def test_a_wrapped_table_cell_is_found():
    page = PageText(1, "Steel bolts  10  5.00\nzinc plated", "pdf_text", "Steel bolts\nzinc plated")
    assert find_page("Steel bolts zinc plated", [page], 1) == 1


def check(text: str, **proposed) -> dict:
    answer = {
        name: {"text": value, "page": 1, "confidence": 0.9} for name, value in proposed.items()
    }
    fields = check_invoice(
        InvoiceProposal.model_validate(answer),
        [PageText(1, text, "pdf_text")],
        threshold=0.75,
        tolerance=Decimal("1.00"),
    )
    return {field.name: field for field in fields}


def test_tax_is_added_up_only_from_a_complete_set():
    text = "taxable 100.00 cgst 9.00 sgst 9.01 total 118.00"
    fields = check(text, cgst_amount="9.00", sgst_amount="9.01")
    assert fields["tax_amount"].value == Decimal("18.01")
    assert fields["tax_amount"].method == "computed"

    # Half of the tax must not be reported as the whole tax.
    fields = check(text, cgst_amount="9.00")
    assert fields["tax_amount"].value is None
    assert fields["tax_amount"].reasons == ["not_found"]


def test_totals_that_do_not_add_up_are_flagged():
    text = "100.00 18.00 120.00 9.00 7.00 118.90"
    proposed = {"taxable_amount": "100.00", "tax_amount": "18.00"}
    fields = check(text, **proposed, total_amount="120.00")
    assert fields["total_amount"].value == Decimal("120.00")
    assert fields["total_amount"].reasons == ["total_mismatch"]
    # A round-off of up to one rupee is normal.
    assert check(text, **proposed, total_amount="118.90")["total_amount"].reasons == []

    fields = check(text, tax_amount="18.00", cgst_amount="9.00", sgst_amount="7.00")
    assert fields["cgst_amount"].reasons == ["tax_mismatch"]


def test_odd_values_are_kept_as_printed_and_flagged():
    fields = check(
        "27ABCDE1234F1X5 05-12-2026 01-12-2026",
        seller_gstin="27ABCDE1234F1X5",
        invoice_date="05-12-2026",
        due_date="01-12-2026",
    )
    assert fields["seller_gstin"].value == "27ABCDE1234F1X5"
    assert fields["seller_gstin"].reasons == ["invalid_gstin"]
    assert fields["due_date"].reasons == ["date_order"]


@pytest.mark.parametrize(
    "answer",
    [
        "not json",
        "[]",
        '{"bank_balance": {"text": "5"}}',
        '{"total_amount": "236000.00"}',
        '{"total_amount": {"text": "5", "confidence": 7}}',
    ],
)
def test_an_answer_with_the_wrong_shape_is_rejected(answer):
    with pytest.raises(ValidationError):
        InvoiceProposal.model_validate_json(answer)


def answer(text: str, ending: str = "stop") -> dict:
    return {"choices": [{"message": {"content": text}, "finish_reason": ending}]}


def provider_answering(status: int, body: object, name: str = "groq"):
    requests = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(status, json=body)

    transport = httpx.MockTransport(handle)
    provider = ChatCompletionsProvider(
        name, "model-1", "secret-key", transport, sleep=lambda _: None
    )
    return provider, requests


def test_provider_sends_a_json_mode_request():
    body = {"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}]}
    provider, requests = provider_answering(200, body, "openrouter")
    assert provider.complete_json("rules", "text") == "{}"
    assert requests[0].headers["authorization"] == "Bearer secret-key"
    sent = json.loads(requests[0].content)
    assert sent["model"] == "model-1"
    assert sent["response_format"] == {"type": "json_object"}
    assert sent["provider"]["data_collection"] == "deny"


@pytest.mark.parametrize(
    ("status", "body", "message"),
    [
        (401, {}, "AI_API_KEY"),
        (404, {}, "AI_MODEL"),
        (429, {}, "limit"),
        (500, {}, "Try again"),
        (200, {"choices": []}, "unexpected"),
        (200, {"choices": [{"message": {"content": "{}"}}]}, "unexpected"),
        (200, answer("{}", "content_filter"), "unexpected"),
    ],
)
def test_provider_problems_are_explained(status, body, message):
    provider, _ = provider_answering(status, body)
    with pytest.raises(AIUnavailableError, match=message) as error:
        provider.complete_json("rules", "text")
    assert "secret-key" not in str(error.value)


def test_a_timeout_means_unavailable():
    def handle(request):
        raise httpx.ReadTimeout("slow", request=request)

    provider = ChatCompletionsProvider(
        "groq", "m", "k", httpx.MockTransport(handle), sleep=lambda _: None
    )
    with pytest.raises(AIUnavailableError):
        provider.complete_json("rules", "text")


class Clock:
    """Time that passes only when the provider waits."""

    def __init__(self) -> None:
        self.now = 0.0
        self.waits: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.waits.append(seconds)
        self.now += seconds


def ask(*answers) -> tuple[object, list[float], int]:
    """Give the provider these answers in turn. Returns its result, its waits and its requests."""
    clock = Clock()
    requests = []

    def handle(request):
        answer = answers[min(len(requests), len(answers) - 1)]
        requests.append(request)
        if isinstance(answer, Exception):
            raise answer
        status, headers = answer
        body = {"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}]}
        return httpx.Response(status, headers=headers, json=body)

    provider = ChatCompletionsProvider(
        "groq", "m", "secret-key", httpx.MockTransport(handle), clock.sleep, lambda: clock.now
    )
    try:
        result = provider.complete_json("rules", "text")
    except AIUnavailableError as error:
        result = error
    return result, clock.waits, len(requests)


def test_a_usage_limit_is_waited_out_for_as_long_as_asked():
    result, waits, requests = ask((429, {"retry-after": "20"}), (200, {}))
    assert (result, requests) == ("{}", 2)
    assert 20 <= waits[0] <= 21


@pytest.mark.parametrize("status", [429, 498, 500, 502, 503, 504])
def test_retries_wait_longer_each_time_and_then_stop(status):
    result, waits, requests = ask((status, {}))
    assert isinstance(result, AIUnavailableError)
    assert requests == 3
    assert len(waits) == 2
    assert waits[1] > waits[0] > 0


def test_a_dropped_connection_is_tried_again():
    assert ask(httpx.ConnectError("down"), (200, {}))[0] == "{}"


def test_a_daily_limit_is_reported_at_once():
    result, waits, requests = ask((429, {"retry-after": "1500"}))
    assert "about 25 minutes" in str(result)
    assert (waits, requests) == ([], 1)


def test_all_waits_together_are_limited():
    _, waits, requests = ask((429, {"retry-after": "70"}))
    assert (len(waits), requests) == (1, 2)


@pytest.mark.parametrize("header", ["soon", "-5", "nan", "inf", "Fri, 25 Dec 2026 10:00:00 GMT"])
def test_an_odd_retry_after_is_ignored(header):
    result, waits, _ = ask((429, {"retry-after": header}), (200, {}))
    assert result == "{}"
    assert 10 <= waits[0] <= 11


@pytest.mark.parametrize("status", [400, 401, 403, 404, 413, 422])
def test_a_refusal_that_would_repeat_is_not_tried_again(status):
    result, waits, requests = ask((status, {"retry-after": "1"}))
    assert isinstance(result, AIUnavailableError)
    assert (waits, requests) == ([], 1)


# --- Answers that are cut off ------------------------------------------------

GPT_OSS = "openai/gpt-oss-120b"
CUT_OFF = (200, answer('{"line_items": {"items": []}}', "length"))
COMPLETE = (200, answer("{}"))


def refusal(status: int, message: str, code: str) -> tuple[int, dict]:
    return status, {"error": {"message": message, "code": code}}


def too_large(limit: int, requested: int) -> tuple[int, dict]:
    message = (
        f"Request too large for model `{GPT_OSS}` on tokens per minute (TPM): "
        f"Limit {limit}, Requested {requested}, please reduce your message size and try again."
    )
    return refusal(413, message, "rate_limit_exceeded")


def bodies_sent(*answers, user="text", name="groq", model=GPT_OSS) -> tuple[object, list[dict]]:
    """Give these answers in turn. Returns the provider's result and the requests it sent."""
    bodies = []

    def handle(request):
        bodies.append(json.loads(request.content))
        status, body = answers[min(len(bodies), len(answers)) - 1]
        return httpx.Response(status, json=body)

    provider = ChatCompletionsProvider(
        name, model, "k", httpx.MockTransport(handle), sleep=lambda _: None
    )
    try:
        return provider.complete_json("rules", user), bodies
    except (AIUnavailableError, AIIncompleteAnswerError) as error:
        return error, bodies


def test_the_output_limit_grows_with_the_document():
    def limit(characters):
        return bodies_sent(COMPLETE, user="x" * characters)[1][0]["max_completion_tokens"]

    # A short invoice keeps the limit that was enough for it.
    assert limit(1_500) == 3_072
    # The 45-row invoice has 6,841 characters. Its answer needs up to 2,757 tokens, and reasoning
    # took up to 1,960. With its prompt of about 3,000 it stays below 8,000 tokens per minute.
    assert 2_757 + 1_960 <= limit(6_841) <= 4_900
    # The longest document that is accepted.
    assert limit(60_000) == 26_048


def test_openrouter_gets_its_own_name_for_the_limit():
    body = bodies_sent(COMPLETE, name="openrouter")[1][0]
    assert body["max_tokens"] == 3_072
    assert "max_completion_tokens" not in body


def test_a_cut_off_answer_is_asked_again_with_less_reasoning():
    result, bodies = bodies_sent(CUT_OFF, COMPLETE)
    assert result == "{}"
    assert [body.get("reasoning_effort") for body in bodies] == [None, "low"]


def test_a_cut_off_answer_is_never_returned_even_if_it_is_valid_json():
    result, bodies = bodies_sent(CUT_OFF)
    assert isinstance(result, AIIncompleteAnswerError)
    assert result.partial == '{"line_items": {"items": []}}'
    assert len(bodies) == 2


def test_json_that_groq_could_not_finish_counts_as_cut_off():
    failed = refusal(400, "Failed to validate JSON", "json_validate_failed")
    assert bodies_sent(failed, COMPLETE)[0] == "{}"
    assert isinstance(bodies_sent(failed)[0], AIIncompleteAnswerError)


def test_another_model_gets_a_higher_limit_instead():
    result, bodies = bodies_sent(CUT_OFF, model="another-model")
    assert isinstance(result, AIIncompleteAnswerError)
    assert [body["max_completion_tokens"] for body in bodies] == [3_072, 6_144, 12_288]
    assert not any("reasoning_effort" in body for body in bodies)


def test_the_output_limit_is_lowered_to_fit_the_account():
    result, bodies = bodies_sent(too_large(8_000, 9_200), COMPLETE, user="x" * 9_000)
    assert result == "{}"
    assert [body["max_completion_tokens"] for body in bodies] == [5_648, 4_448]
    assert bodies[1]["reasoning_effort"] == "low"


def test_a_document_that_cannot_fit_the_account_is_not_tried_again():
    result, bodies = bodies_sent(too_large(8_000, 14_000), user="x" * 15_000)
    assert isinstance(result, AIUnavailableError)
    assert "too long" in str(result)
    assert len(bodies) == 1


def test_a_usage_limit_after_a_cut_off_answer_is_still_waited_out():
    result, bodies = bodies_sent(CUT_OFF, (429, {}), COMPLETE)
    assert result == "{}"
    assert len(bodies) == 3


def test_no_provider_without_a_key(settings):
    assert create_provider(settings) is None
