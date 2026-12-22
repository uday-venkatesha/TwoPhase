"""Check strict wire contracts and the service credential before any business action."""

from pathlib import Path

import httpx2
import pytest
from pydantic import ValidationError
from starlette.responses import JSONResponse

from relay.config import Settings
from relay.mcp_servers.app import create_application
from relay.mcp_servers.auth import ServiceTokenAuth
from relay.mcp_servers.contracts import RefundInput
from relay.mcp_servers.registration import StrictMetadata
from relay.mcp_servers.setup_token import ensure_local_token

REFUND = {
    "sandbox_id": "sbx_test",
    "customer_id": "cus_alice",
    "actor_id": "usr_alice",
    "charge_id": "ch_alice_2",
    "amount_cents": 1000,
    "reason": "duplicate_charge",
    "idempotency_key": "test-refund",
}


@pytest.mark.parametrize("amount", [True, False, 1.0, "1000", "1e3", 0, -1, 2**63, None])
def test_wire_metadata_rejects_noninteger_or_invalid_money(amount: object) -> None:
    """Exercise the actual SDK argument validator so numeric-string convenience cannot slip in."""
    metadata = StrictMetadata(arg_model=RefundInput)
    with pytest.raises(ValidationError):
        metadata.validate_arguments({**REFUND, "amount_cents": amount})


def test_extra_fields_and_error_input_are_rejected() -> None:
    """An unexpected model argument is not silently discarded or echoed back."""
    with pytest.raises(ValidationError) as error:
        RefundInput.model_validate({**REFUND, "secret": "never-echo-this"})
    assert "never-echo-this" not in str(error.value)
    assert StrictMetadata(arg_model=RefundInput).validate_arguments(REFUND) == REFUND


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "headers",
    [
        [],
        [("Authorization", "wrong")],
        [("Authorization", "Bearer wrong")],
        [("Authorization", "Bearer " + "x" * 32)] * 2,
    ],
)
async def test_auth_rejects_missing_malformed_wrong_and_duplicate_headers(headers: list) -> None:
    """No unauthenticated request reaches even the underlying HTTP application."""
    app = ServiceTokenAuth(JSONResponse({"reached": True}), "x" * 32)
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app)) as client:
        for method in ("GET", "POST", "OPTIONS", "DELETE"):
            response = await client.request(method, "http://localhost/mcp", headers=headers)
            assert response.status_code == 401
            assert response.json() == {"error": "unauthorized"}
            assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.asyncio
async def test_auth_accepts_exact_credential() -> None:
    """HTTP authentication schemes are case-insensitive; credential bytes are exact."""
    app = ServiceTokenAuth(JSONResponse({"reached": True}), "x" * 32)
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app)) as client:
        response = await client.get(
            "http://localhost/mcp", headers={"Authorization": "bearer " + "x" * 32}
        )
    assert response.status_code == 200


def test_setup_generates_private_token_once(tmp_path: Path) -> None:
    """Repeated setup preserves an existing credential and all unrelated settings."""
    path = tmp_path / ".env"
    path.write_text("APP_ENV=test\nINTERNAL_SERVICE_TOKEN=\n")
    ensure_local_token(path)
    original = path.read_text()
    ensure_local_token(path)
    assert path.read_text() == original
    assert original.startswith("APP_ENV=test\n")
    assert len(original.split("INTERNAL_SERVICE_TOKEN=")[1].strip()) >= 32
    assert path.stat().st_mode & 0o777 == 0o600


def test_server_refuses_missing_credential() -> None:
    """Non-server commands may omit the credential; serving must fail closed."""
    settings = Settings(internal_service_token=None)
    with pytest.raises(ValueError, match="INTERNAL_SERVICE_TOKEN is required"):
        create_application("customers", settings)


@pytest.mark.parametrize("token", ["short", "x" * 257, "x" * 31 + " ", "x" * 31 + "\x00"])
def test_config_rejects_invalid_tokens_without_echoing(token: str) -> None:
    """Control bytes and weak or oversized configured secrets fail before serving."""
    with pytest.raises(ValidationError) as error:
        Settings(internal_service_token=token)
    assert token not in str(error.value)
