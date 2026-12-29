"""Opt-in real Studio checks. Mutating tests need an explicit disposable project."""

import os
import shutil
import sys
import tempfile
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


@pytest.mark.skipif(
    os.getenv("FMOD_TEST_WRITES") != "DISPOSABLE", reason="Requires a disposable project"
)
async def test_mixer_routes_snapshot_vca_and_send(project):
    async with connect(project, "edit") as call:
        label = "Mcp" + uuid.uuid4().hex[:12]
        group = (await call("mixer_group_create", name=label))["result"]["guid"]
        assert group
        with pytest.raises(RuntimeError, match="Cyclic"):
            await call("mixer_group_route", target=group, output_target=group)
        vca = (await call("vca_create", name=label))["result"]["guid"]
        with pytest.raises(RuntimeError, match="Expected"):
            await call("mixer_group_create", name=label + "_Bad", output_target=vca)
        assert not any(
            g["name"] == label + "_Bad" for g in (await call("mixer_group_list"))["result"]
        )

        snapshot = (await call("snapshot_create", name=label))["result"]["guid"]
        for existing in (False, True):
            bound = (
                await call("snapshot_bind_group", snapshot_target=snapshot, group_target=group)
            )["result"]
            linked = (await call("vca_assign", vca_target=vca, strip_target=group))["result"]
            assert bound["bound"] and bound["existing"] is existing
            assert linked["existing"] is existing
        assert (await call("snapshot_info", target=snapshot))["result"]["tracks"] == [
            {"guid": bound["track"], "strip": group}
        ]
        assert (await call("vca_info", target=vca))["result"]["strips"] == [group]

        event = (await call("event_create", name=label))["result"]["guid"]
        other = (await call("event_create", name=label + "_Other"))["result"]["guid"]
        strip = (await call("event_add_track", target=event))["result"]["mixerGroupGuid"]
        with pytest.raises(RuntimeError, match="another event"):
            await call(
                "mixer_send_create", event_target=other, source_group_target=strip, return_name="FX"
            )
        with pytest.raises(RuntimeError, match="Expected"):
            await call("mixer_group_route", target=strip, output_target=group)
        send = (
            await call(
                "mixer_send_create",
                event_target=event,
                source_group_target=strip,
                return_name="FX",
                level_db=-3.5,
            )
        )["result"]
        with pytest.raises(RuntimeError, match="already in use"):
            await call(
                "mixer_send_create", event_target=event, source_group_target=strip, return_name="FX"
            )
        chain = (await call("mixer_effect_list", target=strip))["result"]
        sends = [fx for fx in chain if fx["entity"] == "MixerSend"]
        assert len(sends) == 1 and sends[0]["guid"] == send["sendGuid"]
        assert sends[0]["returnBus"] == send["returnBus"] and sends[0]["level_db"] == -3.5


@pytest.mark.skipif(
    os.getenv("FMOD_TEST_WRITES") != "DISPOSABLE", reason="Requires a disposable project"
)
async def test_automation_drivers_retries_and_precision(project):
    async with connect(project, "edit") as call:
        label = "Curve" + uuid.uuid4().hex[:12]
        event = (await call("event_create", name=label))["result"]["guid"]
        other = (await call("event_create", name=label + "Other"))["result"]["guid"]
        strip = (await call("event_add_track", target=event))["result"]["mixerGroupGuid"]
        base = {"target": strip, "property": "volume"}
        timeline = {**base, "driver": event, "driver_type": "timeline"}
        with pytest.raises(RuntimeError, match="Timeline must belong"):
            await call("automation_add", **base, driver=other, driver_type="timeline")
        with pytest.raises(RuntimeError, match="Expected"):
            await call("automation_add", **base, driver=event)
        assert not (await call("automation_list", **base))["result"]["curves"]
        points = [[0, -9], [0.712345678, -3]]
        first = (await call("automation_add_curve", **timeline, points=points))["result"]
        assert first["added"] == 2
        retry = (await call("automation_add_curve", **timeline, points=points))["result"]
        assert retry["guid"] == first["guid"] and retry["added"] == 0
        with pytest.raises(RuntimeError, match="already exists"):
            await call("automation_add_curve", **timeline, points=[[1, -6], [0, -8]])
        single = (await call("automation_add", **timeline, position=0, value=-9))["result"]
        assert single["curveGuid"] == first["guid"] and single["added"] == 0
        param = (await call("parameter_add", event_target=event, name=label))["result"]
        with pytest.raises(RuntimeError, match="driver range"):
            await call("automation_add", **base, driver=param["guid"], position=2)
        second = (
            await call(
                "automation_add", **base, driver="parameter:/" + label, position=0.25, value=-5
            )
        )["result"]
        again = (
            await call("automation_add", **base, driver=param["proxyGuid"], position=0.25, value=-5)
        )["result"]
        assert again["curveGuid"] == second["curveGuid"] and again["added"] == 0
        curves = (await call("automation_list", **base))["result"]["curves"]
        assert len(curves) == 2
        by_id = {c["guid"]: c for c in curves}
        assert by_id[first["guid"]]["points"] == points
        assert by_id[second["curveGuid"]]["driverGuid"] == param["guid"]
        assert by_id[second["curveGuid"]]["points"] == [[0.25, -5]]


@pytest.mark.skipif(
    os.getenv("FMOD_TEST_WRITES") != "DISPOSABLE", reason="Requires a disposable project"
)
async def test_parameter_range_and_label_edits(project):
    async with connect(project, "edit") as call:
        name = "Param" + uuid.uuid4().hex[:12]
        event = (await call("event_create", name=name))["result"]["guid"]
        await call(
            "parameter_add",
            event_target=event,
            name=name,
            param_type="UserEnumeration",
            labels=["A", "B"],
        )
        preset = {"event_target": event, "parameter_name": name}
        expanded = (await call("parameter_set_labels", **preset, labels=["A", "B", "C", "D"]))[
            "result"
        ]
        assert expanded["maximum"] == 4
        await call("parameter_set_initial", **preset, value=3)
        with pytest.raises(RuntimeError, match="initial value"):
            await call("parameter_set_labels", **preset, labels=["A", "B"])
        for value in (4, 1.25, -1):
            with pytest.raises(RuntimeError, match="parameter range"):
                await call("parameter_set_initial", **preset, value=value)
        actual = (await call("parameter_list", event_target=event))["result"][0]
        assert actual["initial"] == 3 and actual["labels"] == expanded["labels"]
        await call("parameter_set_initial", **preset, value=1)
        await call("parameter_set_labels", **preset, labels=["A", "B"])
        actual = (await call("parameter_list", event_target=event))["result"][0]
        assert actual["maximum"] == 2 and actual["labels"] == ["A", "B"]
        step = name + "Step"
        discrete = (
            await call(
                "parameter_add",
                event_target=event,
                name=step,
                param_type="UserDiscrete",
                min=2,
                max=6,
            )
        )["result"]
        assert discrete["initial"] == 2 and discrete["maximum"] == 7
        await call("parameter_set_initial", event_target=event, parameter_name=step, value=6)
        for value in (7, 2.5):
            with pytest.raises(RuntimeError, match="parameter range"):
                await call(
                    "parameter_set_initial", event_target=event, parameter_name=step, value=value
                )
            with pytest.raises(RuntimeError, match="parameter range"):
                await call("event_parameter_cursor", event_target=event, name=step, value=value)
        negative = (
            await call("parameter_add", event_target=event, name=name + "Neg", min=-6, max=-2)
        )["result"]
        assert negative["initial"] == -2


@pytest.mark.skipif(
    os.getenv("FMOD_TEST_WRITES") != "DISPOSABLE", reason="Requires a disposable project"
)
async def test_duplicate_names_and_destinations(project):
    async with connect(project, "edit") as call:
        name = "Clash" + uuid.uuid4().hex[:12]
        for kind in ("event", "bank", "snapshot", "mixer_group", "vca"):
            await call(kind + "_create", name=name)
            with pytest.raises(RuntimeError, match="already in use"):
                await call(kind + "_create", name=name.lower())
            if kind == "vca":
                continue
            other = (await call(kind + "_create", name=name + "B"))["result"]["guid"]
            if kind == "event":
                with pytest.raises(RuntimeError, match="already in use"):
                    await call(
                        "event_changes_preview", changes=[{"target": other, "name": name.lower()}]
                    )
                with pytest.raises(RuntimeError, match="already in use"):
                    await call("folder_create", path=name.lower() + "/Child")
            if kind == "mixer_group":
                nested = (await call("mixer_group_create", name=name, output_target=other))[
                    "result"
                ]["guid"]
                with pytest.raises(RuntimeError, match="already in use"):
                    await call("mixer_group_route", target=nested, output_target="bus:/")
            rename = "event_set_name" if kind == "event" else kind + "_rename"
            with pytest.raises(RuntimeError, match="already in use"):
                await call(rename, target=other, name=name)
            assert (await call(kind + "_info", target=other))["result"]["name"] == name + "B"


@pytest.mark.skipif(
    os.getenv("FMOD_TEST_WRITES") != "SAVE_AND_BUILD_DISPOSABLE",
    reason="Requires a fresh disposable project and explicit permission to save and build",
)
async def test_publish_copy(project):
    """Import a uniquely named WAV, save, then build one bank in a fresh temporary copy."""
    root = project.parent
    if root.parent != Path(tempfile.gettempdir()).resolve():
        pytest.fail("Use a fresh project directory immediately under the system temp directory")
    assets = root / "Assets"
    wav = (assets / os.environ["FMOD_TEST_AUDIO"]).resolve(strict=True)
    bank, platform = os.environ["FMOD_TEST_BANK"], os.environ["FMOD_TEST_PLATFORM"]
    if not wav.is_relative_to(assets) or wav.suffix.lower() != ".wav" or not wav.is_file():
        pytest.fail("FMOD_TEST_AUDIO must name a WAV in this copy's Assets directory")
    if any(
        not x or x in {".", ".."} or "/" in x or "\\" in x or ":" in x for x in (bank, platform)
    ):
        pytest.fail("Expected simple bank and platform names")
    if any(p.resolve() != p for p in root.rglob("*")):
        pytest.fail("The copy must not contain links to other directories")
    async with connect(project, "publish") as call:
        info = (await call("project_get_info"))["result"]
        if Path(info["assets_directory"]).resolve() != assets:
            pytest.fail("The copy must use its own Assets directory")
        build = (await call("project_build_info"))["result"]
        output = root / "Build"
        if (root / build["output"]).resolve() != output or output.exists() or build["subfolders"]:
            pytest.fail(
                "Use a fresh copy with the default local Build directory and flat bank layout"
            )
        if build["banks"].count(bank) != 1 or build["platforms"].count(platform) != 1:
            pytest.fail("Choose a unique root bank and a valid platform")
        bank_path = "bank:/" + bank
        await call("bank_info", target=bank_path)
        label = "McpPublish" + uuid.uuid4().hex[:12]
        source = root / (label + ".wav")
        shutil.copyfile(wav, source)
        asset = (await call("audio_import", file_path=str(source)))["result"]
        assert asset["name"] == source.name and not asset["replaced"]
        dest = assets / source.name
        assert dest.read_bytes() == source.read_bytes()
        with pytest.raises(RuntimeError, match="would overwrite"):
            await call("audio_import", file_path=str(source))
        with pytest.raises(RuntimeError, match="GUID does not match"):
            await call(
                "audio_import",
                file_path=str(source),
                replace_audio_guid="{" + str(uuid.uuid4()) + "}",
            )
        assert dest.read_bytes() == source.read_bytes()
        reused = (await call("audio_import", file_path=str(dest)))["result"]
        assert reused["reused"] and reused["guid"] == asset["guid"]
        replaced = (
            await call("audio_import", file_path=str(source), replace_audio_guid=asset["guid"])
        )["result"]
        assert replaced["replaced"] and replaced["guid"] == asset["guid"]
        event = (await call("event_create", name=label, bank=bank_path, audio_guid=asset["guid"]))[
            "result"
        ]
        guid = event["guid"]
        await call("event_set_volume", target=guid, db=-5)
        live = (await call("event_inspect", target=guid))["result"]
        assert live["volume_db"] == pytest.approx(-5) and live["banks"] == [bank_path]
        usage = (await call("audio_usage", audio_guid=asset["guid"]))["result"]
        assert usage["total"] == 1 and usage["items"][0]["guid"] == guid
        saved = (await call("project_save", confirm_project=str(project)))["result"]
        assert saved["save_invoked"]
        (copy,) = assets.rglob(source.name)
        assert copy.read_bytes() == source.read_bytes()
        assert any(
            label in xml.read_text("utf-8-sig")
            for xml in (root / "Metadata" / "Event").glob("*.xml")
        )
        built = (await call("project_build", banks=[bank], platforms=[platform]))["result"]
        size = (output / platform / (bank + ".bank")).stat().st_size
        assert built["studio_confirmed"] and size > 0
        print("Saved", event["path"], guid, asset["guid"], bank, platform, size, "bytes")


@pytest.mark.skipif(
    os.getenv("FMOD_TEST_WRITES") != "DISPOSABLE", reason="Requires a disposable project"
)
async def test_batch_preview_rejects_replaced_bank_and_bus_at_same_path(project):
    async with connect(project, "edit") as call:
        name = "Route" + uuid.uuid4().hex[:12]
        event = (await call("event_create", name=name))["result"]["guid"]
        patch = [
            {"target": event, "banks": ["bank:/" + name], "bus": "bus:/" + name, "volume_db": -7}
        ]
        for kind in ("bank", "mixer_group"):
            await call(kind + "_create", name=name)
        original = (await call("event_inspect", target=event))["result"]
        for kind in ("bank", "mixer_group"):
            preview = await call("event_changes_preview", changes=patch)
            after = preview["result"][0]["after"]
            target = after["bank_guids"][0] if kind == "bank" else after["bus_guid"]
            await call(kind + "_rename", target=target, name=name + "Old")
            await call(kind + "_create", name=name)
            with pytest.raises(RuntimeError, match="Stale preview"):
                await call("event_changes_apply", token=preview["token"])
            assert (await call("event_inspect", target=event))["result"] == original
        fresh = await call("event_changes_preview", changes=patch)
        applied = await call("event_changes_apply", token=fresh["token"])
        assert applied["result"]["events"] == [fresh["result"][0]["after"]]
        undo = await call(
            "event_changes_preview",
            changes=[
                {
                    "target": event,
                    "banks": [],
                    "bus": original["bus"],
                    "volume_db": original["volume_db"],
                }
            ],
        )
        await call("event_changes_apply", token=undo["token"])
        assert (await call("event_inspect", target=event))["result"] == original


@pytest.mark.skipif(
    os.getenv("FMOD_TEST_WRITES") != "DISPOSABLE", reason="Requires a disposable project"
)
async def test_markers_keep_unique_names_and_event_ownership(project):
    async with connect(project, "edit") as call:
        name = "Marker" + uuid.uuid4().hex[:12]
        event = (await call("event_create", name=name))["result"]["guid"]
        other = (await call("event_create", name=name + "Other"))["result"]["guid"]
        track = (await call("event_add_marker_track", target=event))["result"]["guid"]
        wrong = (await call("event_add_marker_track", target=other))["result"]["guid"]
        marker = (await call("marker_add_named", track_target=track, name="Hit", position=0.25))[
            "result"
        ]["guid"]
        loop = (
            await call("marker_add_region", track_target=track, name="Loop", position=1, length=0.5)
        )["result"]["guid"]
        with pytest.raises(RuntimeError, match="already in use"):
            await call("marker_rename", target=loop, name="Hit")
        with pytest.raises(RuntimeError, match="already in use"):
            await call("marker_add_region", track_target=track, name="hit", position=2, length=1)
        with pytest.raises(RuntimeError, match="another event"):
            await call(
                "marker_add_transition", track_target=wrong, position=3, destination_target=marker
            )
        assert not (await call("marker_list", track_target=wrong))["result"]
        markers = (await call("marker_list", track_target=track))["result"]
        assert {m["guid"]: m["name"] for m in markers} == {marker: "Hit", loop: "Loop"}
