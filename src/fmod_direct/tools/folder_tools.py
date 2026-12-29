"""FMOD Studio 2.04 folders: unloaded audio directories are not event folders."""

from typing import Literal

from ._common import check_name
from .queries import LIVE, Limit, Offset


def register(mcp, client):
    @mcp.tool()
    async def folder_list(
        kind: Literal["EventFolder", "BankFolder", "ParameterPresetFolder"] = "EventFolder",
        offset: Offset = 0,
        limit: Limit = 50,
    ) -> dict[str, object]:
        """List a page of browser folders. Event paths include every parent folder."""
        return await client.execute(
            LIVE
            + """
        return page(instances(p.kind).map(reference));
        """,
            kind=kind,
            offset=offset,
            limit=limit,
        )

    @mcp.tool()
    async def folder_create(
        path: str, kind: Literal["EventFolder"] = "EventFolder"
    ) -> dict[str, object]:
        """Find or create an event folder hierarchy such as SFX/Player or event:/SFX/Player."""
        parts = path.removeprefix("event:/").split("/")
        if len(parts) > 24:
            raise ValueError("Invalid folder path")
        for part in parts:
            check_name(part)
        return await client.execute(
            LIVE
            + """
        var parent=project.workspace.masterEventFolder;
        p.parts.forEach(function(name){
          var child=parent.items.filter(function(o){return N(o)===name;})[0];
          uniqueName(parent.items,name,child);
          if(child && child.entity!=="EventFolder")throw Error("Name belongs to another object: "+name);
          if(!child){
            child=project.create("EventFolder");
            child.folder=parent;child.name=name;
            if(G(child.folder)!==G(parent)||child.name!==name)throw Error("Failed to place folder "+name);
          }
          parent=child;
        });
        return reference(parent);
        """,
            parts=parts,
        )
