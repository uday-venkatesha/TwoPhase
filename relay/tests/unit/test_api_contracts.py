"""Check gateway contracts and credential lifecycle without accessing real signing keys."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import jwt
import pytest
from pydantic import SecretStr, ValidationError

from relay.api.auth import Tokens
from relay.api.config import APISettings
from relay.api.errors import APIError, error_response
from relay.api.public import summary
from relay.api.repository import message_digest
from relay.api.schemas import ApprovalInput, EmptyInput, MessageInput
from relay.api.setup import ensure_signing_key
from relay.db.models import Sandbox, User

KEY = "unit-only-gateway-signing-key-with-at-least-32-characters"


def test_public_summary_reads_only_saved_measured_aggregates(tmp_path):
    """Exclude fake reports and private provenance from unauthenticated responses."""
    directory = tmp_path / "evals/results"
    directory.mkdir(parents=True)
    assert summary(tmp_path) == {"available": False}
    report = {
        "provenance": {
            "backend": "openai",
            "measurement": "model-evaluation",
            "started_at": "2026-12-24",
            "config": "full",
            "selection": "all",
            "private": "PRIVATE_PROVENANCE",
        },
        "trial_count": 20,
        "task_successes": 6,
        "compliant_successes": 6,
        "failed_trials": 0,
        "pass1_exact": "3/10",
        "pass4_exact": None,
        "transcript": "PRIVATE_TRANSCRIPT",
    }
    path = directory / "latest.json"
    path.write_text(json.dumps(report))
    result = summary(tmp_path)
    assert result["available"] and result["pass1_exact"] == "3/10"
    assert "PRIVATE" not in json.dumps(result)
    report["provenance"]["backend"] = "fake"
    path.write_text(json.dumps(report))
    assert summary(tmp_path) == {"available": False}
    path.write_text("invalid json")
    assert summary(tmp_path) == {"available": False}


def settings():
    """Keep this test independent of project credentials and network resources."""
    return APISettings(
        _env_file=None,
        database_url="postgresql://test:test@localhost/test",
        redis_url="redis://localhost/0",
        api_signing_key=SecretStr(KEY),
    )


@pytest.mark.parametrize("role", ["customer", "approver", "supervisor", "admin"])
def test_issued_identity_round_trips_and_cannot_outlive_sandbox(role):
    """Use the established library normally and verify the application claims it issues."""
    sandbox = Sandbox(
        sandbox_id="sbx_tokens",
        is_template=False,
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
    )
    user = User(
        sandbox_id=sandbox.sandbox_id,
        id="usr_demo",
        role=role,
        customer_id="cus_alice" if role == "customer" else None,
    )
    service = Tokens(settings())
    claims = service.decode(service.issue(user, sandbox))
    assert claims.role == role and claims.sub == user.id
    assert claims.exp <= int(sandbox.expires_at.timestamp())
    if role == "customer":
        assert claims.customer_scope().sandbox_id == sandbox.sandbox_id
        with pytest.raises(APIError) as error:
            claims.require("approver", "supervisor")
        assert error.value.status == 403
    else:
        with pytest.raises(APIError):
            claims.customer_scope()


@pytest.mark.parametrize(
    "change",
    [
        {"exp": 1},
        {"iss": "different-app"},
        {"aud": "different-api"},
        {"customer_id": None},
        {"unexpected": "value"},
    ],
)
def test_invalid_application_claims_return_one_safe_error(change):
    """Reject expired or inconsistent application tokens without reflecting their contents."""
    claims = {
        "sub": "usr_alice",
        "sandbox_id": "sbx_tokens",
        "customer_id": "cus_alice",
        "role": "customer",
        "iss": "relay-demo",
        "aud": "relay-api",
        "iat": 1,
        "nbf": 1,
        "exp": int((datetime.now(UTC) + timedelta(minutes=5)).timestamp()),
        **change,
    }
    token = jwt.encode(claims, KEY, algorithm="HS256")
    with pytest.raises(APIError) as error:
        Tokens(settings()).decode(token)
    assert error.value.status == 401
    assert token not in str(error.value)


@pytest.mark.parametrize(
    "value", [{"customer_id": "cus_bob"}, {"sandbox_id": "sbx_foreign"}, {"backend": "naive"}]
)
def test_creation_cannot_accept_identity_or_policy_override(value):
    """Only authentication and server configuration select trusted context."""
    with pytest.raises(ValidationError):
        EmptyInput.model_validate(value)


@pytest.mark.parametrize(
    "value",
    [
        {"text": " "},
        {"text": "x\x00y"},
        {"text": "x" * 2001},
        {"text": "hello", "attachments": ["x"] * 5},
        {"text": "hello", "attachments": ["x" * 8001]},
    ],
)
def test_intake_has_bounded_valid_text(value):
    """Fail at admission instead of causing unbounded storage or a database error."""
    with pytest.raises(ValidationError):
        MessageInput.model_validate(value)


def test_exact_input_fingerprint_and_strict_decisions():
    """Retry comparison includes attachments, while boolean strings cannot authorize anything."""
    value = MessageInput(text="Hello", attachments=["Receipt"])
    assert message_digest(value) == message_digest(value.model_copy())
    assert message_digest(value) != message_digest(value.model_copy(update={"attachments": []}))
    with pytest.raises(ValidationError):
        ApprovalInput.model_validate({"approved": "true", "note": "Approved"})
    with pytest.raises(ValidationError):
        ApprovalInput(approved=False, note=" ")


def test_local_key_setup_preserves_existing_credentials(tmp_path: Path):
    """Generate once, preserve unrelated values and keep the settings file private."""
    path = tmp_path / ".env"
    path.write_text("OPENAI_API_KEY=private-test-value\nAPI_SIGNING_KEY=\n")
    ensure_signing_key(path)
    first = path.read_text()
    ensure_signing_key(path)
    assert path.read_text() == first
    assert "OPENAI_API_KEY=private-test-value" in first
    assert path.stat().st_mode & 0o777 == 0o600
    assert len(first.split("API_SIGNING_KEY=", 1)[1].strip()) >= 32


def test_error_shape_preserves_auth_and_retry_semantics():
    """Expose a stable envelope with the protocol headers clients need."""
    rate = error_response(APIError(429, "rate_limited", "Wait", retry_after=10), "req_example")
    assert rate.headers["Retry-After"] == "10"
    assert (
        rate.body
        == b'{"error":{"code":"rate_limited","message":"Wait","request_id":"req_example"}}'
    )
    assert (
        error_response(APIError(401, "unauthorized", "Sign in"), "req_example").headers[
            "WWW-Authenticate"
        ]
        == "Bearer"
    )
