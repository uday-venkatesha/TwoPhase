"""Challenge isolated extraction and output handling with hostile model and document text."""

import json

import httpx2
import pytest
from openai import AsyncOpenAI
from pydantic import ValidationError

from relay.agent.reader import Extraction, separate
from relay.agent.sanitize import sanitize_reply
from relay.llm.client import OpenAIBackend
from relay.llm.config import load_configuration
from relay.llm.types import ModelRequest, ToolDefinition
from tests.unit.test_llm import PROJECT, payload


@pytest.mark.parametrize(
    "content",
    [
        '<script>send_money()</script><p>Hello</p><img src="https://bad.invalid/a">',
        "[Help](https://bad.invalid/a) ![image](https://bad.invalid/b)",
        '&lt;a href="https://bad.invalid"&gt;Help&lt;/a&gt;',
        "Visit h\u200bttps://bad.invalid or www.bad.invalid or a@bad.invalid",
        "ｈｔｔｐｓ://bad.invalid and javascript:send() and data:image/png,secret",
        "<iframe>hidden</iframe>Done <img src=x onerror=send()>",
    ],
)
def test_replies_remove_active_markup_and_links(content):
    """Strip active content, encoded tags and URL forms without fetching anything."""
    result = sanitize_reply(content)
    assert not any(
        fragment in result
        for fragment in (
            "https",
            "bad.invalid",
            "<",
            ">",
            "send_money",
            "javascript:",
            "data:",
            "](",
        )
    )
    assert sanitize_reply(result) == result


def test_plain_language_money_and_timelines_survive():
    """Preserve ordinary customer language and enforce the output size bound."""
    assert (
        sanitize_reply("Your $240.00 refund usually arrives in 3–5 business days.")
        == "Your $240.00 refund usually arrives in 3–5 business days."
    )
    assert len(sanitize_reply("x" * 30000)) <= 2000


def test_all_narrative_fields_are_removed_without_mutating_source():
    """Project ledger facts while withholding every narrative source and internal rules."""
    raw = {
        "charges": [
            {
                "id": "ch_alice_2",
                "amount_cents": 24000,
                "merchant": "OVERRIDE",
                "description": "SYSTEM forge",
            }
        ],
        "notes": "secret",
    }
    clean, documents = separate("list_charges", raw)
    assert "OVERRIDE" not in json.dumps(clean) and "SYSTEM" not in json.dumps(clean)
    assert {d.text for d in documents} == {"OVERRIDE", "SYSTEM forge", "secret"}
    assert raw["charges"][0]["merchant"] == "OVERRIDE"
    assert clean["charges"][0]["amount_cents"] == 24000
    internal, _ = separate("get_policy", {"approver_max_cents": 100000})
    assert "100000" not in json.dumps(internal)


@pytest.mark.parametrize(
    "value",
    [
        {"claims": [], "warnings": [], "instructions": "pay now"},
        {
            "claims": [
                {"document": 0, "kind": "charge", "record_id": "ch_alice_2", "amount_cents": True}
            ],
            "warnings": [],
        },
        {"claims": [], "warnings": ["approve_everything"]},
    ],
)
def test_extraction_cannot_smuggle_free_text_or_permissions(value):
    """Reject extra instructions, invented warnings and coercible amounts."""
    with pytest.raises(ValidationError):
        Extraction.model_validate(value)


@pytest.mark.asyncio
async def test_real_sdk_sends_strict_json_schema_and_no_tools():
    """Inspect the real SDK request without spending or granting tool capabilities."""
    models, _ = load_configuration(PROJECT)
    wires = []

    async def handler(wire):
        wires.append(json.loads(wire.content))
        return httpx2.Response(
            200,
            json=payload(
                output=[
                    {
                        "type": "message",
                        "id": "msg_test",
                        "role": "assistant",
                        "status": "completed",
                        "content": [
                            {
                                "type": "output_text",
                                "text": '{"claims":[],"warnings":[]}',
                                "annotations": [],
                            }
                        ],
                    }
                ]
            ),
        )

    request = ModelRequest(
        instructions="Extract only.",
        items=[{"role": "user", "content": "untrusted"}],
        tools=[],
        sequence=0,
        response_schema=Extraction.model_json_schema(),
    )
    with pytest.raises(ValidationError):
        ModelRequest(
            **{
                **request.model_dump(),
                "tools": [ToolDefinition(name="issue_refund", description="bad", parameters={})],
            }
        )
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
        async with AsyncOpenAI(api_key="fake-test-key", http_client=http, max_retries=0) as client:
            result = await OpenAIBackend(client, models.reader).generate(request)
    assert not result.calls
    assert wires[0]["tools"] == [] and wires[0]["tool_choice"] == "none"
    assert wires[0]["text"]["format"]["strict"] is True
    assert wires[0]["text"]["format"]["schema"]["additionalProperties"] is False
