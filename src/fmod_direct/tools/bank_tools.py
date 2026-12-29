# Derived from Daniel Hodgetts' Dans_Fmod_Studio_MCP v0.4.0 (Apache-2.0).
# Modified for FMOD Direct MCP: explicit client injection, local policies and Studio 2.04.
from fmod_direct.constants import MAX_OBJECTS_READ
from fmod_direct.tools._common import check_name, js_list


def register(mcp, client):

    @mcp.tool()
    async def bank_create(name: str) -> dict[str, object]:
        """Create a bank to hold events and sounds.

        Args:
            name: Bank name. Note: the "Master" bank always exists already.
        """
        check_name(name)
        return await client.execute(
            "uniqueName(project.workspace.masterBankFolder.items,p.name);"
            "var b=studio.project.create('Bank');b.name=p.name;"
            "return {guid:G(b),name:N(b),path:P(b)};",
            name=name,
        )

    @mcp.tool()
    async def bank_list() -> dict[str, object]:
        """List every bank in the project (capped)."""
        return await client.execute(
            js_list("studio.project.model.Bank.findInstances()", MAX_OBJECTS_READ)
        )

    @mcp.tool()
    async def bank_info(target: str) -> dict[str, object]:
        """Get a bank's guid, name and path.

        Args:
            target: bank:/ path or {guid}.
        """
        return await client.execute(
            "var b=L(p.target,'Bank');return {guid:G(b),name:N(b),path:P(b)};", target=target
        )

    @mcp.tool()
    async def bank_rename(target: str, name: str) -> dict[str, object]:
        """Rename a bank.

        Args:
            target: bank:/ path or {guid}.
            name: New name.
        """
        check_name(name)
        return await client.execute(
            "var b=L(p.target,'Bank');uniqueName(b.folder.items,p.name,b);"
            "b.name=p.name;return {guid:G(b),name:N(b),path:P(b)};",
            target=target,
            name=name,
        )

    @mcp.tool()
    async def bank_add_event(bank_target: str, event_target: str) -> dict[str, object]:
        """Assign an event to a bank (so it ships with the build).

        Args:
            bank_target: bank:/ path or {guid}.
            event_target: event:/ path or {guid}.
        """
        return await client.execute(
            "var b=L(p.bank_target,'Bank');var e=L(p.event_target,'Event');"
            "if(!e.banks.some(function(k){return G(k)===G(b);}))e.relationships.banks.add(b);"
            "if(!e.banks.some(function(k){return G(k)===G(b);}))throw Error('Bank assignment failed');return true;",
            bank_target=bank_target,
            event_target=event_target,
        )

    @mcp.tool()
    async def bank_remove_event(bank_target: str, event_target: str) -> dict[str, object]:
        """Remove an event from a bank.

        Args:
            bank_target: bank:/ path or {guid}.
            event_target: event:/ path or {guid}.
        """
        return await client.execute(
            "var b=L(p.bank_target,'Bank');var e=L(p.event_target,'Event');"
            "if(e.banks.some(function(k){return G(k)===G(b);}))e.relationships.banks.remove(b);"
            "if(e.banks.some(function(k){return G(k)===G(b);}))throw Error('Bank removal failed');return true;",
            bank_target=bank_target,
            event_target=event_target,
        )

    @mcp.tool()
    async def bank_list_events(bank_target: str) -> dict[str, object]:
        """List the events assigned to a bank (capped).

        Args:
            bank_target: bank:/ path or {guid}.
        """
        expr = (
            "(function(){"
            "var b=L(p.bank_target,'Bank');"
            "var events=studio.project.model.Event.findInstances()||[];"
            "var out=[];"
            "for(var i=0;i<events.length;i++){"
            "var rel=events[i].relationships.banks;"
            "var arr=(rel&&rel.destinations)?rel.destinations:[];"
            "for(var j=0;j<arr.length;j++){"
            "if(G(arr[j])===G(b)){out.push(events[i]);break;}}}"
            "return out;})()"
        )
        return await client.execute(js_list(expr, MAX_OBJECTS_READ), bank_target=bank_target)
