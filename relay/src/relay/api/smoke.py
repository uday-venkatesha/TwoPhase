"""Exercise a running local fake gateway without printing or saving bearer credentials."""

import asyncio
import sys
from typing import cast

import httpx2

from relay.llm.types import JsonObject


async def smoke() -> None:
    """Drive the scripted customer and reviewer through real HTTP and replay the final stream."""
    async with httpx2.AsyncClient(base_url="http://127.0.0.1:8000", timeout=30) as client:

        async def call(
            method: str,
            path: str,
            token: str | None = None,
            *,
            body: JsonObject | None = None,
            key: str | None = None,
        ) -> JsonObject:
            headers = {"Authorization": "Bearer " + token} if token else {}
            if key:
                headers["Idempotency-Key"] = key
            response = await client.request(method, path, json=body, headers=headers)
            response.raise_for_status()
            return cast(JsonObject, response.json())

        async def wait(run_id: str, status: str, token: str) -> JsonObject:
            async with asyncio.timeout(45):
                while True:
                    row = await call("GET", "/api/runs/" + run_id, token)
                    if row["status"] == status:
                        return row
                    if row["status"] == "failed":
                        raise RuntimeError("Demo run failed; inspect local operational logs")
                    await asyncio.sleep(0.1)

        sandbox = await call("POST", "/api/sandboxes", body={})
        if sandbox["backend"] != "fake":
            raise ValueError("This scripted smoke requires API_BACKEND=fake")
        tokens = cast(JsonObject, sandbox["tokens"])
        customer, approver = str(tokens["customer"]), str(tokens["approver"])
        thread = await call("POST", "/api/threads", customer, body={}, key="smoke-thread")
        path = f"/api/threads/{thread['id']}/messages"
        first = await call(
            "POST",
            path,
            customer,
            body={"text": "I was charged twice at Corner Cafe."},
            key="smoke-first",
        )
        await wait(str(first["id"]), "complete", customer)
        run = await call(
            "POST",
            path,
            customer,
            body={"text": "Please refund the duplicate."},
            key="smoke-second",
        )
        run_id = str(run["id"])
        confirmation = await wait(run_id, "awaiting_confirmation", customer)
        async with client.stream(
            "GET", f"/api/runs/{run_id}/events", headers={"Authorization": "Bearer " + customer}
        ) as response:
            response.raise_for_status()
            initial: list[str] = []
            async for line in response.aiter_lines():
                if line.startswith("id: "):
                    initial.append(line[4:])
                if line == "event: run.awaiting_confirmation":
                    break
        await call(
            "POST",
            f"/api/confirmations/{confirmation['waiting_id']}",
            customer,
            body={"accepted": True},
        )
        approval = await wait(run_id, "awaiting_approval", customer)
        await call(
            "POST",
            f"/api/approvals/{approval['waiting_id']}/decision",
            approver,
            body={"approved": True, "note": "Reviewed the duplicate charge."},
        )
        final = await wait(run_id, "complete", customer)
        replay: list[str] = []
        async with client.stream(
            "GET",
            f"/api/runs/{run_id}/events",
            headers={"Authorization": "Bearer " + customer, "Last-Event-ID": initial[-1]},
        ) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if line.startswith("id: "):
                    replay.append(line[4:])
        ids = initial + replay
        if ids != [f"{run_id}:{index}" for index in range(1, len(ids) + 1)]:
            raise RuntimeError("Event replay was not contiguous")
        forbidden = await client.get(
            "/api/approvals", headers={"Authorization": "Bearer " + customer}
        )
        if forbidden.status_code != 403:
            raise RuntimeError("Role check failed")
        sys.stdout.write(
            f"sandbox: {sandbox['sandbox_id']}\n"
            "customer approver-route: 403\n"
            f"replayed events: {len(ids)}, contiguous\n"
            f"run: {final['status']}\n{final['output']}\n"
        )


if __name__ == "__main__":
    asyncio.run(smoke())
