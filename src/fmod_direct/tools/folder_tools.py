"""FMOD Studio 2.04 folders: unloaded audio directories are not event folders."""

from typing import Literal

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
        if len(parts) > 24 or any(
            not part.strip()
            or part.strip() != part
            or len(part) > 200
            or part in {".", ".."}
            or "\\" in part
            for part in parts
        ):
            raise ValueError("Invalid folder path")
        return await client.execute(
            LIVE
            + """
        var parent=project.workspace.masterEventFolder;
        p.parts.forEach(function(name){
          var child=parent.items.filter(function(o){return N(o)===name;})[0];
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
