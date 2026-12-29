# FMOD Direct MCP

[中文](../README.md) · [Client example](../examples/mcp.json) · [Development and verification in Chinese](development.md)

Use an MCP client to inspect or edit the project open in FMOD Studio. The server uses stdio for MCP and the [Studio scripting terminal](https://www.fmod.com/docs/2.04/studio/scripting-terminal-reference.html) on `127.0.0.1:3663` for authoring. Changes made in the editor are visible before you save. No Unity package or custom Studio extension is required.

## Try a read-only connection

Tested with Windows x64, Python 3.11 and FMOD Studio 2.04.00. Install [uv](https://docs.astral.sh/uv/) and use Python 3.10 or later. Open a saved project in Studio, preferably a disposable copy for the first run.

```powershell
git clone https://github.com/HinataYoki/Fmod-Mcp.git
Set-Location Fmod-Mcp
uv sync --locked --no-dev
uv run --locked --no-dev fmod-direct-mcp --check
uv run --locked --no-dev fmod-direct-mcp --list-tools
(Resolve-Path .venv/Scripts/fmod-direct-mcp.exe).Path
```

`--check` prints the active project, version, event count and bank count. If it cannot connect, check that Studio's script server is available. Set `--port` if the local port differs. `--list-tools` works offline. Without either option, the executable waits for MCP messages on stdio.

Use the resolved executable path in your client's configuration. A Codex TOML example follows.

```toml
[mcp_servers.fmod]
command = "D:/Tools/Fmod-Mcp/.venv/Scripts/fmod-direct-mcp.exe"
args = ["--mode", "inspect"]
```

Restart the connection. Call `fmod_studio_guide` to read the bundled Chinese Studio skill offline. Its `section` accepts `index`, `authoring`, `mcp` and `delivery`. Tools-only clients can use it without installing separate skills. Ask the client to call `project_get_info`, list events without direct bank assignments with `project_audit`, or inspect a specific event's tracks and parameters with `event_inspect`.

## Enable authoring

Replace the arguments with the absolute path to the open copy and reconnect.

```toml
args = ["--mode", "edit", "--project", "D:/Audio/Demo/Demo.fspro"]
```

| Mode | Total tools | Scope |
| --- | ---: | --- |
| `inspect` | 40 | Default. Read-only queries and diffs. No apply token. |
| `edit` | 98 | Adds audition, event creation, instruments, automation, routing and edits in Studio memory. |
| `publish` | 101 | Also enables audio import, project save and targeted bank builds. |

Both write modes require an existing `.fspro`. You can also pin a read-only session to one project. Every pinned request checks the active project inside the same Studio script that performs the operation. Switching to another project causes requests to fail. The server exposes named tools only. Keep the underlying Studio script server local and trusted.

Individual edits take effect immediately. For batch changes, show the user the `before` and `after` values from `event_changes_preview` before submitting its single-use token to `event_changes_apply`. The plan expires after five minutes. Reconnects, stale values and reused tokens require a fresh preview. An empty `banks` list removes all direct bank assignments. See the [example payloads](../skills/fmod-studio/references/mcp.md).

Saving includes manual changes and requires the bound absolute path as `confirm_project`. Imports write to disk immediately. When the destination already exists, first check `audio_usage` and back up the original. Pass the matching `replace_audio_guid` only for an intentional replacement. Building can change the master and strings banks as well as requested banks. Check the build log and output files before delivery. A timeout can mean the command executed without a response. Inspect Studio before repeating it. Recovery after a partial write is best effort.

## Verification

Run the offline checks with `uv run --locked python -m pytest -q -m "not studio"`. [CI](https://github.com/HinataYoki/Fmod-Mcp/actions/workflows/ci.yml) runs on Linux, Windows and macOS. It also checks the source distribution and starts an isolated wheel installation in each access mode. [Studio tests](development.md) use a disposable project with separate opt-ins for in-memory edits and publishing. On Windows with Studio 2.04.00 we invoked all 101 tools across separate checks, reopened the saved copy, and loaded the generated Desktop banks with audio output disabled. In-game playback, listening tests and other Studio versions need separate verification.

Based in part on [Dans_Fmod_Studio_MCP v0.4.0](https://github.com/xDarkzx/Dans_Fmod_Studio_MCP/tree/v0.4.0). See [third-party notices](../THIRD_PARTY_NOTICES.md) and [Apache-2.0](../LICENSE).
