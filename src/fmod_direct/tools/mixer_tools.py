# Derived from Daniel Hodgetts' Dans_Fmod_Studio_MCP v0.4.0 (Apache-2.0).
# Modified for FMOD Direct MCP: explicit client injection, local policies and Studio 2.04.
from fmod_direct.constants import MAX_OBJECTS_READ
from fmod_direct.error_codes import ErrorCode, FmodMCPError
from fmod_direct.tools._common import check_name, js_list

# Volume is in dB in FMOD Studio's mixer (-80 .. +10).
VOLUME_MIN, VOLUME_MAX = -80.0, 10.0

# Documented effects the effect chain accepts.
ALLOWED_EFFECTS = {
    "ThreeEQEffect",
    "GainEffect",
    "ChannelMixEffect",
    "ChorusEffect",
    "CompressorEffect",
    "ConvolutionReverbEffect",
    "DistortionEffect",
    "DelayEffect",
    "FlangerEffect",
    "LimiterEffect",
    "MultibandEqEffect",
    "PitchShifterEffect",
    "SFXReverbEffect",
    "TransceiverEffect",
    "TremoloEffect",
    "HighpassEffect",
    "HighpassSimpleEffect",
    "LowpassEffect",
    "LowpassSimpleEffect",
    "ParamEqEffect",
    "SpatialiserEffect",
    "ObjectSpatialiserEffect",
    "LoudnessMeter",
    "MultibandDynamicsEffect",
}


def _check_volume(db: float) -> None:
    if not VOLUME_MIN <= db <= VOLUME_MAX:
        raise FmodMCPError(
            ErrorCode.VALUE_OUT_OF_RANGE,
            f"volume must be {VOLUME_MIN:g}..{VOLUME_MAX:g} dB",
        )


def register(mcp, client):

    @mcp.tool()
    async def mixer_group_create(name: str, output_target: str | None = None) -> dict[str, object]:
        """Create a mixer group (routed to Master by default).

        Args:
            name: Group name.
            output_target: Optional output bus/group path or {guid}.
        """
        check_name(name)
        return await client.execute(
            """
            var output=p.output_target===null?project.workspace.mixer.masterBus:
                L(p.output_target,["MixerGroup","MixerMaster"]);
            if((output.input||[]).some(function(i){return i.entity==="MixerGroup"&&
                N(i)&&N(i).toLowerCase()===p.name.toLowerCase();}))throw Error("Duplicate mixer group");
            var g=project.create("MixerGroup");
            try {
              g.output=output;g.name=p.name;
              if(!G(g)||G(g.output)!==G(output)||N(g)!==p.name)throw Error("Mixer group creation failed");
              return {guid:G(g),name:N(g),path:P(g),output:P(g.output)};
            }catch(err){project.deleteObject(g);throw err;}
            """,
            name=name,
            output_target=output_target,
        )

    @mcp.tool()
    async def mixer_group_list() -> dict[str, object]:
        """List every mixer group in the project (capped)."""
        return await client.execute(
            js_list("studio.project.model.MixerGroup.findInstances()", MAX_OBJECTS_READ)
        )

    @mcp.tool()
    async def mixer_group_info(target: str) -> dict[str, object]:
        """Get a mixer group's guid, name, path and current volume (dB).

        Args:
            target: Group path or {guid}.
        """
        return await client.execute(
            "var g=L(p.target,['MixerGroup','EventMixerGroup']);var v=null;"
            "try{v=g.volume;}catch(__e){}"
            "return {guid:G(g),name:N(g),path:P(g),volume:v};",
            target=target,
        )

    @mcp.tool()
    async def mixer_group_rename(target: str, name: str) -> dict[str, object]:
        """Rename a mixer group.

        Args:
            target: Group path or {guid}.
            name: New name.
        """
        check_name(name)
        return await client.execute(
            "var g=L(p.target,['MixerGroup','EventMixerGroup']);g.name=p.name;return {guid:G(g),name:N(g)};",
            target=target,
            name=name,
        )

    @mcp.tool()
    async def mixer_group_volume(target: str, db: float) -> dict[str, object]:
        """Set a mixer group's volume, in dB (-80 .. +10).

        Args:
            target: Group path or {guid}.
            db: Volume in decibels.
        """
        _check_volume(db)
        return await client.execute(
            "var g=L(p.target,['MixerGroup','EventMixerGroup']);g.volume=p.db;return {guid:G(g),volume:g.volume};",
            target=target,
            db=db,
        )

    @mcp.tool()
    async def mixer_effect_add(target: str, effect: str) -> dict[str, object]:
        """Add an effect to a group's effect chain.

        Args:
            target: Group path or {guid}.
            effect: Effect type, e.g. CompressorEffect, LimiterEffect,
                    ParamEqEffect, LowpassEffect, DelayEffect,
                    ConvolutionReverbEffect, DistortionEffect, ...
        """
        if effect not in ALLOWED_EFFECTS:
            raise FmodMCPError(ErrorCode.INVALID_TYPE, f"invalid effect {effect!r}")
        return await client.execute(
            "var g=L(p.target);if(!g.effectChain || !project.model[p.effect])throw Error('Unsupported effect or strip');"
            "var fx=g.effectChain.addEffect(p.effect);"
            "if(!fx||fx.entity!==p.effect)throw Error('Effect creation failed');return {guid:G(fx)};",
            target=target,
            effect=effect,
        )

    @mcp.tool()
    async def mixer_effect_list(target: str) -> dict[str, object]:
        """List the effects on a group's chain.

        Args:
            target: Group path or {guid}.
        """
        return await client.execute(
            "var g=L(p.target);"
            "var rel=g.effectChain.relationships.effects;"
            "var arr=(rel&&rel.destinations)?rel.destinations:[];"
            "var out=[];"
            "for(var i=0;i<arr.length&&i<50;i++){"
            "var fx=arr[i],row={guid:G(fx),name:N(fx),entity:fx.entity};"
            "if(fx.entity==='MixerSend'){row.returnBus=G(fx.mixerReturn);row.level_db=fx.level;}"
            "out.push(row);}"
            "return out;",
            target=target,
        )

    @mcp.tool()
    async def mixer_master_info() -> dict[str, object]:
        """Get the master bus guid, name and volume."""
        return await client.execute(
            "var mb=studio.project.workspace.mixer.masterBus;"
            "return {guid:G(mb),name:N(mb),volume:mb.volume};"
        )

    @mcp.tool()
    async def mixer_master_volume(db: float) -> dict[str, object]:
        """Set the master bus volume, in dB (-80 .. +10).

        Args:
            db: Volume in decibels.
        """
        _check_volume(db)
        return await client.execute(
            "var mb=studio.project.workspace.mixer.masterBus;mb.volume=p.db;return {volume:mb.volume};",
            db=db,
        )

    @mcp.tool()
    async def vca_create(name: str) -> dict[str, object]:
        """Create a VCA (Voltage-Controlled Amplifier) — a volume control
        that scales every mixer strip assigned to it, for grouping several
        buses under one fader (e.g. "Music", "SFX", "Voice").

        Args:
            name: VCA name.
        """
        check_name(name)
        return await client.execute(
            "var v=studio.project.create('MixerVCA');v.name=p.name;return {guid:G(v),name:N(v)};",
            name=name,
        )

    @mcp.tool()
    async def vca_list() -> dict[str, object]:
        """List every VCA in the project (capped)."""
        return await client.execute(
            js_list("studio.project.model.MixerVCA.findInstances()", MAX_OBJECTS_READ)
        )

    @mcp.tool()
    async def vca_info(target: str) -> dict[str, object]:
        """Get a VCA's guid, name and current volume (dB).

        Args:
            target: vca:/ path or {guid}.
        """
        return await client.execute(
            "var v=L(p.target,'MixerVCA');"
            "return {guid:G(v),name:N(v),volume:v.volume,strips:v.slaves.map(G)};",
            target=target,
        )

    @mcp.tool()
    async def vca_volume(target: str, db: float) -> dict[str, object]:
        """Set a VCA's volume, in dB (-80 .. +10).

        Args:
            target: vca:/ path or {guid}.
            db: Volume in decibels.
        """
        _check_volume(db)
        return await client.execute(
            "var v=L(p.target,'MixerVCA');v.volume=p.db;return {guid:G(v),volume:v.volume};",
            target=target,
            db=db,
        )

    @mcp.tool()
    async def vca_assign(vca_target: str, strip_target: str) -> dict[str, object]:
        """Assign a mixer strip (group/bus) to a VCA so the VCA's fader
        scales it alongside every other strip assigned to it.

        Args:
            vca_target: vca:/ path or {guid}.
            strip_target: Mixer group/bus path or {guid} to assign.
        """
        return await client.execute(
            """
            var v=L(p.vca_target,"MixerVCA"),strip=L(p.strip_target,["MixerGroup","MixerReturn","MixerMaster","MixerInput"]);
            function assigned(){return strip.masters.some(function(m){return G(m)===G(v);});}
            var existing=assigned();
            if(!existing)strip.relationships.masters.add(v);
            if(!assigned()||!v.slaves.some(function(s){return G(s)===G(strip);}))
              throw Error("VCA assignment read-back failed");
            return {vca:G(v),strip:G(strip),existing:existing};
            """,
            vca_target=vca_target,
            strip_target=strip_target,
        )

    @mcp.tool()
    async def mixer_send_create(
        event_target: str,
        source_group_target: str,
        return_name: str,
        level_db: float = 0.0,
    ) -> dict[str, object]:
        """Create a return track + send within one event's mixer (e.g. a
        shared reverb bus). Per-event only — no cross-event/global send here.

        Args:
            event_target: event:/ path or {guid}, owns both the source
                          group and the new return.
            source_group_target: Source mixerGroupGuid to send from.
            return_name: Name for the new return track.
            level_db: Send level in dB (-80..+10, default 0).
        """
        check_name(return_name)
        _check_volume(level_db)
        return await client.execute(
            """
            var e=L(p.event_target,"Event"),g=L(p.source_group_target,"EventMixerGroup");
            if(!g.groupTrack || G(g.groupTrack.event)!==G(e))throw Error("Source track belongs to another event");
            if(e.returnTracks.some(function(r){return N(r.mixerReturn)&&
              N(r.mixerReturn).toLowerCase()===p.return_name.toLowerCase();}))
              throw Error("Return track name already in use");
            var ret=e.addReturnTrack(p.return_name),fx=null;
            try {
              var dest=ret.mixerReturn;
              if(!dest||N(dest)!==p.return_name)throw Error("Return track creation failed");
              fx=g.effectChain.addEffect("MixerSend");
              if(!fx)throw Error("Cannot add a send");
              fx.mixerReturn=dest;
              fx.level=p.level_db;
              if(G(fx.mixerReturn)!==G(dest)||Math.abs(fx.level-p.level_db)>0.0001)
                throw Error("Send target or level not accepted by Studio");
              return {returnGuid:G(ret),returnName:N(dest),returnBus:G(dest),sendGuid:G(fx),level_db:fx.level};
            }catch(err){
              try{if(fx)project.deleteObject(fx);}finally{if(ret)project.deleteObject(ret);}
              throw err;
            }
            """,
            event_target=event_target,
            source_group_target=source_group_target,
            return_name=return_name,
            level_db=level_db,
        )
