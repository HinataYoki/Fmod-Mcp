# Derived from Daniel Hodgetts' Dans_Fmod_Studio_MCP v0.4.0 (Apache-2.0).
# Modified for FMOD Direct MCP: explicit client injection, local policies and Studio 2.04.
from fmod_direct.constants import MAX_NAME_LENGTH, MAX_OBJECTS_READ
from fmod_direct.error_codes import ErrorCode, FmodMCPError
from fmod_direct.tools._common import js_info, js_list


def _check_name(name: str) -> None:
    if not name or not name.strip():
        raise FmodMCPError(ErrorCode.VALUE_OUT_OF_RANGE, "name must not be empty")
    if len(name) > MAX_NAME_LENGTH:
        raise FmodMCPError(ErrorCode.VALUE_OUT_OF_RANGE, f"name too long ({MAX_NAME_LENGTH} max)")


def register(mcp, client):

    @mcp.tool()
    async def event_info(target: str) -> dict[str, object]:
        """Get an event's guid, name, path and maxVoices.

        Args:
            target: event:/ path or {guid}.
        """
        return await client.execute(
            "var o=L(p.target);var mx=null;"
            "try{mx=o.automatableProperties?o.automatableProperties.maxVoices:null;}catch(__e){}"
            "return {guid:G(o),name:N(o),path:P(o),maxVoices:mx};",
            target=target,
        )

    @mcp.tool()
    async def event_list() -> dict[str, object]:
        """List every event in the project (capped)."""
        return await client.execute(
            js_list("studio.project.model.Event.findInstances()", MAX_OBJECTS_READ)
        )

    @mcp.tool()
    async def event_lookup(target: str) -> dict[str, object]:
        """Resolve an event reference to its canonical event:/ path and guid.

        Args:
            target: A path (event:/...) or {guid}.
        """
        return await client.execute(js_info("L(p.target)"), target=target)

    @mcp.tool()
    async def event_set_name(target: str, name: str) -> dict[str, object]:
        """Rename an event.

        Args:
            target: event:/ path or {guid}.
            name: New name.
        """
        _check_name(name)
        return await client.execute(
            "var o=L(p.target,'Event');o.name=p.name;return {guid:G(o),name:N(o),path:P(o)};",
            target=target,
            name=name,
        )

    @mcp.tool()
    async def event_set_folder(target: str, folder: str) -> dict[str, object]:
        """Move an event into a folder (or the master folder root).

        Args:
            target: event:/ path or {guid}.
            folder: event:/ folder path or {guid}.
        """
        return await client.execute(
            "var o=L(p.target,'Event');o.folder=p.folder==='event:/'?project.workspace.masterEventFolder:"
            "L(p.folder,'EventFolder');return {guid:G(o),path:P(o)};",
            target=target,
            folder=folder,
        )

    @mcp.tool()
    async def event_add_track(target: str, name: str | None = None) -> dict[str, object]:
        """Add a group (audio) track to an event's timeline.

        Returns two distinct GUIDs — a track and its mixer group are
        different objects. Use `trackGuid` for `sound_add_to_track`
        (placing instruments on the timeline). Use `mixerGroupGuid` for
        `automation_add_curve`, `mixer_group_volume`, `mixer_effect_add`,
        and anything else that operates on the mixer strip — a track
        itself has no `addAutomator()`.

        Args:
            target: event:/ path or {guid}.
            name: Optional mixer-group name for the track ("Audio 1" by default).
        """
        _check_name(name) if name else None
        body = "var e=L(p.target,'Event');var t=e.addGroupTrack();"
        if name:
            body += "t.mixerGroup.name=p.name;"
        body += "return {trackGuid:G(t),mixerGroupGuid:G(t.mixerGroup),name:N(t.mixerGroup)};"
        return await client.execute(body, target=target, name=name)

    @mcp.tool()
    async def event_list_tracks(target: str, include_master: bool = True) -> dict[str, object]:
        """List an event's group tracks (mixer-group name + both guids each).

        Args:
            target: event:/ path or {guid}.
            include_master: Whether to include the event's master track (True).
        """
        return await client.execute(
            "var e=L(p.target);var out=[];"
            "var rel=e.relationships.groupTracks;"
            "var arr=(rel&&rel.destinations)?rel.destinations:[];"
            "for(var i=0;i<arr.length;i++){"
            "var mg=arr[i].mixerGroup;"
            "out.push({trackGuid:G(arr[i]),mixerGroupGuid:mg?G(mg):null,"
            "name:mg?N(mg):null});}"
            "if(p.include_master!==false){"
            "var mt=e.masterTrack;var mmg=mt.mixerGroup;"
            "out.push({trackGuid:G(mt),mixerGroupGuid:mmg?G(mmg):null,name:'Master'});}"
            "return out;",
            target=target,
            include_master=include_master,
        )

    @mcp.tool()
    async def event_timeline_cursor(target: str, position: float) -> dict[str, object]:
        """Scrub an event's timeline cursor to a position (in seconds).

        Args:
            target: event:/ path or {guid}.
            position: Cursor position in seconds (>= 0).
        """
        if position < 0:
            raise FmodMCPError(ErrorCode.VALUE_OUT_OF_RANGE, "position must be >= 0")
        return await client.execute(
            "var o=L(p.target);o.timeline.setCursorPosition(p.position);return {position:p.position};",
            target=target,
            position=position,
        )
