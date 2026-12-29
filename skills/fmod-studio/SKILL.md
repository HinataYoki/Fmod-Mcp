---
name: fmod-studio
description: 制作和排查 FMOD Studio 的事件、音频变体、标签参数、空间化、混音与 Bank 交付。用于 Studio 操作教学和 FMOD Direct MCP 工作流。游戏里的监听器、实例生命周期与平台加载交给对应的引擎工程检查。
---

# FMOD Studio 制作与交付

通过 `fmod_studio_guide` 的 `section` 读取下列章节。可在没有运行 Studio 时查阅。工具可能有客户端前缀，以实际可用工具和返回的 `access` 为准。

| 任务 | 章节 |
| --- | --- |
| 事件、时间线、随机变化、参数、3D、混音或性能 | [authoring](references/authoring.md) |
| 查工程、反查素材、创建事件、批量预览或对照引擎约定 | [mcp](references/mcp.md) |
| 保存、构建、检查交付物、游戏里听到旧声 | [delivery](references/delivery.md) |

## 先确定工作对象

1. 教学或方案问题直接解释操作和可观察结果。实际操作先用 `project_get_info` 确认工程绝对路径、Studio 版本和访问模式。MCP 能读到未保存的编辑。`modified: null` 表示改动状态未知。
2. 核对一个已知的事件和一次目标行为。记录路径与 GUID、直接分配的 Bank、输出总线、2D 或 3D、标签顺序和停止条件。项目有自己的音频规范时，优先保留已有命名与引擎映射。
3. `inspect` 只读。`edit` 在绑定的工程内试听或修改，单项修改立即生效。`publish` 才开放导入、保存和构建。访问范围不足时给出可复核的计划，保持当前权限设置。询问和检查任务不写入。
4. 批量修改先预览差异。写入后回读字段，单独记录 Studio 试听、磁盘文件和游戏实听结果。超时后先检查当前状态，避免重复执行。不能从事件清单推断游戏已加载新版本。

本技能对应 FMOD Direct MCP 与 Studio 2.04。其他版本请核对匹配的[Studio 手册](https://www.fmod.com/docs/2.04/studio/welcome-to-fmod-studio.html)。
