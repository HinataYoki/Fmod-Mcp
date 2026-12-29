# 开发与验证

[使用说明](../README.md) · [制作示例](../skills/fmod-studio/references/mcp.md) · [来源与许可](../THIRD_PARTY_NOTICES.md)

## 内置指南

`tools/guide.py` 只接受固定章节，`fmod_studio_guide` 不连接 Studio。指南源文件放在 `skills/fmod-studio`，wheel 由 Hatch 一起打包，开发安装直接读取同一份源文件。更新说明后，运行 `uv run --locked python -m pytest -q tests/test_guide.py`，检查三种模式的权限和章节映射。从仓库外验证安装后的文件读取，避免只在源码目录内能用。

## 一次调用经过哪些步骤

1. `server.py` 用 FastMCP 提供 stdio 服务。`Catalog` 在注册工具时筛选权限。服务按签名拒绝未知参数。只读工具必须列在 `READ`，导入、保存和构建列在 `DISK`。新增工具前先判定副作用。`ToolAnnotations` 只用于提示客户端。
2. `bridge.py` 的 `Settings` 校验端口和指定的工程文件。`StudioClient` 串行发送请求。每个客户端实例用异步锁，同一临时目录内的不同进程按端口使用文件锁，端口正忙时返回错误。Studio 界面和其他脚本仍可改动工程。
3. 每次调用直连 `127.0.0.1` 上的 [Studio 脚本服务](https://www.fmod.com/docs/2.04/studio/scripting-terminal-reference.html)。脚本模板来自仓库，参数、预期工程路径和请求 ID 编码为 JSON。先在 Studio 中比较 `studio.project.filePath`，再在同一次脚本执行中调用工具。Windows 下比较时统一路径分隔符并忽略大小写。路径绑定无法区分原位置被替换的工程文件。
4. 实测 Studio 2.04.00 会先发送欢迎信息，随后可能出现额外日志。接收端按 NUL 字符分帧，识别错误或 `out()`，解析完整的 JSON，核对请求 ID、成功标记、工程路径和结果字段。请求上限 256 KiB，累计回包上限 8 MiB。普通调用超时 15 秒，长调用为 300 秒。
5. `tools/live.js` 把 Studio 对象转换成普通值，`queries.py` 负责清单、引用关系和交付检查。`instruments.py` 处理素材变体、空间属性等操作。`tools/changes.py` 与 `tools/edits.js` 负责批量预览和应用。其余制作工具按模块注册，保留了上游衍生文件的修改说明。

## 写入与恢复

- 服务只接受已注册的工具。新增命令时用类型化参数和 `p` 传值，禁止把调用者的输入拼入脚本文本。脚本会用 `splitlines()` 合并成一行，请用块注释，避免双斜线注释吞掉后续代码。
- 单项修改直接作用于当前工程。批量入口每次最多处理 50 个事件，预览返回完整的前后值。可写连接最多缓存 32 个计划，每个令牌仅在当前服务进程内有效，五分钟过期，应用前即消耗。服务从缓存读取原计划并重新检查事件 GUID、路径、名称、音量、最大声部数、空间属性、直接 Bank 和输出总线。Bank 和总线同时核对路径与 GUID，同名替换会使预览失效。其余轨道或素材变化不在校验范围内。
- 应用时回读字段。若写入中途失败，按相反顺序尽力还原已经触及的事件。没有跨进程事务保证。超时、断线、解析错误或 Studio 崩溃都可能使结果未知。先用 `event_inspect` 对照原始差异，在 Studio 核对改动，再决定是否重新预览。传输层不自动重放调用。
- 目前没有通用删除、任意脚本执行或隐式保存入口。实测版本没有可靠的 `project.isModified` 或 `saveAll()`。`project_get_info` 在无法判断时返回 `modified: null`。保存由 `project_save` 显式调用 `project.save()`，会包含用户的其他改动。导入和构建有文件副作用。同名外部文件覆盖要求显式提供匹配的素材 GUID。替换前核对素材目录、现有引用与备份。
- Studio 能够读到最新的内存状态。交付前应另查构建日志、实际 Bank、目标平台和引擎中的播放。应使用可信的本机脚本服务和工程。MCP 的工具权限仅约束本服务发出的请求。

## CI 与本地验证

[CI 工作流](../.github/workflows/ci.yml) 在推送到 `main`、创建或更新拉取请求及手动触发时运行。自动任务覆盖 Ubuntu 上的 Python 3.10 和 3.15、Windows 上的 3.11、macOS Intel 上的 3.14。手动运行时还可以选 `macos-latest`。同一分支的新提交会取消该分支同一类触发的旧任务。

以下检查无需安装 Studio。请在仓库根执行，构建输出目录内应只有本次的源码包和 wheel。

```powershell
uv sync --locked
uv run --locked ruff check src tests scripts
uv run --locked ruff format --check src tests scripts
uv run --locked python -m pytest -q -m "not studio"
uv build --no-sources
uv run --locked python scripts/check_distribution.py
```

- `tests/test_bridge.py` 验证特殊字符、分段读取、错误帧、返回身份、互斥和超时。`tests/test_server.py` 检查权限、参数、只读查询、曲线输入和令牌。`tests/test_audio_import.py` 检查路径、空文件、PCM 数字静音和长静音开头。`tests/test_guide.py` 检查内置章节和 stdio。
- `scripts/check_distribution.py` 核对源码包、wheel、许可、脚本和技能文件。随后按锁文件安装运行依赖，在仓库外新建隔离环境安装 wheel，通过 stdio 逐个启动三种模式，检查工具清单、输入约束与全部技能章节。传入目录参数可改用其他构建目录。

## 真实 Studio 验收

使用独立副本，在 Studio 打开复制的 `.fspro`。先核对素材根目录和 Bank 输出位置都在副本内，避免共用正式项目目录。测试只连本机默认脚本端口。GitHub Actions 不会启动 Studio 或接触本机工程。

### 清单和内存编辑

将示例路径替换为打开的副本。第一条测试核对清单和工程绑定。第二条显式启用临时编辑，会创建事件、轨道、参数、标记、Bank、混音组、VCA 和快照，检查跨对象写入、曲线精度、同名冲突和过期预览。完成后关闭副本，放弃改动。

```powershell
$env:FMOD_TEST_PROJECT = "D:/Audio/Demo-Copy/Demo.fspro"
try {
    uv run --locked python -m pytest -q tests/test_studio.py -k "live_inventory or live_rejects_another_project"
    $env:FMOD_TEST_WRITES = "DISPOSABLE"
    uv run --locked python -m pytest -q tests/test_studio.py -k "not test_publish_copy"
} finally {
    Remove-Item Env:FMOD_TEST_WRITES -ErrorAction SilentlyContinue
    Remove-Item Env:FMOD_TEST_PROJECT -ErrorAction SilentlyContinue
}
```

### 单独验证导入、保存和构建

此项会把所有待保存修改写入磁盘。在系统临时目录下直接新建一层文件夹，复制一份全新工程，包含 `Assets` 和 `Metadata`，不要带入链接或旧的 `Build`。只支持副本本地素材目录、默认的 `Build` 输出和无 Bank 子目录的工程。以副本中的非静音 WAV、已有根级 Bank 和平台名替换下方示例。

```powershell
$env:FMOD_TEST_PROJECT = Join-Path ([IO.Path]::GetTempPath()) "Studio-Copy/Demo.fspro"
$env:FMOD_TEST_WRITES = "SAVE_AND_BUILD_DISPOSABLE"
$env:FMOD_TEST_AUDIO = "SFX/Hit.wav"
$env:FMOD_TEST_BANK = "SFX"
$env:FMOD_TEST_PLATFORM = "Desktop"
try {
    uv run --locked python -m pytest -q -s tests/test_studio.py -k test_publish_copy
} finally {
    Remove-Item Env:FMOD_TEST_PROJECT, Env:FMOD_TEST_WRITES, Env:FMOD_TEST_AUDIO, Env:FMOD_TEST_BANK, Env:FMOD_TEST_PLATFORM -ErrorAction SilentlyContinue
}
```

该测试会复制一份唯一命名的音频，检查重名阻断、GUID 替换、素材复用和事件引用，保存后核对文件与元数据并构建指定 Bank。进一步验证时，重开副本对照测试打印的 GUID，用运行库加载实际构建产物。

## 本轮实测范围

- Windows x64、Python 3.11、FMOD Studio 2.04.00。离线用例 43 项，联机回归 10 项，联机测试分两组在独立副本运行。
- 另外逐项调用 101 个工具，包括离线指南、空事件上的播放控制和单独的 3 个磁盘操作。逐项调用说明这些示例输入可用，不能覆盖每一种参数组合。快照绑定只建立快照轨，仍需设置覆盖值和试听。
- 重开保存后的副本并核对 GUID、素材引用、文件内容、音量和 Bank。Windows FMOD 运行库在无声输出模式下加载 Desktop 的 Master、字符串和目标 Bank，按路径解析到同一事件 GUID 和有效时长。
- 未验证游戏内播放、实际听感、其他 Studio 版本和其他平台的真实编辑或构建。
