"""Queries for the currently open in-memory project; no .fspro parsing."""

from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

LIVE = Path(__file__).with_name("live.js").read_text(encoding="utf-8")
Offset = Annotated[int, Field(ge=0)]
Limit = Annotated[int, Field(ge=1, le=200)]


class Expectation(BaseModel):
    """Check selected fields. Omit a field to skip its check."""

    model_config = ConfigDict(extra="forbid")
    path: str = Field(pattern=r"^event:/.+", max_length=1024)
    guid: str | None = None
    spatial: bool | None = None
    bank: str | None = None
    bus: str | None = None
    labels: dict[str, list[str]] | None = None


def register(mcp, client):
    @mcp.tool()
    async def project_get_info() -> dict[str, object]:
        """Get live Studio version, project file, workspace ID, object counts and MCP access."""
        reply = await client.execute(
            LIVE
            + """
        return {filePath:project.filePath, workspace:G(project.workspace), version:studio.version,
          assets_directory:project.workspace.masterAssetFolder.getAbsoluteAssetPath(),
          events:instances("Event").length, banks:instances("Bank").length,
          assets:instances("AudioFile").length, buses:instances("MixerGroup").length,
          modified:typeof project.isModified==="boolean" ? project.isModified : null};
        """
        )
        reply["access"] = client.settings.mode
        return reply

    @mcp.tool()
    async def event_search(
        query: str = "",
        bank: str = "",
        bus: str = "",
        spatial: bool | None = None,
        offset: Offset = 0,
        limit: Limit = 50,
    ) -> dict[str, object]:
        """Page all events, filtered by path fragment, exact bank:/ or bus:/ path and spatial flag."""
        return await client.execute(
            LIVE
            + """
        var rows=instances("Event").filter(function(e){return contains(P(e),p.query);})
          .map(summary).filter(function(r){
            return (!p.bank || r.banks.indexOf(p.bank)>=0) && (!p.bus || r.bus===p.bus) &&
                (p.spatial===null || r.spatial===p.spatial);
          });
        return page(rows);
        """,
            query=query,
            bank=bank,
            bus=bus,
            spatial=spatial,
            offset=offset,
            limit=limit,
        )

    @mcp.tool()
    async def event_inspect(target: str) -> dict[str, object]:
        """Inspect one event including bus, banks, 3D, gain, voices, parameters, tracks and variants."""
        return await client.execute(LIVE + "return detail(L(p.target,'Event'));", target=target)

    @mcp.tool()
    async def audio_assets(
        query: str = "", offset: Offset = 0, limit: Limit = 50
    ) -> dict[str, object]:
        """Find audio files by relative path, including GUID and duration in seconds."""
        return await client.execute(
            LIVE
            + """
        return page(instances("AudioFile").filter(function(a){return contains(a.assetPath,p.query);})
          .map(function(a){return {guid:G(a),path:a.assetPath,seconds:a.length,channels:a.channels};}));
        """,
            query=query,
            offset=offset,
            limit=limit,
        )

    @mcp.tool()
    async def project_build_info() -> dict[str, object]:
        """Get valid platform and bank names, output folder and Studio bank settings."""
        return await client.execute(
            LIVE
            + """
        var w=project.workspace;
        return {platforms:instances("Platform").map(N),banks:instances("Bank").map(N),
            output:w.builtBanksOutputDirectory||"Build",subfolders:w.builtBanksMirrorBrowserFolderHierarchy,
            separated_assets:w.builtBanksSeparateAssets,split_streams:w.builtBanksSeparateStreams};
        """
        )

    @mcp.tool()
    async def audio_usage(
        audio_guid: str, offset: Offset = 0, limit: Limit = 50
    ) -> dict[str, object]:
        """Locate direct uses of an AudioFile in tracks and nested playlists. Does not follow event references."""
        return await client.execute(
            LIVE
            + """
        var file=L(p.audio,"AudioFile"),rows=[];
        instances("Event").forEach(function(e){
          e.groupTracks.forEach(function(track){
            var visited={};
            function visit(sound) {
              if(!sound||visited[G(sound)])return;
              visited[G(sound)]=true;
              if(G(sound.audioFile)===G(file))rows.push({path:P(e),guid:G(e),track:G(track),
                  instrument:G(sound),asset:file.assetPath});
              (sound.sounds||[]).forEach(visit);
            }
            track.modules.forEach(visit);
          });
        });
        return page(rows);
        """,
            audio=audio_guid,
            offset=offset,
            limit=limit,
        )

    @mcp.tool()
    async def parameter_usage(
        name: str, offset: Offset = 0, limit: Limit = 50
    ) -> dict[str, object]:
        """Find events using a named preset. Check scope, labels and shared GUIDs before edits."""
        return await client.execute(
            LIVE
            + """
        var rows=[];
        instances("Event").forEach(function(e){
          e.getParameterPresets().forEach(function(param){
            if (N(param.presetOwner)===p.name)
              rows.push({guid:G(e),path:P(e),parameter:parameterData(param)});
          });
        });
        return page(rows);
        """,
            name=name,
            offset=offset,
            limit=limit,
        )

    @mcp.tool()
    async def mixer_tree(
        query: str = "", offset: Offset = 0, limit: Limit = 50
    ) -> dict[str, object]:
        """List bus path, parent, volume, effects and direct event count. Excludes send levels."""
        return await client.execute(
            LIVE
            + """
        var count={};
        instances("Event").forEach(function(e){
          var k=G(e.mixerInput && e.mixerInput.output);count[k]=(count[k]||0)+1;
        });
        var buses=instances("MixerGroup").concat([project.workspace.mixer.masterBus]);
        return page(buses.filter(function(b){return contains(P(b),p.query);}).map(function(b){
          return {path:P(b),guid:G(b),parent:P(b.output),volume_db:b.volume,
                  direct_events:count[G(b)]||0,effects:effectInfo(b)};
        }));
        """,
            query=query,
            offset=offset,
            limit=limit,
        )

    @mcp.tool()
    async def project_audit(offset: Offset = 0, limit: Limit = 50) -> dict[str, object]:
        """Count assignments and find events without a direct bank or output. Never auto-fix them."""
        return await client.execute(
            LIVE
            + """
        var events=instances("Event"),issues=[],spatial=0;
        events.forEach(function(e){
          var flags=[];
          if(e.is3D())spatial++;
          if(!e.banks.length)flags.push("no_direct_bank");
          if(!e.mixerInput || !e.mixerInput.output)flags.push("no_direct_output");
          if(flags.length)issues.push({guid:G(e),path:P(e),flags:flags});
        });
        return {events:events.length,spatial:spatial,issues:page(issues),
            banks:instances("Bank").map(function(b){return {path:P(b),events:b.events.length};})};
        """,
            offset=offset,
            limit=limit,
        )

    @mcp.tool()
    async def event_check_contract(
        expected: Annotated[list[Expectation], Field(min_length=1, max_length=200)],
    ) -> dict[str, object]:
        """Compare up to 200 caller-supplied event expectations to Studio. Does not read built banks."""
        return await client.execute(
            LIVE
            + """
        var differences=[];
        p.expected.forEach(function(spec){
          var e=project.lookup(spec.path);
          if(!e || e.entity!=="Event"){
            differences.push({path:spec.path,field:"event",actual:null});return;
          }
          var row=summary(e);
          function check(field,want,actual) {
            if(want!==undefined && JSON.stringify(want)!==JSON.stringify(actual))
              differences.push({path:spec.path,field:field,expected:want,actual:actual});
          }
          function guid(s){return String(s).replace(/[{}]/g,"").toLowerCase();}
          if(spec.guid!==undefined)check("guid",guid(spec.guid),guid(row.guid));
          check("spatial",spec.spatial,row.spatial);check("bus",spec.bus,row.bus);
          if(spec.bank!==undefined && row.banks.indexOf(spec.bank)<0)check("bank",spec.bank,row.banks);
          var params=e.getParameterPresets().map(parameterData);
          Object.keys(spec.labels||{}).forEach(function(name){
            var found=params.filter(function(t){return t.name===name;})[0];
            check("labels."+name,spec.labels[name],found?found.labels:null);
          });
        });
        return {checked:p.expected.length,matched:differences.length===0,differences:differences};
        """,
            expected=[item.model_dump(exclude_none=True) for item in expected],
        )
