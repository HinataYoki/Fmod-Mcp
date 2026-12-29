import sys
import time

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import ValidationError

from fmod_direct.bridge import Settings, StudioClient
from fmod_direct.server import DISK, READ, make_server
from fmod_direct.tools.changes import Change, Previews


@pytest.mark.parametrize("mode", ["edit", "publish", "typo"])
def test_writes_require_explicit_project(mode):
    with pytest.raises(ValueError):
        Settings(mode=mode)


def test_wrong_file_type(tmp_path):
    source = tmp_path / "sample.txt"
    source.touch()
    with pytest.raises(ValueError, match="fspro"):
        Settings(project=source, mode="edit")


async def test_modes_are_distinct(tmp_path):
    target = tmp_path / "Demo.fspro"
    target.touch()
    names = {}
    for mode in ("inspect", "edit", "publish"):
        server = make_server(Settings(project=target, mode=mode))
        tools = await server.list_tools()
        names[mode] = {tool.name for tool in tools}
        assert len(tools) == len(names[mode])
        for tool in tools:
            assert tool.annotations.readOnlyHint == (tool.name in READ)
            assert tool.outputSchema and tool.inputSchema
            assert tool.inputSchema["additionalProperties"] is False
            assert not tool.name.endswith("_delete") and "eval" not in tool.name
    assert names["inspect"] == READ
    assert names["edit"] > READ and "event_create" in names["edit"]
    assert names["publish"] - names["edit"] == DISK
    assert not names["edit"] & DISK
    assert "project_save_all" not in names["publish"]


async def test_real_stdio_startup_needs_no_studio():
    command = StdioServerParameters(command=sys.executable, args=["-m", "fmod_direct.server"])
    async with stdio_client(command) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        assert {tool.name for tool in (await session.list_tools()).tools} == READ
        denied = await session.call_tool("event_create", {"name": "Sample"})
        assert denied.isError
        extra = await session.call_tool("fmod_studio_guide", {"secton": "delivery"})
        assert extra.isError and "secton" in extra.content[0].text


@pytest.mark.parametrize(
    "fields", [{}, {"max_voices": 0}, {"volume_db": 500}, {"gain": 0}, {"banks": [""]}]
)
def test_bad_event_patch(fields):
    with pytest.raises(ValidationError):
        Change(target="event:/Test", **fields)


def test_token_one_use_and_timeout(monkeypatch):
    plans = Previews()
    monkeypatch.setattr(time, "monotonic", lambda: 10.0)
    token = plans.add("events", [1])
    assert plans.take(token, "events") == [1]
    with pytest.raises(ValueError):
        plans.take(token, "events")
    token = plans.add("events", [2])
    monkeypatch.setattr(time, "monotonic", lambda: 311.0)
    with pytest.raises(ValueError):
        plans.take(token, "events")


async def test_read_only_curve_query_cannot_add_automator(monkeypatch):
    commands = []

    async def capture(self, command, **params):
        commands.append(command)
        return {"result": []}

    monkeypatch.setattr(StudioClient, "execute", capture)
    await make_server(Settings()).call_tool("automation_list", {"target": "bus:/Example"})
    assert len(commands) == 1
    assert ".addAutomator(" not in commands[0] and ".automators" in commands[0]


async def test_schema_rejections_precede_any_connection(tmp_path, monkeypatch):
    project = tmp_path / "test.fspro"
    project.touch()
    calls = []

    async def capture(self, *args, **kwargs):
        calls.append(args)
        return {"result": True}

    monkeypatch.setattr(StudioClient, "_run", capture)
    server = make_server(Settings(mode="publish", project=project))
    directory = tmp_path / "folder.wav"
    directory.mkdir()
    for name, args in [
        ("audio_import", {"file_path": str(directory)}),
        ("event_create", {"name": "Test", "bank_path": "bank:/SFX"}),
        ("event_create", {"name": "Test", "folder": " "}),
        ("event_create", {"name": ".."}),
        ("folder_create", {"path": "SFX/Hit\nFX"}),
        ("event_changes_preview", {"changes": [{"target": "event:/A", "name": "."}]}),
        ("bank_create", {"name": "wrong/path"}),
        ("snapshot_create", {"name": " leading"}),
        ("event_set_name", {"target": "event:/Test", "name": "New\nName"}),
        (
            "sound_add_to_track",
            {
                "event_target": "event:/Test",
                "track_target": "id",
                "sound_type": "SingleSound",
                "start": -0.1,
            },
        ),
        ("event_set_volume", {"target": "event:/Hit", "db": -2, "apply": False}),
        ("event_spatializer", {"event_target": "event:/Test", "minimum": 2, "maximum": 1}),
        ("project_build", {"banks": [], "platforms": ["Desktop"]}),
        ("project_save", {"confirm_project": str(tmp_path / "other.fspro")}),
        (
            "parameter_add",
            {"event_target": "event:/Test", "name": "Mood", "param_type": "UserEnumeration"},
        ),
        (
            "parameter_add",
            {
                "event_target": "event:/Test",
                "name": "Count",
                "param_type": "UserDiscrete",
                "max": 2.5,
            },
        ),
        (
            "parameter_set_labels",
            {"event_target": "event:/Test", "parameter_name": "Mat", "labels": ["A", "A"]},
        ),
        (
            "parameter_set_labels",
            {"event_target": "event:/Test", "parameter_name": "Mat", "labels": ["A", " B"]},
        ),
        ("event_changes_preview", {"changes": [{"target": "event:/A", "db": -6}]}),
        ("event_changes_apply", {"token": "expired"}),
    ]:
        with pytest.raises(Exception) as caught:
            await server.call_tool(name, args)
        assert str(caught.value)
    assert calls == []


async def test_server_uses_server_side_plan(tmp_path, monkeypatch):
    project = tmp_path / "test.fspro"
    project.touch()
    captured = []

    async def fake(self, command, **params):
        captured.append(params)
        if "expected" in params:
            return {"result": {"applied": 1}}
        return {"result": [{"before": {"name": "Old"}, "after": {"name": "New"}}]}

    monkeypatch.setattr(StudioClient, "execute", fake)
    server = make_server(Settings(mode="edit", project=project))
    _, result = await server.call_tool(
        "event_changes_preview", {"changes": [{"target": "event:/Old", "name": "New"}]}
    )
    token = result["token"]
    await server.call_tool("event_changes_apply", {"token": token})
    assert captured[1]["expected"] == result["result"]
    assert captured[0]["items"] == captured[1]["items"]
    with pytest.raises(Exception, match="used or expired"):
        await server.call_tool("event_changes_apply", {"token": token})
    assert len(captured) == 2


async def test_curve_arguments_keep_precision_outside_studio_script(tmp_path, monkeypatch):
    project = tmp_path / "test.fspro"
    project.touch()
    server = make_server(Settings(mode="edit", project=project))
    commands = []

    async def capture(self, command, **params):
        commands.append((command, params))
        return {"result": {"guid": "curve"}}

    monkeypatch.setattr(StudioClient, "execute", capture)
    base = {
        "target": "track",
        "property": "volume",
        "driver": "event:/Test",
        "driver_type": "timeline",
    }
    for invalid in ([], [[0, -6], [0, -3]], [[-1, -3]], [[1, 2, 3]], [[0, float("inf")]]):
        with pytest.raises(ToolError):
            await server.call_tool("automation_add_curve", {**base, "points": invalid})
    assert not commands
    points = [[0.712345678, -1.23456789]]
    await server.call_tool("automation_add_curve", {**base, "points": points})
    await server.call_tool(
        "automation_add", {**base, "position": points[0][0], "value": points[0][1]}
    )
    assert len(commands) == 2 and commands[0] == commands[1]
    command, params = commands[0]
    assert params["points"] == points
    assert "0.712" not in command and "1.234" not in command
