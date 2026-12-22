"""Trusted handbook search and internal numbered-policy lookup."""

from collections.abc import Callable

from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.mcpserver.tools import Tool

from relay.mcp_servers.contracts import PolicyInput, PolicyOutput, SearchInput
from relay.mcp_servers.registration import tool
from relay.policy.schema import PolicyDocument
from relay.policy.search import PolicySearch, SearchResult


def policy_tools(
    policies: PolicyDocument, search_provider: Callable[[], PolicySearch]
) -> list[Tool]:
    """Keep shared policy reads independent of visitor identity and mutable customer text."""

    async def search(args: SearchInput) -> SearchResult:
        try:
            return await search_provider().search(args.query)
        except ValueError as exc:
            raise ToolError(str(exc)) from None

    async def policy(args: PolicyInput) -> PolicyOutput:
        rule = policies.rules[args.policy_id]
        return PolicyOutput(
            policy_id=args.policy_id,
            title=rule.title,
            check=rule.check,
            description=rule.description,
        )

    return [
        tool(
            "search_policies",
            "Search the reviewed customer-facing handbook using full-text and semantic ranking. Cite its source; do not invent promises beyond the returned text.",
            SearchInput,
            SearchResult,
            search,
            read_only=True,
        ),
        tool(
            "get_policy",
            "Read a numbered internal rule P-01 through P-12. Internal approval thresholds must not be disclosed to customers.",
            PolicyInput,
            PolicyOutput,
            policy,
            read_only=True,
        ),
    ]
