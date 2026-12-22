"""Adapt explicit Pydantic contracts to the pinned SDK's tool registration metadata."""

from collections.abc import Awaitable, Callable

from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.mcpserver.tools import Tool
from mcp.server.mcpserver.utilities.func_metadata import FuncMetadata
from mcp.types import ToolAnnotations
from pydantic import BaseModel

from relay.domain.errors import DomainError
from relay.mcp_servers.contracts import Input


class StrictMetadata(FuncMetadata):
    """Validate the raw JSON arguments without parsing numeric strings as numbers."""

    def validate_arguments(self, arguments_to_validate: dict[str, object]) -> dict[str, object]:
        """Preserve exact wire types before the SDK calls the handler."""
        return self.arg_model.model_validate(arguments_to_validate).model_dump_one_level()


def tool[I: Input, O: BaseModel](
    name: str,
    description: str,
    inputs: type[I],
    outputs: type[O],
    handler: Callable[[I], Awaitable[O]],
    *,
    read_only: bool,
) -> Tool:
    """Keep business adapters small while publishing strict input and output schemas."""

    async def invoke(**arguments: object) -> O:
        try:
            return await handler(inputs.model_validate(arguments))
        except DomainError as exc:
            raise ToolError(f"{exc.code}: {exc}") from None

    return Tool(
        name=name,
        description=description,
        fn=invoke,
        is_async=True,
        parameters=inputs.model_json_schema(),
        fn_metadata=StrictMetadata(
            arg_model=inputs, output_model=outputs, output_schema=outputs.model_json_schema()
        ),
        annotations=ToolAnnotations(
            read_only_hint=read_only,
            idempotent_hint=True,
            destructive_hint=not read_only,
            open_world_hint=False,
        ),
    )
