# Derived from Daniel Hodgetts' Dans_Fmod_Studio_MCP v0.4.0 (Apache-2.0).
# Modified for FMOD Direct MCP: explicit client injection, local policies and Studio 2.04.
from fmod_direct.constants import MAX_OBJECTS_READ
from fmod_direct.tools._common import check_name, js_list

_SNAPSHOT_FIND = "studio.project.model.Snapshot.findInstances()"


def register(mcp, client):

    @mcp.tool()
    async def snapshot_create(name: str) -> dict[str, object]:
        """Create a mixer snapshot.

        A snapshot captures a set of mixer state changes (group/bus/VCA
        volumes, effect settings) that the game activates as a blendable
        state — e.g. a 'dungeon' or 'night' reverb/level shift layered over
        the base mix. Mixer settings are captured by Studio when you move a
        control while the snapshot is armed; pass the returned path to
        snapshot_bind_group to add a track, then set overrides in Studio.

        Args:
            name: Snapshot name.
        """
        check_name(name)
        return await client.execute(
            "uniqueName(project.workspace.mixer.snapshotList.items,p.name);"
            "var s=studio.project.create('Snapshot');s.name=p.name;"
            "return {guid:G(s),name:N(s),path:P(s)};",
            name=name,
        )

    @mcp.tool()
    async def snapshot_list() -> dict[str, object]:
        """List every mixer snapshot in the project (capped)."""
        return await client.execute(js_list(_SNAPSHOT_FIND, MAX_OBJECTS_READ))

    @mcp.tool()
    async def snapshot_info(target: str) -> dict[str, object]:
        """Get a snapshot's guid, name and path.

        Args:
            target: snapshot:/ path or {guid}.
        """
        return await client.execute(
            "var s=L(p.target,'Snapshot');return {guid:G(s),name:N(s),path:P(s),"
            "tracks:s.snapshotTracks.map(function(t){return {guid:G(t),strip:G(t.mixerStrip)};})};",
            target=target,
        )

    @mcp.tool()
    async def snapshot_rename(target: str, name: str) -> dict[str, object]:
        """Rename a mixer snapshot.

        Args:
            target: snapshot:/ path or {guid}.
            name: New name.
        """
        check_name(name)
        return await client.execute(
            "var s=L(p.target,'Snapshot');uniqueName(s.folder.items,p.name,s);"
            "s.name=p.name;return {guid:G(s),name:N(s)};",
            target=target,
            name=name,
        )

    @mcp.tool()
    async def snapshot_bind_group(snapshot_target: str, group_target: str) -> dict[str, object]:
        """Add or reuse a snapshot track for a project bus. Does not set any property overrides."""
        return await client.execute(
            """
            var s=L(p.snapshot_target,"Snapshot"),g=L(p.group_target,["MixerGroup","MixerMaster","MixerReturn"]);
            function binding(){return s.snapshotTracks.filter(function(t){return G(t.mixerStrip)===G(g);})[0];}
            var t=binding(),existing=!!t;
            if(!existing){
              t=project.create("SnapshotTrack");
              try{
                t.snapshot=s;t.mixerStrip=g;
                if(G(binding())!==G(t)||G(t.snapshot)!==G(s))throw Error("Snapshot track read-back failed");
              }catch(err){project.deleteObject(t);throw err;}
            }
            return {snapshot:N(s)||P(s),group:N(g)||P(g),bound:true,track:G(t),existing:existing};
            """,
            snapshot_target=snapshot_target,
            group_target=group_target,
        )
