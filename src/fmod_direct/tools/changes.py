"""Named authoring operations. No externally supplied code or arbitrary property setters."""

import secrets
import time
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ._common import check_name
from .queries import LIVE

EDITS = LIVE + Path(__file__).with_name("edits.js").read_text(encoding="utf-8")
Voices = Annotated[int, Field(ge=1, le=65)]
Name = Annotated[str, Field(min_length=1, max_length=200)]
Gain = Annotated[float, Field(ge=-80, le=10, allow_inf_nan=False)]


class Change(BaseModel):
    """Omitted values are unchanged. banks replaces the entire set of direct assignments."""

    model_config = ConfigDict(extra="forbid")
    target: Name
    name: Name | None = None
    volume_db: Gain | None = None
    max_voices: Voices | None = None
    bus: Name | None = None
    banks: list[Name] | None = Field(default=None, max_length=32)

    @model_validator(mode="after")
    def check_fields(self):
        if len(self.model_dump(exclude_none=True)) < 2:
            raise ValueError("Provide at least one field to change")
        return self


class Previews:
    """One-use tokens reference server-side plans; the caller cannot supply a new payload at apply."""

    def __init__(self):
        self.items = {}

    def add(self, kind, payload):
        now = time.monotonic()
        self.items = {k: v for k, v in self.items.items() if v[0] > now}
        if len(self.items) >= 32:
            self.items.pop(next(iter(self.items)))
        token = secrets.token_urlsafe(24)
        self.items[token] = (now + 300, kind, payload)
        return token

    def take(self, token, kind):
        row = self.items.pop(token, None)
        if not row or row[0] <= time.monotonic() or row[1] != kind:
            raise ValueError("Invalid, used or expired token. Preview again in this MCP session.")
        return row[2]


def register(mcp, client):
    plans = Previews()

    @mcp.tool()
    async def event_changes_preview(
        changes: Annotated[list[Change], Field(min_length=1, max_length=50)],
    ) -> dict[str, object]:
        """Compare proposed edits to live events. No changes. banks=[] unassigns ALL direct banks."""
        for change in changes:
            if change.name is not None:
                check_name(change.name)
        items = [item.model_dump(exclude_none=True) for item in changes]
        response = await client.execute(EDITS + "return prepare(p.items);", items=items)
        if client.settings.mode != "inspect":
            response["token"] = plans.add("events", (items, response["result"]))
            response["expires_in"] = 300
        return response

    @mcp.tool()
    async def event_changes_apply(token: str) -> dict[str, object]:
        """Apply one reviewed event preview. Rejects stale snapshots. Verify each read-back before saving."""
        items, expected = plans.take(token, "events")
        return await client.execute(
            EDITS + "return applyChanges(p.items,p.expected);", items=items, expected=expected
        )

    @mcp.tool()
    async def event_create(
        name: Name,
        folder: str | None = None,
        bank: str | None = None,
        bus: str | None = None,
        audio_guid: str | None = None,
    ) -> dict[str, object]:
        """Create an event with optional existing folder, bank, output bus and AudioFile GUID on a new track."""
        check_name(name)
        if any(ref is not None and not ref.strip() for ref in (folder, bank, bus, audio_guid)):
            raise ValueError("Provide a non-empty reference or omit the optional field")
        return await client.execute(
            EDITS
            + """
        var name=checkedName(p.name);
        var folder=p.folder?L(p.folder,["EventFolder","MasterEventFolder"]):project.workspace.masterEventFolder;
        var owner=p.bank?L(p.bank,"Bank"):null,output=p.bus?bus(p.bus):null;
        var audio=p.audio?L(p.audio,"AudioFile"):null;
        uniqueName(folder.items,name);
        var e=project.create("Event");
        try{
          e.folder=folder;e.name=name;
          if(owner)e.relationships.banks.add(owner);
          if(output)e.mixerInput.output=output;
          if(audio){
            var track=e.addGroupTrack();
            var sound=track.addSound(e.timeline,"SingleSound",0,audio.length);
            sound.audioFile=audio;
          }
          var r=detail(e);
          if(r.name!==name || G(e.folder)!==G(folder) || (owner && r.banks.indexOf(P(owner))<0) ||
             (output && r.bus!==P(output)) || (audio && G(sound.audioFile)!==G(audio)))
            throw Error("Event creation read-back failed");
          return r;
        }catch(failure){
          project.deleteObject(e);throw failure;
        }
        """,
            name=name,
            folder=folder,
            bank=bank,
            bus=bus,
            audio=audio_guid,
        )

    @mcp.tool()
    async def event_set_max_voices(target: str, max_voices: Voices) -> dict[str, object]:
        """Set an event's voice limit and return Studio's actual value."""
        return await client.execute(
            EDITS
            + """
        var e=L(p.target,"Event");e.automatableProperties.maxVoices=p.voices;return summary(e);
        """,
            target=target,
            voices=max_voices,
        )

    @mcp.tool()
    async def event_route(target: str, output_target: str) -> dict[str, object]:
        """Route the event's mixer input to a project group or Master bus, then read back."""
        return await client.execute(
            EDITS
            + """
        var e=L(p.target,"Event");e.mixerInput.output=bus(p.output);return summary(e);
        """,
            target=target,
            output=output_target,
        )

    @mcp.tool()
    async def mixer_group_route(target: str, output_target: str) -> dict[str, object]:
        """Route a project mixer group to another bus, rejecting feedback loops and event tracks."""
        return await client.execute(
            EDITS
            + """
        var g=L(p.target,"MixerGroup"),out=bus(p.output),next=out,seen={};
        while(next){
          if(G(next)===G(g)||seen[G(next)])throw Error("Cyclic routing");
          seen[G(next)]=true;next=next.output;
        }
        uniqueName(busChildren(out),N(g),g);
        g.output=out;return {guid:G(g),path:P(g),output:P(g.output)};
        """,
            target=target,
            output=output_target,
        )

    @mcp.tool()
    async def event_set_volume(target: str, db: Gain) -> dict[str, object]:
        """Set the master track gain of one event, independently of the project mixer."""
        return await client.execute(
            EDITS
            + """
        var e=L(p.target,"Event");e.mixer.masterBus.volume=p.db;return summary(e);
        """,
            target=target,
            db=db,
        )

    @mcp.tool()
    async def project_save(confirm_project: str) -> dict[str, object]:
        """Save ALL pending project edits, including manual edits. Repeat the absolute project path."""
        if (
            Path(confirm_project).resolve() != client.settings.project
            or not Path(confirm_project).is_absolute()
        ):
            raise ValueError("Repeat the bound project file path to confirm saving all edits")
        return await client.execute_long("""
        var value=project.save();if(value===false)throw Error("Studio refused to save");
        return {save_invoked:true,return_value:typeof value==="boolean"?value:null};
        """)

    @mcp.tool()
    async def project_build(
        banks: Annotated[list[Name], Field(min_length=1, max_length=64)],
        platforms: Annotated[list[Name], Field(min_length=1, max_length=16)],
    ) -> dict[str, object]:
        """Build named banks on explicit platforms. Master and strings files can also change. No auto-save."""
        return await client.execute_long(
            LIVE
            + """
        function names(type,requested) {
          var all=instances(type).map(N);
          requested.forEach(function(name){
            if(all.indexOf(name)<0)throw Error("Unknown "+type+": "+name);
            if(all.filter(function(k){return k&&k.toLowerCase()===name.toLowerCase();}).length>1)
              throw Error("Ambiguous "+type+": "+name);
          });
        }
        names("Bank",p.banks);names("Platform",p.platforms);
        var ok=project.build({banks:p.banks,platforms:p.platforms});
        if(ok!==true)throw Error("Studio did not confirm the build; inspect the build log");
        return {studio_confirmed:true,banks:p.banks,platforms:p.platforms,
          output:project.workspace.builtBanksOutputDirectory||"Build"};
        """,
            banks=banks,
            platforms=platforms,
        )
