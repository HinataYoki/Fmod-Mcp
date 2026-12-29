"""Opt-in real Studio checks. Only the last test can modify a disposable project."""

import os
import sys
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

pytestmark = pytest.mark.studio


@pytest.fixture
def project():
    raw = os.getenv("FMOD_TEST_PROJECT")
    if not raw:
        pytest.skip("Set FMOD_TEST_PROJECT to the open local .fspro copy")
    return Path(raw).resolve(strict=True)


@asynccontextmanager
async def connect(path, mode="inspect"):
    opts = StdioServerParameters(
        command=sys.executable,
        args=["-m", "fmod_direct.server", "--mode", mode, "--project", str(path)],
    )
    async with stdio_client(opts) as (read, write), ClientSession(read, write) as session:
        await session.initialize()

        async def call(tool, /, **arguments):
            reply = await session.call_tool(tool, arguments)
            if reply.isError:
                raise RuntimeError(reply.content[0].text)
            assert Path(reply.structuredContent["project"]).resolve() == path
            return reply.structuredContent

        yield call


async def test_live_inventory(project):
    async with connect(project) as call:
        info = (await call("project_get_info"))["result"]
        audit = (await call("project_audit"))["result"]
        assert info["events"] == audit["events"]
        assert info["banks"] == len(audit["banks"])
        results = (await call("event_search", limit=1))["result"]
        assert results["total"] == info["events"]
        if results["items"]:
            event = results["items"][0]
            inspected = (await call("event_inspect", target=event["guid"]))["result"]
            assert inspected["path"] == event["path"]
            check = await call(
                "event_check_contract",
                expected=[
                    {"path": event["path"], "guid": event["guid"], "spatial": event["spatial"]}
                ],
            )
            assert check["result"]["matched"]
        await call("mixer_tree")
        await call("project_build_info")


async def test_live_rejects_another_project(project, tmp_path):
    other = tmp_path / "other.fspro"
    other.touch()
    async with connect(other, "edit") as call:
        with pytest.raises(RuntimeError, match="Project mismatch"):
            await call("project_get_info")


@pytest.mark.skipif(
    os.getenv("FMOD_TEST_WRITES") != "DISPOSABLE", reason="Requires a disposable project"
)
async def test_unsaved_event_and_conflict(project):
    async with connect(project, "edit") as call:
        label = "测试_" + uuid.uuid4().hex[:12]
        event = (await call("event_create", name=label))["result"]
        guid = event["guid"]
        assert event["name"] == label
        for wrong in (
            "bank_rename",
            "marker_rename",
            "sound_set_name",
            "snapshot_rename",
            "mixer_group_rename",
        ):
            with pytest.raises(RuntimeError, match="Expected"):
                await call(wrong, target=guid, name="wrong")
        assert (await call("event_info", target=guid))["result"]["name"] == label
        edit = [{"target": guid, "volume_db": -4.25, "max_voices": 8}]
        stale = await call("event_changes_preview", changes=edit)
        await call("event_set_volume", target=guid, db=-6)
        with pytest.raises(RuntimeError, match="Stale preview"):
            await call("event_changes_apply", token=stale["token"])
        fresh = await call("event_changes_preview", changes=edit)
        result = await call("event_changes_apply", token=fresh["token"])
        assert result["result"]["applied"] == 1
        with pytest.raises(RuntimeError, match="used or expired"):
            await call("event_changes_apply", token=fresh["token"])
        inspected = (await call("event_inspect", target=guid))["result"]
        assert inspected["volume_db"] == pytest.approx(-4.25)
        assert inspected["max_voices"] == 8
        await call("event_spatializer", event_target=guid, minimum=1, maximum=16)
        fx = await call("event_spatializer", event_target=guid, minimum=1.5, maximum=18)
        assert fx["result"]["spatial"] and not fx["result"]["added"]
        preset = await call(
            "parameter_add",
            event_target=guid,
            name=label + "_mat",
            param_type="UserEnumeration",
            labels=["石", "木", "金属"],
        )
        assert preset["result"]["labels"] == ["石", "木", "金属"]
        cursor = await call(
            "event_parameter_cursor", event_target=guid, name=label + "_mat", value="木"
        )
        assert cursor["result"]["cursor"] == 1
        assert cursor["result"]["initial"] == 0
