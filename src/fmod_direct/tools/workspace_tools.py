# Derived from Daniel Hodgetts' Dans_Fmod_Studio_MCP v0.4.0 (Apache-2.0).
# Modified for FMOD Direct MCP: explicit client injection, local policies and Studio 2.04.
def register(mcp, client):

    @mcp.tool()
    async def workspace_info() -> dict[str, object]:
        """Get the workspace's key roots: event/asset/bank roots and the master bus."""
        return await client.execute(
            "var w=studio.project.workspace;"
            "return {"
            "masterEventFolder:G(w.masterEventFolder),"
            "masterAssetFolder:G(w.masterAssetFolder),"
            "masterBankFolder:G(w.masterBankFolder||null),"
            "masterBus:G(w.mixer.masterBus)"
            "};"
        )

    @mcp.tool()
    async def workspace_browser_current() -> dict[str, object]:
        """Get the object currently selected in the project browser."""
        return await client.execute(
            "var o=studio.window.browserCurrent();return o?{guid:G(o),name:N(o),path:P(o)}:null;"
        )

    @mcp.tool()
    async def workspace_navigate(target: str) -> dict[str, object]:
        """Open an object in the relevant editor (event editor, mixer, ...).

        Args:
            target: Object path or {guid}.
        """
        return await client.execute(
            "var o=L(p.target);studio.window.navigateTo(o);return true;", target=target
        )

    @mcp.tool()
    async def workspace_editor_selection() -> dict[str, object]:
        """List selected objects in the editor window. An empty selection returns []."""
        return await client.execute(
            """var selection=studio.window.editorSelection()||[];
            if(!Array.isArray(selection))selection=[selection];
            return selection.map(function(o){return {guid:G(o),name:N(o),path:P(o)};});"""
        )
