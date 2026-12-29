"""Exercise the same stdio entry point used through a tools-only router."""

import sys

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from fmod_direct.bridge import Settings, StudioClient
from fmod_direct.server import make_server


@pytest.mark.parametrize("mode,count", [("inspect", 40), ("edit", 98), ("publish", 101)])
async def test_offline_guide_preserves_access(tmp_path, mode, count, monkeypatch):
    async def unexpected_request(*args, **kwargs):
        pytest.fail("A help request contacted Studio")

    monkeypatch.setattr(StudioClient, "_run", unexpected_request)
    project = tmp_path / "demo.fspro"
    project.touch()
    server = make_server(Settings(project=project, mode=mode))
    tools = {tool.name: tool for tool in await server.list_tools()}
    assert len(tools) == count
    assert tools["fmod_studio_guide"].annotations.readOnlyHint
    _, info = await server.call_tool("fmod_studio_guide", {})
    assert info["access"] == mode and info["section"] == "index"
    for topic in info["sections"]:
        _, guide = await server.call_tool("fmod_studio_guide", {"section": topic})
        assert guide["skill"] == "fmod-studio" and guide["section"] == topic
        assert guide["content"].startswith("# ") and 350 < len(guide["content"]) < 8000
        assert "../" not in guide["content"] and "F:/" not in guide["content"]


async def test_stdio_guide_whitelist(tmp_path):
    opts = StdioServerParameters(
        command=sys.executable, args=["-m", "fmod_direct.server"], cwd=tmp_path
    )
    async with stdio_client(opts) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        result = await session.call_tool("fmod_studio_guide", {"section": "mcp"})
        assert not result.isError and result.structuredContent["access"] == "inspect"
        assert "event_changes_preview" in result.structuredContent["content"]
        for invalid in ("../LICENSE", "scripts", "unknown"):
            result = await session.call_tool("fmod_studio_guide", {"section": invalid})
            assert result.isError
