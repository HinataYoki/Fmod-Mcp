# FMOD Direct MCP

[![CI](https://github.com/HinataYoki/Fmod-Mcp/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/HinataYoki/Fmod-Mcp/actions/workflows/ci.yml)

**从 Codex 等 MCP 客户端直接操作正在运行的 FMOD Studio。** 查询工程、搭建音效事件、编辑轨道和参数、调整混音、预览批量变更，并按指定平台构建 Bank。

[English](docs/english.md) · [常用操作](skills/fmod-studio/references/mcp.md) · [开发与验证](docs/development.md) · [上游与许可](THIRD_PARTY_NOTICES.md)

```text
MCP 客户端  ── stdio ──  fmod-direct-mcp  ── 127.0.0.1:3663 ──  FMOD Studio
```

通过 [Studio 官方脚本端口](https://www.fmod.com/docs/2.04/studio/scripting-terminal-reference.html) 操作当前内存中的工程，能读到未保存的编辑。无需将插件装到项目内。Studio 自己负责保存和构建。Unity 游戏运行时与 Live Update 另行验证。

## 快速开始

在 Windows x64、FMOD Studio 2.04.00 和 Python 3.11 上实测。项目要求 Python 3.10+，建议用 [uv](https://docs.astral.sh/uv/)。先在 Studio 打开已保存的 `.fspro`，确认脚本服务可用。首次试用请选择副本。

```powershell
git clone https://github.com/HinataYoki/Fmod-Mcp.git
Set-Location Fmod-Mcp
uv sync --locked --no-dev
uv run --locked --no-dev fmod-direct-mcp --check
uv run --locked --no-dev fmod-direct-mcp --list-tools
```

`--check` 直接读取工程路径、Studio 版本、事件和 Bank 数量，然后退出。`--list-tools` 离线列出当前模式的工具。省略二者时启动 stdio 服务并等待 MCP 客户端请求。

### 接入 Codex

把以下示例加入 Codex 配置中的空闲服务名。使用实际可执行文件路径。Windows 可在仓库根执行 `(Resolve-Path .venv/Scripts/fmod-direct-mcp.exe).Path`。macOS 和 Linux 的虚拟环境使用 `.venv/bin/fmod-direct-mcp`，这两个平台尚未实测。

```toml
[mcp_servers.fmod]
command = "D:/Tools/Fmod-Mcp/.venv/Scripts/fmod-direct-mcp.exe"
args = ["--mode", "inspect"]
```

其他支持 stdio 的客户端见 [JSON 示例](examples/mcp.json)。希望直接编辑时，把上一例的 `args` 换成下面一行，然后重启这条连接。路径要与当前打开的工程一致。

```toml
args = ["--mode", "edit", "--project", "D:/Audio/Demo/Demo.fspro"]
```

## 使用内置编辑器技能

MCP 自带 [FMOD Studio 技能](skills/fmod-studio/SKILL.md)。连接后调用 `fmod_studio_guide`，按 `section` 获取 `index`、`authoring`、`mcp` 或 `delivery`。例如用 `{"section":"mcp"}` 查看批量改动与回读流程。工具返回当前访问模式，离线可用。使用 Magpie 时只接入 MCP，工具名可能显示为 `fmod__fmod_studio_guide`。技能和工具随版本一起更新，无需另装。

## 选择权限

| 模式 | 数量 | 可执行操作 |
| --- | ---: | --- |
| `inspect` 默认 | 40 | 只读查询、项目检查、事件预览差异。不会发出可应用令牌 |
| `edit` | 98 | 包含查询、试听、创建事件、调整参数、Mixer、轨道和批量编辑。要求 `--project` |
| `publish` | 101 | 另开 `audio_import`、`project_save` 和 `project_build`。要求 `--project` |

- 启用写入后，每次执行都在同一个 Studio 脚本中先核对当前工程绝对路径。切换工程后旧连接拒绝操作。只读模式也可指定 `--project` 锁定目标。
- 单项编辑立即影响 Studio 内存。批量入口先用 `event_changes_preview` 生成差异，再用 `event_changes_apply` 提交。确认令牌限本次连接、五分钟内有效、只能使用一次。单项工具不经过该预览步骤。
- 导入音频会立即写磁盘。同名导入默认拒绝覆盖。需要替换时，先查 `audio_usage` 确认影响范围和原文件备份，再传入与目标匹配的 `replace_audio_guid`。保存会包含手动修改，调用时还要传入绝对工程路径。构建要求明确的 Bank 和平台，Master 与字符串 Bank 也可能变化。建议在版本控制下操作。
- 不开放任意脚本执行和通用删除工具。只连接本机回环地址。只读边界作用于本 MCP 服务，Studio 脚本端口本身仍具备写入能力。
- [xDarkzx 的上游项目](https://github.com/xDarkzx/Dans_Fmod_Studio_MCP)提供了制作工具基础。本项目采用独立传输、工具分级、工程校验和批量预览流程，保留了适用的上游模块和 [Apache-2.0 许可](LICENSE)。

## 可以直接这样问

- “先确认当前工程。列出没有直接分配 Bank 的事件，按输出总线分组。”
- “查这个脚步事件有哪些轨道、素材变体和标签，哪些事件共用这个参数？”
- “用已有的三条音效建一个随机池，设置成 3D，衰减范围设为 1 到 16 米。先别保存。”
- “把指定的三个事件下调 2 dB。先给我看原值与目标值，等我确认再应用。”
- “检查所选事件与引擎约定的路径、GUID、空间属性和标签顺序是否一致。”

GitHub Actions 在 Linux、Windows 和 macOS 上运行离线测试，检查源码发行包和 wheel，并从独立环境启动 MCP。真实 Studio 修改、保存和构建在本地工程副本上单独验证。已实测范围、仍需验证的能力及错误恢复方式见[验证说明](docs/development.md)。
