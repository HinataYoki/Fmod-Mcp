# 制作与排查

所有示例名称均为占位。先执行 `project_get_info`，核对返回的工程文件、版本、访问模式和工作区 GUID。返回的 `modified: null` 表示当前版本不提供可靠的改动标志，请直接查看 Studio 未保存内容。

## 从事件追到混音

1. `event_search` 可组合名称片段 `query`、`spatial`、完整的 `bank:/` 与 `bus:/`。单页上限 200 条，继续传入 `next_offset`，直到返回 null。编辑期间清单可能变化，重要操作请用 GUID 复核。
2. `event_inspect` 返回输出、直接 Bank、3D、事件主轨音量、最大声部数、局部或全局参数、轨道、乐器以及多音色素材。`track.guid` 用于放声音，`track.strip` 用于自动化与混音。
3. `audio_assets` 通过相对路径查音频 GUID。`audio_usage` 反查使用这个音频的事件、轨道及子乐器，覆盖直接引用和播放列表，不跟随事件间引用。`mixer_tree` 只统计直接连接的事件，最终听感还受发送、Snapshot、VCA 与游戏音量影响。
4. `parameter_usage` 查看共享预设的使用者和标签次序。`event_parameter_cursor` 在 Studio 移动试听游标，支持标签名和数值。`parameter_set_initial`、`parameter_set_labels` 则改变共享预设。不要把试听值写成默认值。

## 导入和替换音频

`audio_import` 会立即写磁盘。先用 `project_get_info.assets_directory` 核对当前素材根目录，再查 `audio_assets`。源文件已在当前工程的素材目录并已建索引时，传它的绝对路径会复用原对象，返回 `reused: true`。外部文件默认按文件名导入素材根目录。

同名文件会阻止普通导入。保留两个版本时请换一个源文件名。要更新已有音效，先查 `audio_usage` 确认所有受影响的事件，确认替换意图并保留旧文件。仅在导入位置与目标一致时，额外传 `replace_audio_guid` 指定原 AudioFile GUID。替换后查 `replaced`、素材 GUID、时长和事件引用。未编入素材索引的磁盘文件不能通过此方式覆盖。

## 从已导入素材创建事件

1. `folder_create` 用 `{"path":"SFX/Player"}` 查找或创建事件目录。用 `bank_list`、`mixer_tree` 和 `audio_assets` 核对目标存在。
2. `event_create` 接受下面的参数。若只放一个素材，可以额外传入 `audio_guid`。保留返回的事件 GUID 方便之后改名。

```json
{"name":"Step","folder":"event:/SFX/Player","bank":"bank:/SFX","bus":"bus:/SFX/Footsteps"}
```

3. 用 `event_add_track` 建轨道，`sound_place_variants` 传入 `event_target`、`track_target` 和 `audio_guids`。一条素材创建 SingleSound，多条创建 MultiSound。`duration` 留 0 时按最长素材时长放置。用 `sound_adjust` 调整起点、时长和音量，再在 Studio 听实际变化。
4. `event_spatializer` 添加或复用主轨 Spatializer，并设置事件最小和最大距离。已有其他空间化来源或效果器覆盖距离时先检查。`event_audition_position` 调整 Studio 试听位置。`event_play`、`event_playback_status` 与 `event_stop` 控制与核对试听。
5. `parameter_add` 创建标签参数时传 `param_type="UserEnumeration"` 和非空 `labels`。已有预设用 `parameter_link` 关联。需要在 Studio 设置或检查各乐器的触发条件。创建标签本身不会自动决定哪个素材应该播放。

## 参数、自动化与混音

- 标签型参数有 N 个标签时，索引为 0 到 N−1。Studio 2.04 的 `maximum` 返回 N。调用 `parameter_set_labels` 时保留游戏依赖的标签次序，缩减前检查 `initial` 和引用处的取值。离散参数创建时的 `max` 包含最后一个可用值，Studio 回读的上限比它大 1。用 `parameter_list` 复查。
- `automation_add_curve` 传 `target`、`property`、`driver`、`driver_type` 和 `points`。事件音轨的目标用 `mixerGroupGuid`。时间线的驱动用所属事件，位置单位为秒。参数驱动可用 `parameter:/Intensity`，位置为参数值。先查 `automation_list`，已有相同点时 `added` 为 0，同位置不同值会报冲突。需调整现有点时在 Studio 中编辑并重新回读。
- `mixer_send_create` 创建同一事件的返回轨和 Send。用 `mixer_effect_list` 核对返回总线和发送电平。`vca_assign` 后用 `vca_info.strips` 检查成员。`snapshot_bind_group` 只创建或复用快照轨，在 `snapshot_info.tracks` 回读绑定后，还需在 Studio 设置并试听实际覆盖值。

## 一次改动多个事件

将以下 JSON 作为 `event_changes_preview` 的工具参数。音量是绝对 dB 值，`banks` 是整套直接分配，省略字段保持原值。空列表会解除全部直接分配。

```json
{
  "changes": [
    {"target":"event:/SFX/Player/Step","volume_db":-4.5,"max_voices":6},
    {"target":"event:/SFX/Player/Jump","bus":"bus:/SFX","banks":["bank:/SFX"]}
  ]
}
```

一次最多 50 项。调用者核对 `before / after`，确认后向 `event_changes_apply` 传 `{"token":"预览返回值"}`。服务只接受自己保存的原计划。在同一次 Studio 执行中重新读事件身份、名称、音量、并发上限、Bank 和输出总线的路径及 GUID。即使路径相同，换过对象也需要重新预览。该校验不覆盖无关轨道或素材编辑。

执行中若 Studio 报错，会按反序尝试恢复已触及字段。该机制没有跨进程事务保证。通信中断、Studio 崩溃或恢复失败时必须先回读，不能假定全部撤销。令牌用于绑定计划，不能替代客户端对用户意图的判断。

## 与引擎交付约定对照

`event_check_contract` 接收最多 200 条期望。只比较提供的字段，Bank 检查是否包含指定成员。示例用局部标签的实际顺序。

```json
{
  "expected": [
    {"path":"event:/SFX/Player/Step","spatial":true,"bank":"bank:/SFX",
     "bus":"bus:/SFX/Footsteps","labels":{"Surface":["Stone","Wood","Metal"]}}
  ]
}
```

`project_audit` 报告未直接分配 Bank 或没有直接输出的事件。这些可能是草稿或嵌套引用。`project_build_info` 列出目标名和工程输出配置。在 publish 模式使用 `project_save` 保存，按 `project_build` 传入 `{"banks":["SFX"],"platforms":["Desktop"]}` 定向构建。再检查 Studio 构建日志、实际文件、引擎导入和运行时播放。内存清单无法证明游戏已经加载新版本。

[FMOD 脚本 Project API](https://www.fmod.com/docs/2.04/studio/scripting-api-reference-project.html) · [事件 API](https://www.fmod.com/docs/2.04/studio/scripting-api-reference-project-model-event.html) · [Bank 交付](https://www.fmod.com/docs/2.04/studio/getting-events-into-your-game.html)
