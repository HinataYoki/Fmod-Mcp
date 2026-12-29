"""Studio-specific editing with explicit relationships and read-back."""

from typing import Annotated

from pydantic import Field

from .changes import Gain, Name
from .queries import LIVE

Seconds = Annotated[float, Field(ge=0, allow_inf_nan=False)]


def register(mcp, client):
    @mcp.tool()
    async def event_spatializer(
        event_target: str, minimum: Seconds, maximum: Seconds
    ) -> dict[str, object]:
        """Add or reuse a Studio Spatializer on the master track and set event distance bounds."""
        if minimum >= maximum:
            raise ValueError("Expected minimum < maximum")
        return await client.execute(
            """
        var e=L(p.event,"Event"),chain=e.mixer.masterBus.effectChain,props=e.automatableProperties;
        var effects=chain.effects.filter(function(item){return item.entity==="SpatialiserEffect";});
        if(effects.length>1)throw Error("Multiple Spatializers: inspect the effect chain first");
        if(effects.length && effects[0].overrideRange)
          throw Error("Spatializer overrides distance. Inspect its explicit settings first.");
        if(!effects.length && e.is3D())throw Error("This event is already spatial through another route");
        var fx=effects[0]||chain.addEffect("SpatialiserEffect");
        if(!fx)throw Error("Cannot create Spatializer");
        if(p.minimum>=props.maximumDistance)props.maximumDistance=p.maximum;
        props.minimumDistance=p.minimum;props.maximumDistance=p.maximum;
        return {guid:G(fx),added:!effects.length,spatial:e.is3D(),
                minimum:props.minimumDistance,maximum:props.maximumDistance};
        """,
            event=event_target,
            minimum=minimum,
            maximum=maximum,
        )

    @mcp.tool()
    async def event_audition_position(
        event_target: str,
        distance: Seconds,
        azimuth: float = 0,
        height: float = 0,
        rotation: float = 0,
    ) -> dict[str, object]:
        """Move the Studio 3D audition source, without starting playback or moving a Unity object."""
        return await client.execute(
            """
        var e=L(p.event,"Event");
        if(!e.is3D())throw Error("Expected a 3D event");
        e.set3DAttributes(p.position);return e.get3DAttributes();
        """,
            event=event_target,
            position={
                "radialDistance": distance,
                "azimuth": azimuth,
                "height": height,
                "rotation": rotation,
            },
        )

    @mcp.tool()
    async def parameter_link(event_target: str, preset: str) -> dict[str, object]:
        """Reuse an existing parameter:/ preset on an event without redefining its labels or range."""
        return await client.execute(
            LIVE
            + """
        var e=L(p.event,"Event"),preset=L(p.preset,"ParameterPreset"),param=preset.parameter;
        var found=e.getParameterPresets().some(function(k){return G(k)===G(param);});
        if(!found)e.addGameParameter(preset);
        var actual=e.getParameterPresets().filter(function(k){return G(k)===G(param);})[0];
        if(!actual)throw Error("Studio did not link the preset");
        return {existing:found,parameter:parameterData(actual)};
        """,
            event=event_target,
            preset=preset,
        )

    @mcp.tool()
    async def event_parameter_cursor(
        event_target: str, name: str, value: str | float
    ) -> dict[str, object]:
        """Move the Studio audition cursor by exact label or numeric value without changing the preset default."""
        return await client.execute(
            LIVE
            + """
        var e=L(p.event,"Event"),found=e.getParameterPresets().filter(function(k){
          return N(k.presetOwner)===p.name;
        });
        if(found.length!==1)throw Error("Parameter missing or ambiguous: "+p.name);
        var param=found[0],choices=param.enumerationLabels||[];
        var value=typeof p.value==="string"?choices.indexOf(p.value):p.value;
        if(typeof p.value==="string" && value<0)throw Error("Unknown label: "+p.value);
        if(value<param.minimum || value>param.maximum ||
           (choices.length && (Math.floor(value)!==value || value>=choices.length)))
          throw Error("Cursor outside parameter range");
        e.setCursorPosition(param,value);
        return {event:P(e),parameter:p.name,cursor:e.getCursorPosition(param),initial:param.initialValue};
        """,
            event=event_target,
            name=name,
            value=value,
        )

    @mcp.tool()
    async def sound_place_variants(
        event_target: str,
        track_target: str,
        audio_guids: Annotated[list[Name], Field(min_length=1, max_length=64)],
        start: Seconds = 0,
        duration: Seconds = 0,
    ) -> dict[str, object]:
        """Place one SingleSound or a MultiSound playlist on an existing track. Zero duration uses longest source."""
        return await client.execute(
            LIVE
            + """
        var e=L(p.event,"Event"),track=L(p.track);
        if(G(track.event)!==G(e)||!track.addSound)throw Error("Track is not part of this event");
        var files=p.assets.map(function(id){return L(id,"AudioFile");});
        var length=p.duration||Math.max.apply(null,files.map(function(a){return a.length;}));
        if(!(length>0))throw Error("Audio length unavailable");
        var kind=files.length===1?"SingleSound":"MultiSound";
        var inst=track.addSound(e.timeline,kind,p.start,length);
        try{
          if(files.length===1)inst.audioFile=files[0];
          else files.forEach(function(a){
            var child=project.create("SingleSound");inst.relationships.sounds.add(child);child.audioFile=a;
          });
          var assigned=(files.length===1?[inst]:inst.sounds).map(function(s){return G(s.audioFile);});
          if(JSON.stringify(assigned)!==JSON.stringify(files.map(G)))throw Error("Playlist differs after write");
          return {guid:G(inst),type:kind,start:inst.start,length:inst.length,assets:assigned};
        }catch(error){project.deleteObject(inst);throw error;}
        """,
            event=event_target,
            track=track_target,
            assets=audio_guids,
            start=start,
            duration=duration,
        )

    @mcp.tool()
    async def sound_adjust(
        target: str,
        start: Seconds | None = None,
        length: Seconds | None = None,
        volume_db: Gain | None = None,
    ) -> dict[str, object]:
        """Adjust a timeline instrument's start/length in seconds and volume in dB. Returns actual values."""
        if start is None and length is None and volume_db is None:
            raise ValueError("Provide at least one adjustment")
        if length == 0:
            raise ValueError("Length must be positive")
        return await client.execute(
            """
        var inst=L(p.target);
        if(["SingleSound","MultiSound","EventSound","ProgrammerSound","SoundScatterer"].indexOf(inst.entity)<0)
          throw Error("Expected an instrument");
        if(p.start!==null)inst.start=p.start;
        if(p.length!==null)inst.length=p.length;
        if(p.db!==null)inst.volume=p.db;
        return {guid:G(inst),start:inst.start,length:inst.length,volume_db:inst.volume};
        """,
            target=target,
            start=start,
            length=length,
            db=volume_db,
        )
