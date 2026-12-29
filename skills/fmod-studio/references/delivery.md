# 从内存中的工程到目标平台

## 清点

获取 `project_get_info` 和 `project_build_info`。核对工程、目标平台和输出位置。`project_audit` 报告缺少直接分配的事件。逐项查清是否为嵌套引用、草稿或仅供试听，不要据此自动分配或删除。用 `event_check_contract` 对照游戏约定，关注路径、GUID、空间、输出、Bank 和标签顺序。

Studio 的脚本接口读取当前内存状态。命令行打开的工程反映已保存的状态。要对照两者时，先确认版本、未保存内容和文件所属工作区。需要批量验证时使用独立副本，并检查其输出目录是否仍然指向正式工程。

导入音频前单独核对 `project_get_info` 返回的 `assets_directory`。同名替换会立即修改源素材，放弃未保存的工程编辑无法撤销磁盘覆盖。先核对 `audio_usage` 和原文件备份，再按 `mcp` 章节的导入流程操作。

## 保存和构建

1. 用户要求保存时，核对其他待保存改动。`publish` 模式用 `project_save`，在 `confirm_project` 中重复绑定的绝对工程路径。保存会包含手动改动。返回值不确定时先查磁盘和 Studio。
2. 构建前明确目标平台与 Bank 名称。用 `project_build` 传入实际存在的 `banks` 和 `platforms`，例如 `{"banks":["SFX"],"platforms":["Desktop"]}`。构建没有隐式保存步骤。只需要验证计划时保留在清点阶段。
3. 检查 Studio 构建日志及目录中真正变化的文件。单独构建也可能更新 Master 与字符串 Bank。事件分配发生转移时同时检查原 Bank 与新 Bank。路径和 GUID 清单可能来自另一次导出，务必注明版本。
4. 区分源工程、素材和交付文件。遵循项目的版本管理规则，排除缓存、用户配置和临时报告。向引擎交付时附上事件路径、GUID、标签顺序、空间属性、平台和变动 Bank。

## 游戏内仍是旧音或无声

按同一触发条件分层核对。先在 Studio 用默认参数独立试听，再核对已保存的工程与目标目录中的文件，随后确认引擎实际导入、加载的 Bank 和字符串映射。最后查运行时事件触发、监听器、距离、参数、混音和实例停止条件。逐步定位，不要直接清缓存或重建所有平台。Live Update 的状态与本地脚本端口分别判断。

[Bank 交付](https://www.fmod.com/docs/2.04/studio/getting-events-into-your-game.html) · [命令行](https://www.fmod.com/docs/2.04/studio/advanced-topics.html) · [Studio 脚本服务](https://www.fmod.com/docs/2.04/studio/scripting-terminal-reference.html)
