# 开发与验证

[使用说明](../README.md) · [制作示例](../skills/fmod-studio/references/mcp.md) · [来源与许可](../THIRD_PARTY_NOTICES.md)

## 内置指南

`tools/guide.py` 只接受固定章节，`fmod_studio_guide` 不连接 Studio。指南源文件放在 `skills/fmod-studio`，wheel 由 Hatch 一起打包，开发安装直接读取同一份源文件。更新说明后，运行 `uv run --locked python -m pytest -q tests/test_guide.py`，检查三种模式的权限和章节映射。从仓库外验证安装后的文件读取，避免只在源码目录内能用。

## 一次调用经过哪些步骤

1. `server.py` 用 FastMCP 提供 stdio 服务。`Catalog` 在注册工具时筛选权限。只读工具必须列在 `READ`，导入、保存和构建列在 `DISK`。新增工具前先判定副作用。`ToolAnnotations` 只用于提示客户端。
2. `bridge.py` 的 `Settings` 校验端口和指定的工程文件。`StudioClient` 串行发送请求。每个客户端实例用异步锁，同一临时目录内的不同进程按端口使用文件锁，端口正忙时返回错误。Studio 界面和其他脚本仍可改动工程。
3. 每次调用直连 `127.0.0.1` 上的 [Studio 脚本服务](https://www.fmod.com/docs/2.04/studio/scripting-terminal-reference.html)。脚本模板来自仓库，参数、预期工程路径和请求 ID 编码为 JSON。先在 Studio 中比较 `studio.project.filePath`，再在同一次脚本执行中调用工具。Windows 下比较时统一路径分隔符并忽略大小写。路径绑定无法区分原位置被替换的工程文件。
4. 实测 Studio 2.04.00 会先发送欢迎信息，随后可能出现额外日志。接收端按 NUL 字符分帧，识别错误或 `out()`，解析完整的 JSON 并核对请求 ID。请求上限 256 KiB，累计回包上限 8 MiB。普通调用超时 15 秒，长调用为 300 秒。
5. `tools/live.js` 把 Studio 对象转换成普通值，`queries.py` 负责清单、引用关系和交付检查。`instruments.py` 处理素材变体、空间属性等操作。`tools/changes.py` 与 `tools/edits.js` 负责批量预览和应用。其余制作工具按模块注册，保留了上游衍生文件的修改说明。

## 写入与恢复

- 服务只接受已注册的工具。新增命令时用类型化参数和 `p` 传值，禁止把调用者的输入拼入脚本文本。脚本会用 `splitlines()` 合并成一行，请用块注释，避免双斜线注释吞掉后续代码。
- 单项修改直接作用于当前工程。批量入口每次最多处理 50 个事件，预览返回完整的前后值。可写连接最多缓存 32 个计划，每个令牌仅在当前服务进程内有效，五分钟过期，应用前即消耗。服务从缓存读取原计划并重新检查事件 GUID、路径、名称、音量、最大声部数、空间属性、直接 Bank 和输出总线。Bank 和总线按路径对比，其余轨道或素材变化不在校验范围内。
- 应用时回读字段。若写入中途失败，按相反顺序尽力还原已经触及的事件。没有跨进程事务保证。超时、断线、解析错误或 Studio 崩溃都可能使结果未知。先用 `event_inspect` 对照原始差异，在 Studio 核对改动，再决定是否重新预览。传输层不自动重放调用。
- 目前没有通用删除、任意脚本执行或隐式保存入口。实测版本没有可靠的 `project.isModified` 或 `saveAll()`。`project_get_info` 在无法判断时返回 `modified: null`。保存由 `project_save` 显式调用 `project.save()`，会包含用户的其他改动。导入和构建有文件副作用。
- Studio 能够读到最新的内存状态。交付前应另查构建日志、实际 Bank、目标平台和引擎中的播放。应使用可信的本机脚本服务和工程。MCP 的工具权限仅约束本服务发出的请求。

## 本地开发

在仓库根执行以下 PowerShell 命令。离线用例不需要打开 Studio。

```powershell
uv sync --locked
uv run --locked ruff check src tests
uv run --locked ruff format --check src tests
uv run --locked python -m pytest -q -m "not studio"
uv build --wheel --no-sources
```

`tests/test_bridge.py` 检查中文、特殊字符、分段读取、错误帧、返回身份和超时。`tests/test_server.py` 检查 stdio 握手、权限、参数、只读查询的副作用与令牌行为。修改工具注册后同步核对各模式数量、使用说明和类型约束。打包后在仓库外新环境执行 `--check` 和 `project_audit`，确认安装后的包能读取脚本资源。

### 联机只读检查

请先复制完整工程，检查副本的输出位置和素材路径，确保 Studio 当前打开的是副本。工程路径必须替换为实际路径。第二项检查向服务提供一个不同的目标文件，预期 Studio 拒绝访问。

```powershell
$env:FMOD_TEST_PROJECT = "D:/Audio/Demo/Demo.fspro"
uv run --locked python -m pytest -q tests/test_studio.py -k "live_inventory or live_rejects_another_project"
```

### 联机写入检查

只在允许丢弃的副本上运行。以下用例新建带中文名称的事件，修改音量、最大声部数、3D 和标签参数，验证预览冲突和重复令牌。执行结束后事件仍留在内存中，测试不会自动保存。

```powershell
$env:FMOD_TEST_WRITES = "DISPOSABLE"
try {
    uv run --locked python -m pytest -q tests/test_studio.py -k unsaved_event_and_conflict
} finally {
    Remove-Item Env:FMOD_TEST_WRITES -ErrorAction SilentlyContinue
    Remove-Item Env:FMOD_TEST_PROJECT -ErrorAction SilentlyContinue
}
```

## 0.1.0 的实际验证范围

| 环境 | 已观察到的结果 |
| --- | --- |
| Windows x64、Python 3.11 | 离线测试 27 项通过，构建后在独立虚拟环境和仓库外完成连接检查、列举工具及工程审查 |
| FMOD Studio 2.04.00 工程副本 | 3 项联机测试通过。另通过 stdio 逐一调用 39 项只读工具并获得响应 |
| 选定的制作操作 | 试建事件、音轨、标记、SingleSound 与 MultiSound，回读参数、空间化、路由、自动化、快照和批量变更。验证了冲突拒绝和重复令牌拒绝 |
| 文件操作 | 在副本上显式保存并构建指定的 Desktop Bank，检查到目标、Master 和字符串 Bank 文件 |

尚未逐个验证所有写入操作、跨版本兼容性、其他操作系统、每种构建平台和游戏运行时。只读工具收到回包仅说明对应的测试请求可用。工程规模、对象类型、实际音频效果以及复杂路由需要结合目标项目验证。
