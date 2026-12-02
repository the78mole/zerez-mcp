from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
import respx
from mcp import Client
from mcp.types import CallToolResult, TextContent

from zerez import ZerezClient
from zerez.mcp_server import create_server

from .test_client import GQL, _handler

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _payload(result: CallToolResult) -> Any:
    assert not result.is_error, result
    if result.structured_content is not None:
        content = result.structured_content
        return content.get("result", content) if isinstance(content, dict) else content
    first = result.content[0]
    assert isinstance(first, TextContent)
    return json.loads(first.text)


async def _call(name: str, args: dict[str, Any] | None = None) -> CallToolResult:
    async with Client(create_server(ZerezClient())) as client:
        return await client.call_tool(name, args or {})


async def test_lists_read_only_tools() -> None:
    async with Client(create_server(ZerezClient())) as client:
        tools = (await client.list_tools()).tools
    names = {t.name for t in tools}
    assert names == {
        "search_units",
        "get_unit",
        "get_certificates",
        "get_certificate_chain",
        "get_document_links",
        "list_norms",
    }
    assert all(t.annotations and t.annotations.read_only_hint for t in tools)


@respx.mock
async def test_search_units_tool() -> None:
    route = respx.post(GQL).mock(side_effect=_handler)
    result = _payload(await _call("search_units", {"keywords": "Multiplus 5000", "take": 5}))
    assert result["totalCount"] == 1
    assert result["items"][0]["unitCode"] == "ZE-KAXY-Z16S-0001"
    variables = json.loads(route.calls.last.request.content)["variables"]
    assert variables["take"] == 5
    assert len(variables["where"]["and"]) == 2


@respx.mock
async def test_get_unit_tool() -> None:
    respx.post(GQL).mock(side_effect=_handler)
    unit = _payload(await _call("get_unit", {"zerez_id": "ZE-KAXY-Z16S-0001"}))
    assert unit["technical"]["ratedCurrent"] == 15.7


@respx.mock
async def test_get_unit_not_found_is_tool_error() -> None:
    respx.post(GQL).mock(
        return_value=httpx.Response(
            200, json={"data": {"unitOverview": {"totalCount": 0, "items": []}}}
        )
    )
    result = await _call("get_unit", {"zerez_id": "ZE-0000-0000-0001"})
    assert result.is_error
    first = result.content[0]
    assert isinstance(first, TextContent)
    assert "No unit found" in first.text


@respx.mock
async def test_document_links_have_urls() -> None:
    respx.post(GQL).mock(side_effect=_handler)
    links = _payload(await _call("get_document_links", {"ident": "ZE-KAXY-Z16S"}))
    assert links[0]["downloadUrl"].endswith("/api/PublicDownload/ABC")
    certs = _payload(await _call("get_certificates", {"ident": "ZE-KAXY-Z16S"}))
    assert "certificateFileStorageLocation" not in certs[0]["certificateFiles"][0]


@respx.mock
async def test_backend_error_is_tool_error() -> None:
    respx.post(GQL).mock(return_value=httpx.Response(200, json={"errors": [{"message": "boom"}]}))
    result = await _call("list_norms")
    assert result.is_error


@pytest.mark.live
async def test_live_get_unit() -> None:
    unit = _payload(await _call("get_unit", {"zerez_id": "ZE-KAXY-Z16S-0001"}))
    assert unit["overview"]["unitCode"] == "ZE-KAXY-Z16S-0001"
