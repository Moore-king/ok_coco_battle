# CHANGELOG

## 3.0.9（2027-01-03，重开 / 暂停菜单快速刹停 + 清空角色实例）

> **发布状态**：维护者 2027-01-03 审核通过并发布（GitHub Release `ok_coco_battle v3.0.9`，tag `v3.0.9` → `4f5b961`）；随 OKWW-GB v4.0.7.01 整包内置（上一发布 v3.0.8）。
- **新增「重开 / 暂停菜单快速刹停 + 清空角色实例」（GB 适配，`coco_src/combat_tasks.py`；不改镜像、不加设置项、不改默认值）**：
  - 背景：工坊队伍宏多为长循环；按 ESC 弹暂停菜单、或重开进入加载黑屏时，原先要等 `CombatCheck` 常规脱战判定（宏无怪 5s + 队伍 HUD 丢失 8s，或 `target_enemy` 超时 3s），期间宏继续空按、角色实例留在旧状态，下一局按 F 不一定从启动轴第 1 帧开始。
  - 后台 50ms daemon 线程（`_GbAbortWatcher`，弱引用当前 AutoCombatTask）：读物理 ESC 上升沿（脚本自己经 `send_key` / `send_key_down` / `send_key_up` 发的 ESC 用时间窗过滤；不在前台、F9 暂停时不计）；每 200ms 对 `executor._last_frame` 做 32 步长纯黑采样（`max < 12`，连续 ≥0.35s 判重开加载黑屏）。
  - 战斗线程快路径只在 `AutoCombatTask.sleep()` / `next_frame()` 末尾查 `_gb_abort_combat` / `_gb_esc_check_pending` 两个布尔位（无识图、无清帧缓存）；ESC 后 0.15s 核对一次 `in_team()[0]`（2s 窗口内），HUD 消失即 `reset_auto_combat`（清 `chars` / `freeze_durations` + 脱战状态）并抛 `NotInCombatException`；黑屏直接同路径收手。
  - `run_auto_combat` 正常返回 True 后也清空 `chars` / `freeze_durations`，保证下一局按 F 重新 `load_chars` 从启动轴第 1 帧开始；`enable` / `combat_end` / `reset_auto_combat` 清标记；仅作用于 `AutoCombatTask`（打本任务自己的重开逻辑不动）。
- **测试**：新增 `tests/test_combat_fast_abort.py` 10 项（黑帧采样、ESC 上升沿/前台/暂停/自按过滤、0.15s 等待与 in_team 判定、2s 过期、黑屏持续 0.35s、`run_auto_combat` 清实例、send_key 自按 ESC 跟踪）→ 插件 **14 模块 215 项**；宿主 E2E `e2e_isolated_host.py` 增 `fast_abort` 探针（真实 AutoCombatTask 桥接方法覆盖 + 黑帧采样 + 默认标记清零）。
- manifest 版本 3.0.8 → **3.0.9**；插件仍 **176 文件**（仅改 `coco_src/combat_tasks.py`）。

## 3.0.8（2027-01-02，同步上游 coco-ww v4.0.19「小更新」；已发布 2027-01-03 00:58）

> **发布状态**：维护者 2027-01-03 00:58 审核通过并发布（GitHub Release `ok_coco_battle v3.0.8`，tag `v3.0.8` → `872ae52`）；随 OKWW-GB v4.0.7.00 整包内置（上一发布 v3.0.7）。
- **同步上游 coco-ww v4.0.19（v4.0.18 → v4.0.19：上游 23 改 + 2 新增，镜像 20 改 + 2 新增；三方合并 3 个冲突文件）**：
  - 新增 `char/kits.py`（角色机制表）与 `task/kit_switch.py`（按机制选下一个上场的人：心锁莉队 / 奥古斯塔-尤诺-守岸人队）；内置角色调整：凌阳、灯灯、炽霞、秧秧打法重写，丹瑾 / 卡卡罗 / 锁瞑 / 釉瑚 / 莉莉 / 安娜调整（含新特征 `youhu_no_antique` / `lily_heavy_tale`）；大招好了不再漏放（`click_liberation` 补按/闪光期抢放/HUD 等）；`BaseChar` 切人演出与精准等待暂停语义、`BaseCombatTask` 暂停时间扣除 / 输入钩子 / 内置切人接入、`AutoCombatTask.check_key_interval` 每键独立间隔（DogeOne PR）、`MatrixTask` 点卡/前往失败自动补点、`BaseWWTask` 书列表半截按钮再翻一屏、`recorder` 暂停恢复马上接着记、`endgame/axis_catalog.py` 定位 `farm4c`、`gui/CharacterCodeTab.py` 工坊筛选/显示用 `code_scenes`（同步进工坊插件）。
  - **GB 适配（旧宿主 ok-script 3.0.40 / 宿主 v4.0.7 没有上游自带新 ok 的暂停与输入钩子）**：
    1. `BaseCombatTask`：补回 `before_input` 调用（`click` / `send_key` / `send_key_down` / `mouse_down`，记按住键/鼠标）；`send_key` 走 `check_key_interval`（默认回落 `check_interval`，`AutoCombatTask` 重写后每键各算各的间隔）；`catch_up_pause` 在宿主无 `executor.paused_seconds` 时用 `executor.pause_start` 变化补算暂停时长（`resume_held_inputs` 同步标记），对比上游新框架的暂停恢复语义不变。
    2. 新特征模板 `lily_heavy_tale_3840x2160_2821_1882.png` / `youhu_no_antique_3840x2160_2811_1878.png` 放插件 `assets/templates/`，`Lily.py` / `Youhu.py` 用 `_plugin_ns()` 前缀（`ok_coco_battle/lily_heavy_tale`、`ok_coco_battle/youhu_no_antique`，同 Anna 做法；宿主 `src/Labels.py` 无这两个名字）。
    3. **「按 F 开始战斗」剧情副本误触修复（GB 适配，`coco_src/combat_tasks.py`）**：上游只按 `in_realm()` 判副本，剧情副本（如夜之城剧情秘境）里按 F 推进对话会被当成开战；桥接层 `AutoCombatTask.should_start_combat_by_key` 先检测对话/剧情界面（宿主模板 `btn_dialog_close` / `btn_auto_play_dialog` / `btn_dialog_eye`，阈值 0.75），检测到就作废这次 F 并返回 False，不再触发自动战斗；不改上游默认值。
- **测试**：新增 `tests/test_upstream_v4_0_19.py` 16 项（新模块/模板命名空间/TeamDetails farm4c+code_scenes/axis_catalog/book_row_cut/char_cannot_lock_on/F 对话防护/每键间隔/send_key/按住输入/暂停回退）；`tests/test_upstream_v4_0_19_pause.py` 5 项（改编上游 `test_auto_combat_pause.py`，在宿主 TaskExecutor 无 `paused_seconds` 下验证暂停恢复：按键/换帧/框架等待/宏等待、按住输入松开按回、长时间暂停不算超时、每键间隔）；插件 **13 模块 205 项**全过。
- 预检：上游 200 / 镜像 147 = clean 108 / adapted 25 / 已知不镜像 67 / upstream-new 0 / mirror-only 0。
- 插件文件 172 → **176**（+2 镜像 +2 模板）；manifest 版本 3.0.7 → **3.0.8**。

## 3.0.7（2027-01-01，同步上游 coco-ww v4.0.18 自动矩阵「算力支援」/定位/实拍卡面认人 + 刷4C 对齐宿主：头像图鉴 + 云游戏重启 + 名字学习过滤）

> **发布状态**：维护者 **2027-01-02 审核通过**；rev1–rev4 汇总为 **3.0.7** 包发布（GitHub Release v3.0.7，172 文件）；随 OKWW-GB v4.0.5.00 源码内置（该宿主版本按攒版政策尚未发 Release）。

- **rev5（2027-01-02，待审核同号重建）**：`manifest.json` 补 `description` 字段（插件页卡片展示：
  「鸣潮自动战斗与打本插件：大世界 / 副本自动战斗（支持云鸣潮・按 F 开始战斗・云游戏出错重启）、刷 4C 声骸（头像图鉴选 Boss、旧配置自动迁移）、深塔 / 矩阵 / 海墟自动打本，并带首页、详细面板、结束挑战、跑轴记录 4 个页签。」）。
- **rev4（2027-01-02，待审核同号重建）——补剩余两项运行期功能（上游原版遗漏）：镜像 `task/WWOneTimeTask.py` + 注册 `FStartCombatTask` 兼容壳**：
  - 新增镜像 `src_mirror/src/task/WWOneTimeTask.py`：上游新版深塔/矩阵/海墟开跑 `game_to_front` 把鸣潮切前台（已在最前不动；Windows 不让切日志提示
    「点一下游戏窗口」；刷 4C 不切）；GB 适配：鼠标复位卡按类名找宿主注册的 `MouseResetTask`（镜像无 `task/MouseResetTask.py`，且不能按 coco_src 同名类匹配），
    找不到跳过。`coco_src/__init__.py` 白名单移除 `task/WWOneTimeTask`、`tools/sync_upstream.py` `NOT_MIRRORED` 去掉该项 →
    预检 **上游 198 / 镜像 145：clean 108、adapted 23、已知不镜像 67**、upstream-new 0、mirror-only 0。此前任务类写了 `game_to_front=True` 但宿主旧版基类不读，切前台静默失效。
  - `manifest.json` 注册 `["coco_src.combat.FKeyStart", "FStartCombatTask"]`（上游 `config.py` trigger_tasks 同款、`visible=False` 不上任务页）：
    旧队伍/工坊代码按类名找它读 `enabled`/`f_start_delay`/`grace_limit`（转自「自动战斗」卡片设置）；此前没注册 → 读不到退化成默认（开、0 秒）。
  - 新测 `tests/test_upstream_followups.py` 10 项（镜像文件替代宿主兜底、鼠标复位按类名、切前台成功/已在前台/超时提示、刷 4C 不切、深塔矩阵海墟 `game_to_front=True`、
    manifest 注册、兼容壳转发设置、构造后 visible=False）→ 插件 11 模块 **184 项**；插件文件 171 → **172**（内置副本同步）。
  - 维护者 2027-01-02 确认：抽卡记录不合并；日志导出不合并（OKWW-GB 日志页/连接弹窗已有「导出日志」，`logs/` 整个目录打包、插件日志同写其中）。
- **rev3（2027-01-02，待审核同号重建）——继续按上游 v4.0.18 EndgameTab 逐项对齐（细心复查补漏）**：
  - 深塔/海墟读怪缓存接进「自动打本」页配队选项：`_tower_effects`（`load_effects`）、`_wastes_cache` 四元组（`load_gold/load_resist/load_features/load_monsters`），
    `_plan_options` 传 `tower_effects`/`wastes_features`/`wastes_monsters`；位置列悬停带该层怪/干扰摘要，问题行带橙色感叹号 `issue_icon`（`initStyleOption` 图标放字后）。
  - 海墟信物列按上游显示本期金色信物全名（`TOKEN_GOLD`/`find_token`/`pick_label`，旧「黄金信物2」/半截名按名字对），全自动分析下信物/增幅列灰掉。
  - 选轴格按上游：`PickCombo.tag/set_tag/paintEvent` 右侧小字写类别/要下载/共几份（`axis_tag`）、`current_axis_value` 兼容旧轴 id、自动默认选无新版那份；
    带配置轴的 `details` 卡片悬停（rev2 已有）+ 选轴面板「有新版本的包」提示（`superseded`）。
  - 配队表按内容定高（`_fit_plan_table`，表内不再出竖滚动条，整页一起滚）；全自动分析隐藏手选开关/自动按钮/加队按钮（`_update_style_view` 逻辑并入 `_sync_style_captions`），
    全自动下手动格子只提示「换回按配队表」(`_manual_blocked`)；`showEvent` 后台 `sync_workshop` 跟随工坊索引（`_sync_workshop`），退出再回来自动重读。
  - 测试 `tests/test_upstream_v4_0_18_ui.py` 6→7 项（深塔/海墟缓存选项、定高、轴格子小字、全自动拦截、后台同步工坊）→ 插件 10 模块 **174 项**。
- **rev2（2027-01-02，待审核同号重建）——插件页签补齐上游 v4.0.18 EndgameTab UI（原「UI 未跟」补完）**：
  - 新增插件自有适配版 `coco_src/TableRowDrag.py`（上游 `gui/TableRowDrag.py` 逐字，命名空间归位）与 `coco_src/MatrixAidDialog.py`
    （上游 `gui/MatrixAidDialog.py` 改 `coco_src.*` 导入；头像/流式布局取插件自己 EndgameTab 的同款函数）；
    `tools/sync_upstream.py` 的 `NOT_MIRRORED` 注释同步（上游 GUI 文件仍不直接镜像，适配版放 `coco_src/`）。
  - **配队表整行拖动**：矩阵配队表一行一张圆角卡片（六点把手、悬停高亮），按住整行可拖到同子模式别的位置——
    `CellWidgetDelegate` 卡片绘制 + `TableRowDrag`（`set_cards`/`watch`/`refresh`/`cancel`）；`_on_row_moved`/`_place_rows` 把人、轴、算力支援
    按新位置记成手选并重算核对（全自动分析不看手选、不能拖）。
  - **增幅列「算力支援」**：奇点扩张行末多「算力支援…」项（`AID_CHOICE`）；选中弹 `AidPickDialog` 挑献祭三人（每期限 2 次、自己队/已手选/已献祭的人锁定），
    存 `options['matrix_aids']`；取消退回原项；换人、换队（`_drop_aid`）、删队（位置前移）、全部改回自动同步清移；`plan.aids` 驱动该格显示三人头像与提示。
  - **定位 UI**：选轴面板按类型筛的那排并入定位（`PICK_KIND_LABELS = KIND_LABELS + STYLE_ZH`，新增 椰果/海墟上半）；`PickChoice.kind = entry.style or entry.kind`；
    带 `details` 的轴悬停显示配置卡片（头像/号位/样本链数/共效/武器/场景/说明，`details_card_text`，notes 300 字截断）；
    `team_zh` 显示的模态改用 `entry.play_modes`；全自动分析下位置列不标「手选」。
  - **开打前门禁**：`EndgameTab._toggle_matrix` 与 `HomeTab._on_onetime_action` 接 `ask_matrix_aid`（仅全自动分析 + 奇点扩张 + 非暂停 + 非排练才弹窗；
    按配队表直接放行并清 `aid_plan`）。
  - 测试：新增 `tests/test_upstream_v4_0_18_ui.py` 6 项（定位标签 / 详情卡 / 矩阵卡片+拖动+算力支援+定位 kind / 删队移位与全部改回自动 / ask 门禁 + HomeTab 放行 / AidPickDialog 选三人）
    → 插件 10 模块 **173 项**；插件文件 169 → **171**（内置副本同步）。

- **上游同步**：工作区 `coco-ww` 由 `v4.0.15` 更新到 **v4.0.18**（`src/` 194 → **198** 个 py；`tools/sync_upstream.py` 预检：
  上游 198 / 镜像 144：**clean 109、adapted 21、已知不镜像 68、upstream-new 0、mirror-only 0**）。
- **不镜像**：上游新增 `gui/MatrixAidDialog.py`（选献祭三人的对话框）、`gui/TableRowDrag.py`（配队表整行拖动）不直接镜像（rev2 起适配版在插件自有 `coco_src/` 同名模块）
  → 登记 `NOT_MIRRORED`（66 → 68）；`char/TeamDetails.py`、`char/TeamVariants.py` 上游已有，移出 `LOCAL_ONLY`。
- **采纳上游改动（镜像 16 个文件 + 2 个新文件）**：
  - 自动矩阵 S3 **「算力支援」**（特殊回路献祭三名未耗疲劳的限定五星、1.45 倍）：新增镜像 `endgame/matrix_aid.py`（选人/估分逻辑）与
    `endgame/workshop_sync.py`（三个本开打前后台拉一次工坊索引、连不上用上次）；`settings.py` 新增 `matrix_aids` 选项与 `matrix_aids()`；
    `matrix_cards.py` `AID_TITLE='算力支援'`/`AID_GAIN=1.45`；`planner.py`（`matrix_aids` 献祭占位、`keep_ready` 全自动先保现成队、海墟上半专用轴）；
    `matrix_model.py`/`matrix_run.py`/`MatrixTask.py`（按配队表打矩阵照表上打、开跑前把游戏切前台、开打前 `follow_workshop`、全自动凹分顺序 椰果→进阶→轮椅、
    打崩的局不拉低估分、重打没点上再点）；`formation.py`（实拍卡面 `CARD_BACK=(58,52,44)` 整块比，没截过卡面的角色/皮肤也认得出；
    `fatigue_readers()` 1080p 先放大再读疲劳数字；金箭头遮挡掩码；`unknown_cards(..., target=)`；`AID_CIRCLES`/`AID_LIST` 等）；
    `axis_catalog.py`（作者/工坊「定位」`style` 定 kind：椰果/轮椅/进阶/海墟上半、`is_middle`、`text_kind`；`save_workshop_codes(..., taken)` 记内容时间、
    `update_workshop_codes` 拉到比缓存旧不盖掉、`workshop_cache_stamp` 改内容校验码 crc32；`refresh_workshop_codes` 改走 `fetch_workshop_index`）；
    `char/TeamDetails.py`/`TeamVariants.py`/`gui/team_details_i18n.py`（定位/详情/变体新字段）；`char/CustomCharLoader.py`（`axis_switched_off`：队伍切在内置时打本挑中的轴照样跑导入代码；
    `read_folder_char_code(as_axis)`）；`endgame/team_code.py`（配合 `axis_switched_off` 与 `as_axis` 摘要）；`task/TowerTask.py`/`WastesTask.py`（`game_to_front=True`、
    开打前 `follow_workshop`、`unknown_cards(..., target=)`；保留 GB 宏无怪兜底 `macro_enemy_idle`）。
  - **GB 适配保留/移植**：`char/Workshop.py` 保留三源并集/镜像/缓存重写，新增上游 v4.0.18 接口 `WORKSHOP_INDEX_BYTES` + `fetch_workshop_index()`（三源强制刷新，taken=当时）；
    `char/CustomCharLoader.py` 保留 coco_src 命名空间改写（`_to_src_imports`/`rewrite_team_code_imports`）；`endgame/axis_catalog.py` 保留 `local_catalog_stamp()`；
    `endgame/planner.py` 保留 `best_packing` 内联快路径（并入上游 `worth` 参数）；`endgame/team_code.py` 保留 `apply_workshop_archive`/`download_workshop_entries` 拆分（并入 `axis_switched_off` 分支）。
  - **宿主资源**：上游新增 `assets/char_heads/cards/*.png` 46 张实拍卡面 → 同步进 OKWW-GB `working/assets/char_heads/cards/`（头像 75 → 121 张，`git add -f`）。
- **刷 4C 对齐宿主（本插件是默认在用的主路径 —— 一般人不会停用 ok_coco_battle，故把宿主 v4.0.3+ 的强项补进插件；桥接层 `coco_src/combat_tasks.py`，旧宿主缺模块静默降级）**：
  - **头像图鉴选 Boss**：战歌重奏/讨伐强敌复用宿主 `src.task.boss_picker`（`_weekly_portrait`/`_field_portrait` 编号、头像下拉+补录+自动切战斗配置）；
    旧 `Weekly Boss Name`/`Boss Challenge Name` 配置 `post_init` 自动迁移为图鉴编号（隐藏保留）；`click_book_target_by_name` 在选了图鉴目标时走 `BossRows.select`
    模板逐行匹配（不按位置猜）；没选/外文/旧宿主回退镜像按名字/序号；**特异梦魇继续按名字选**（上游图鉴不覆盖）。
  - **云游戏出错重启**：`Cloud Error Restarts`（0/1/3/5，默认 0 关）同宿主 v4.0.3+：云鸣潮 + 传送进本 + 配置 >0 时，页面卡死/断线/识别超时类异常走宿主
    `src.cloud_restart.run_with_cloud_restart`（关浏览器重开 → 等大世界 → 重跑刷 4C）；程序错误不重启。
  - **名字学习过滤修复**（2026-12-31「日日」事件：同屏两帧误读被计 2 次学进下拉）：学习按滚动位置（按钮高度序列）去重，同一屏只算 1 屏；
    ≥3 字名要 2 个不同滚动位置、2 字名要 3 个；按名字翻完找不到自动 `BossBook.forget_name` 剔除（种子名不删）；宿主 `BookSelect`/`BossBook` 同步同改。
- **测试**：新增 `tests/test_upstream_v4_0_18.py` 13 项（学习过滤 4 / 头像图鉴桥接 7 / 云重启 2）→ 插件 9 模块 **167 项**（keybar 64 + settings 5 + combat 37 + contract 5 + sync 5 + cleanup 8 + guard 24 + v4_0_15 6 + v4_0_18 13）。
- 上游新测试（`test_endgame_matrix_aid.py` 等依赖 `tests/data` 图集）沿用不整目录同步口径；插件自有 `EndgameTab.py` 的算力支援/定位/拖动 UI 在 rev2 补齐（见上）；上游删掉的 MatrixTask `CONFIG_RETRY`/`CONFIG_LUCK`/`CONFIG_COCO` 三个旧常量在插件 `EndgameTab.py` 用本地回退键名接管（旧控件保留、任务侧不再消费），修插件页签 hideEvent 抛 AttributeError 导致停用插件异常。

## 3.0.6（2026-12-30，同步上游 coco-ww v4.0.11 → v4.0.15：自动矩阵 S3 适配 + 挑战场地防误点 + 世界流程首领副本重开；悬浮大地图不镜像）

- **上游同步**：工作区 `coco-ww` 由 `v4.0.11` 更新到 **v4.0.15**（`logs/update.log` 实测 12-30 22:59 替换 53 文件；`src/` 152 → **194** 个 py）。
- **悬浮大地图不镜像**（维护者 2026-12-30 明确：有更好更成熟的地图项目，不合并进插件）：上游 v4.0.12~v4.0.15 新增
  「其他 → 悬浮大地图」共 42 个文件（`mapoverlay/` 35 个 + `gui/MapExport/MapPanel/MapPreview/MapRoutePicture/MapTrails/MapWorkshop` 6 个 +
  只被 Map 页用的 `gui/Background.py`）——插件没有上游「其他」页签入口，**不镜像**，登记 `tools/sync_upstream.py` 的
  `NOT_MIRRORED`（24 → **66** 条）；`globals.py` 上游新增的 `create_map_overlay()` 同样不收（本插件 globals 为裁剪版，跳过该文件）。
- **采纳上游改动（7 个镜像文件）**：
  - **自动矩阵适配 S3**（上游 `5f45417`）：
    - `endgame/formation.py`：编队页三个圆头像改 `rank_circle` 认法（圆里露出的那块去整张头像上找，`TEAM_CIRCLE_*` 阈值，
      空位/认不准返回 UNKNOWN，不再借用深塔预览比法）；增幅回路页 S3 新增「通常回路 / 特殊回路」页签 `buff_tab`；
      角色卡金色箭头（本期共鸣者强化）`card_boosted` / `boost_arrow_score`；
    - `endgame/matrix_affixes.py`：S3 新词条（条件层 `_WHEN_LAYER_RE`「响应同奏时…获得一层…」、震谐·偏移合成条件）；
    - `endgame/matrix_model.py`：`card_boost()` 读「已获得强化」那行下面两行说明（技能原文不要）；
    - `task/MatrixTask.py`：角色列表页顺便点开带金箭头的卡读强化（`read_card_boosts` / `save_boosts`，读完点回原样）、
      增幅回路页按有无页签切 OCR 框与「确认」点、险境强袭页标题艺术字认不出时按右侧入口兜底 `on_hub`、
      编队圆圈不再只认角色列表里见过的人。
  - **挑战场地防误点 + 16:9 校验**（上游 `2816399`）：`task/TowerTask.py` 新增 `check_screen()`（画面非 16:9 不开打，
    三个本共用）、`in_arena()`（人在场地里看左上提示/倒计时）、`esc_world_confirm()`（场地里按 ESC 右边是「重新挑战」，
    不按、直接提示回大世界）；`task/WastesTask.py` 委托同款；保留本插件 GB 适配（v3.0.3 宏无怪兜底 `macro_enemy_idle`）。
  - **刷4C 世界流程首领副本内重开**（上游 `1b61c5c`）：`task/FarmEchoTask.py` 新增 `WORLD_RESTART_BOSSES`
    （`Fallacy of No Return` / `Fenrico` / `Nameless Explorer`）——副本里打完直接走 ESC 点「重新挑战」，不再走大世界传送/开图流程；
    保留本插件 GB 适配（`click_solo_challenge` 兼容方法，工坊旧队伍代码可能调用）。
- **宿主资源**：上游新增圆头像补图 `assets/char_heads/circles/Baizhi.png`（白芷整张头像角度和游戏圆头像不一致）→ 同步进
  OKWW-GB `working/assets/char_heads/circles/Baizhi.png`（头像 74 → 75 张，`git add -f`）。
- **测试**：新增 `tests/test_upstream_v4_0_15.py` 6 项（`WORLD_RESTART_BOSSES` 常量 / 副本内 ESC 重新挑战流程 / 三个世界流程
  首领大世界流程保持 / S3 `card_boost` / S3 `parse_affix` 词条 / `buff_tab` 页签）→ 插件 8 模块 **154 项**。
- **预检**（`tools/sync_upstream.py`，2026-12-30 工作区 `coco-ww` v4.0.15）：上游 194 / 镜像 142：**clean 107、adapted 21、
  已知不镜像 66、upstream-new 0、mirror-only 0**；adapted 21 与总账 §2 逐条吻合。
- 说明：S3 实机效果（圆头像认人 / 金箭头强化读数 / 页签版式）与副本内重开待群友实机日志验证。

## 3.0.5（2026-12-28，刷 4C 声骸：战斗中顺手拾取 + 按 F 后短等待）

- **背景**（群友 2026-12-28 反馈 + 日志实证）：刷副本 4C 声骸（梦魇·赫卡忒 / 梦魇·凯尔匹）时，BOSS 死亡后声骸掉得稍远，
  角色跑一半 BOSS 就刷新并重新进入战斗，漏捡声骸。日志实证：梦魇声骸击败后约 3.5–7 秒自动刷新下一个 BOSS
  （3.8「连续挑战模式」重新挑战直接刷怪不读条），击杀后再走位找声骸的窗口很短：原版 `walk_find_echo` 先向后试探 1 秒 +
  前进最多 3 秒，`pick_f` 按 F 后固定等 1 秒再轮询领奖弹窗 1.5 秒（声骸吸收没有领奖窗必等满）；日志 11 轮里 4 轮没捡到。
- **修复（桥接层 `coco_src/combat_tasks.py`，不动 `src_mirror`；走路顺序保持镜像原版）**：
  - **战斗中顺手拾取**（参考 WWA「边打边捡」思路）：覆写 `on_combat_check()`，战斗检查时每 0.5 秒顺手看一次屏幕有没有
    「吸收 / Absorb」F 文字提示（只认文字提示，不盲按 F；非识别语言跳过），有才按 F 吸走并计数
    （`incr_drop(True)`，日志 `farm echo picked during combat`）；没捡的声骸留在原地，下一场战斗靠近了自然吸走，不跟刷新窗口硬抢。
  - **按 F 后短等待**：`pick_f` / `pick_echo` 统一走 `_press_echo_f()`——`after_sleep` 1 秒→0.2 秒，领奖弹窗轮询 1.5 秒→0.4 秒
    （真弹窗仍按原逻辑 sleep 0.5 + ESC + 0.5）；单次按 F 后空等从约 2.5 秒降到 0.6 秒。
  - **不覆写 `walk_find_echo`**：恢复镜像原版「先后退试探 1 秒 → 再前进 3 秒」，方向覆盖不退化（上一版草稿「先向前」会漏掉正后方声骸，已撤回）。
- **测试**：`tests/test_combat_tasks.py` `EchoPickupSpeedTest` 重写为 13 项（原版后退优先 + 默认参数 / 战斗中有提示吸走 /
  无提示不按键 / 0.5s 节流 / 非识别语言跳过 / 领奖窗不计数 / `on_combat_check` 顺序 / 按 F 短等 / 弹窗处理 / 无 F 不按键 /
  handle_claim=False / pick_echo 短按）→ 24→**37 项**；插件 7 模块单测 135→**148 项全过**。
- 说明：实际游戏内效果待群友实机日志验证（关键字 `farm echo picked during combat`、`farm echo walk_find_echo`）。

## 3.0.4（2026-12-27，同步上游 coco-ww v2.0.10 → v4.0.11：按键框后台显示/层级 + 跑轴复盘间距 + 抽卡页不镜像）

- **上游同步**：工作区 `coco-ww` 由 `v2.0.10` 更新到 **v4.0.11**（`logs/update.log` 实测 12-27 02:10 替换 26 文件）；`src/` 143 → **152** 个 py；
  - 新增 9 个文件属上游新功能「其他 → 抽卡记录」（`gacha/__init__.py`、`gacha/icons.py`、`gacha/odds.py`、`gacha/records.py`、`gacha/source.py`、
    `gui/GachaForecast.py`、`gui/GachaManual.py`、`gui/GachaPanel.py`、`gui/OtherTab.py`）——本插件没有上游「其他」页签入口、
    镜像不包含上游 GUI 页签，**不镜像**（已登记 `tools/sync_upstream.py` 的 `NOT_MIRRORED`，共 15 → 24 条）；
  - `keybar/bar.py` 采纳上游新行为「**游戏在后台时悬浮按键框也显示**」：`on_screen()` 判断游戏未最小化、不在别的虚拟桌面，
    `layer()` 在游戏后台时把框排在「盖住游戏的窗口」下面、只比游戏高一层（游戏前台仍置顶）；`_place()` 改用窗口 `hwnd` + 层级判断，
    只移动不改层级时传 `SWP_NOZORDER`。需宿主 `device_manager.hwnd_window` 有 `.hwnd`（OKWW-GB 实测具备）；
  - `keybar/watch.py` 采纳上游移除 `_start()` 里提前用 `scene._in_team` 补记队伍栏的代码（上游改为只认 `in_team()` 包装后的三元组结果，
    自动战斗 `_in_team` 为 bool 时不再误当三元组），保留本插件报错文案「重启前不再显示」；
  - `recorder/RecorderTab.py` 采纳上游选项栏 `addSpacing(12)`（「显示按键框」与后一项间距）；
  - 本插件 `src_mirror` 其余适配（工坊三源/下载、endgame 性能、keybar 设置注册、v3.0.3 宏无怪兜底等）不受影响；上游引擎文件
    `CombatCheck` / `BaseCombatTask` / `BaseChar` / `TowerTask` / `WastesTask` / `AxisRecorder` 本次未改动；
  - `tests/test_keybar.py` 跟进上游：新增 `LayerTest` 3 项（后台时排在盖住游戏的窗口下面 / 游戏上面只有置顶窗 / 最小化判定）
    + `_in_team` 用例更新 → keybar 61 → **64**；插件单测 132 → **135 项**（7 模块全过）；
  - `tools/sync_upstream.py` 预检（2026-12-27 工作区 `coco-ww` v4.0.11）：上游 152 / 镜像 142：**clean 107、adapted 21、
    已知不镜像 24、upstream-new 0、mirror-only 0**；`NOT_MIRRORED` 增 9 条并注明原因。
- 说明：上游当前 `issues` 中 [#16](https://github.com/wk321425/coco-ww/issues/16)（Gemini 全仓审计，open/Backlog）仍列有
  `MacroKit.release_attack()` 漏抬左键、`Rebecca`/`Lucy` 裸 `except` 吞脱战异常、`click_liberation` 大招动画内缺 `break` 等未修项；
  上游没有针对「工坊队伍代码整圈 `skip_combat_check` 无收手检测」的兜底，本插件 v3.0.3 的「场上长时间没怪」框架兜底仍保留生效。

## 3.0.3（2026-12-26，发行包默认关闭「跑轴记录」+ 工坊宏「打完还攻击 / 打一半停手」框架兜底）

- **「跑轴记录」触发任务改为默认关闭**（维护者 2026-12-26 口径：发行包里这类开关默认行为一律是关的）：
  上游 `AxisRecorderTask.default_config['_enabled']` 原为 `True`，`src_mirror/src/recorder/AxisRecorder.py`
  改为 `False`（GB 适配）；需要时在任务页手动开启，记录功能/目录不变。随包另两个默认关开关
  （内置 `ok_cube_duel` 命运博弈自动对局、`ok_cloud_pointer_lock` 云鸣潮视角锁）维持关闭；
- **修复工坊轴打完还在攻击 / 打一半停一会儿再打**（群友反馈，框架兜底；不改各队轴代码）：
  工坊队伍代码 81 套里 80 套没有自己的「打完收手」检查（65 套整圈设 `task.skip_combat_check = True`），
  框架 `CombatCheck.do_check_in_combat` 见到 `_in_combat` 为真且队伍 HUD 在场就直接认「还在战斗」
  （`WWScene._in_combat` 缓存 / `char.skip_combat_check()`）——怪清完、换波间隙轴继续空挥；
  打本里换波/计时 OCR 抖动抛 `NotInCombatException` 又 `force_abyss_combat` 重新锁怪开打，
  表现成「打一半停下，等一会才打」。新增框架兜底（`CombatCheck.py` / `BaseCombatTask.py` /
  `BaseChar.py` / `TowerTask.py` / `WastesTask.py`）：
  - `CombatCheck.enemy_visible()`：只读当前帧看血条 / 首领标识 / 锁定框（`has_target` 模板，与找怪同口径，
    不切帧、不按键、不等待；读屏出错按「看得到」处理，宁可交给轴自己收手也不误停）；
  - `CombatCheck._tick_macro_enemy_guard()`：宏持有 `skip_combat_check` 或打本计时还在走时，
    最多 0.5 秒查一次；队伍 HUD 不在（演出/结算/过场）不计时，大招演出（`in_liberation`）跳过并清零计时；
    连续 5 秒看不到怪且队伍 HUD 在场 → 判定「场上长时间没怪」；
  - `_mark_macro_no_enemy_idle()` / `abort_macro_no_enemy()`：记日志「场上 X.Xs 看不到怪…宏收手」并清战斗状态；
    打本原有的 `_abyss_combat_active` / `_in_combat` 还原，让战斗循环继续等下一波 / 结算；
  - `BaseCombatTask`：打本（深塔/矩阵/海墟）收手后保持循环等下一波（`fight_over` 识别结算页；
    HUD 一直不回来最多等 8 秒交回任务）；`stop_after_fight()` 每次宏按键前先跑兜底，判定无怪就抛脱战；
    非打本（自动战斗 / 刷 4C）收手后直接按脱战结束这一轮；
  - `BaseChar.perform()`：宏处于「没怪收手」状态时跳过角色代码（只睡 0.2 秒），不空挥；怪/下一波回来
    由 guard 自动恢复并记日志「场上又看到怪了, 宏恢复」，重新进轴；
  - `TowerTask` / `WastesTask` `combat_loop`：宏因没怪收手后，即使计时 OCR 一时读不出来也保持等下一波/结算，
    不再重新开打空挥；
  - 新增 `tests/test_macro_enemy_guard.py` 24 项（敌对可见判定 4 / 兜底计时与收手·恢复·异常 11 /
    打本与非打本 idle 行为 7 / `BaseChar.perform` 跳过 1 / `AxisRecorderTask` 默认关闭 1）→
    插件单测 108 → **132 项**（7 个模块全过）；
  - 边界（未实机，待验证）：血条/锁定框同时被特效完全遮挡超过 5 秒会收手，下一帧再看到怪即恢复；
    纯自动战斗（非宏）不走本兜底。

## 3.0.2（2026-12-26，刷 4C「重新挑战」点击复核重试 + 跑轴复盘「删除本局…」）

- **修复刷 4C 声骸挂机中途停整夜**（群友反馈：挂 4 小时、477 场后任务面板报「重新挑战加载超时，已停止。」，
  游戏画面停在「提示 / 确认离开」弹窗）：coco 镜像 `do_run` 的副本内重开是「等按钮 → 点一次 →
  `wait_in_team_and_world(120)`」，点「重新挑战」被游戏吞掉（弹窗进场动画期/偶发丢点击）后就只剩 120 秒盲等，
  超时抛异常停任务——日志里这一轮此前 440 次点击全部正常，只有这一次 OCR 框 y 偏 16px；
- 桥接层 `coco_src/combat_tasks.py` 的 `FarmEchoTask.wait_click_feature` 拦截这次点按钮
  （`claim_cancel_button_hcenter_vcenter` 且 `relative_x=2`）：点后宽限 3 秒复核弹窗是否仍在，
  仍在就重新 `find_one` 取按钮框再点，最多共 3 次；弹窗消失（加载开始）或回到队伍/大世界即交回镜像流程；
  不改 `src_mirror`（镜像只跟上游）；
- 宿主 v4.0.1.14 同轮修宿主原生 `FarmEchoTask.restart_in_realm`（ESC 后等弹窗稳定 0.5s 再取框 +
  点后复核重试；老版本/插件停用时走它）；
- `tests/test_combat_tasks.py` +5（点击生效不重点 / 被吞重点且换新框 / 最多共 3 次 / 加载中不重点 /
  只在重新挑战点击时触发）→ 24 项。
- **跑轴复盘页「⋯」菜单新增「删除本局…」（群友/维护者反馈记录没地方删）**：上游边界面板只有「清空导出原图」
  （只清 F8 原图，不动记录），没有删除单局的入口。桥接层 `AxisRecorderTab.py` 继承镜像页并插入该菜单项，
  确认后调 `coco_src/run_cleanup.py` 的 `delete_run`：把当前这一局的 `.jsonl` + `.media` + `.media.idx` +
  `.game.json`（有则 `.video.json`）一起移到**回收站**（Windows `SHFileOperation` FOF_ALLOWUNDO，可还原）；
  只删当前一局、别的局不动；正在记录中的局不让删；导入的反馈包删掉最后一局时整个包文件夹一起移到回收站；
  只允许删当前记录目录下的合法局文件（其余路径拒绝）。不改 `src_mirror`。
- 新增 `tests/test_run_cleanup.py` 8 项（4 个伴随文件全带 / 只删这一局别的局与 prefs 保留 / 拒绝目录外与非局文件 /
  缺文件报错 / 导入包最后一局连包回收 / 导入包还有别的局只删该局 / 插件入口与回收站标志静态核对）。
- **修复首页关「悬浮按键框」后设置页「游戏」里仍显示开着**（维护者实机反馈：游戏内确实关了、重启后设置页才变）：
  首页卡片与设置页「游戏」读的是同一个 Basic Options 键，但宿主设置页的 `SwitchEditor` / `DropDownEditor` 只在建页时
  读一次 config，控件不感知别处改写。新增 `coco_src/keybar_settings.py`（`find_setting_widgets` / `sync_setting_widgets`）：
  首页 `_on_keybar_toggle` / `_on_keybar_place` 写完 Basic Options 后，把已建好的设置页里对应控件 `update_value()`
  并补发 `value_changed`（「按键框位置」子项显隐随之刷新）；设置页还没建过时直接跳过（首次创建按当前 config 渲染）；
  异常全吞掉不影响开关本身。新增 `tests/test_keybar_settings_sync.py` 5 项。

## 3.0.1（2026-12-26，设置页隐藏旧序号项 + 上游同步工具/宿主契约测试）

- **刷 4C 设置页不再出现「传送到第几个周常Boss / Boss挑战 / 特异梦魇」三个旧序号项**：
  coco-ww 已改为按 Boss 名字选（`migrate_teleport_index_to_name` 把旧序号一次性换算成名字；
  外文客户端名字不可用时仍按序号兜底）。宿主设置页会列出 `default_config` 全部键，桥接层
  `FarmEchoTask` 里把这三个键的 `config_type` 标 `{'hidden': True}`（`hide_legacy_serial_settings`）：
  **界面隐藏，键本身保留**，旧配置换算与外文兜底不受影响；不改 `src_mirror`；
- 新增 `tools/sync_upstream.py`：上游 coco-ww `src/` → `src_mirror/src/` 同步预检
  （clean / upstream-new / adapted / mirror-only，`--apply` 只写新增文件、`--show <rel>` 看差异；
  adapted 文件只报告不覆盖，人工三方合并）；
- 新增 `tests/test_host_contract.py`（宿主契约冒烟 5 项）：OKWW-GB 升级 ok-ww 后先跑，检查
  战斗提供者 API / TaskManager 钩子 / 插件开关/导入 API / ConfigForm hidden 支持 /
  ImportedTaskTab 无重复分组页签且分区按内容收紧不拉伸留白（主任务页维持原布局）；新增 `tests/test_sync_upstream.py` 5 项；
- `tests/test_combat_tasks.py` +2（隐藏标记 + 旧序号键仍保留给换算/外文兜底）；
- 文档：新增 `docs/上游同步与宿主适配.md`（三条更新线 SOP + 宿主契约面 + 发版闸门）。

## 3.0.0（2026-12-26，战斗统一由 COCO 引擎接管 + 刷4C「限时提前开放」兼容）

**自动战斗 / 刷4C 改由 coco 引擎任务接管**

- 新增 `coco_src/combat_tasks.py`：`AutoCombatTask` / `FarmEchoTask` 包装类（继承 coco 镜像任务，
  类名保持不变，`-t 任务名` 与任务页顺序和宿主一致），配置存独立的
  `configs/CocoAutoCombatTask.json` / `CocoFarmEchoTask.json`，首次创建时从宿主旧配置
  `AutoCombatTask.json` / `FarmEchoTask.json` 迁移类型兼容的键（旧文件不动、已有 coco 配置不覆盖）；
- 插件加载时向宿主注册**战斗提供者**（`ok.core.plugins.register_combat_provider`，通用契约，
  宿主不 import 插件）：宿主 `TaskManager` 把原生 `src.task.AutoCombatTask`(trigger) /
  `src.task.FarmEchoTask`(onetime) 原地换成这两个 coco 任务；插件停用/卸载自动还原原生任务；
  旧宿主没有该接口时静默跳过；
- `coco_src/__init__.py`：战斗层（角色/战斗任务/Boss 选择）缺模块时**明确报错**，不再静默回退宿主
  `src`（避免 coco 队伍宏跑在 ok-ww 角色上）；仅 `Labels`/`scene`/`task/WWOneTimeTask`/`task_icons`
  等基础设施允许宿主兜底；新增本地桥接目录 `_LOCAL`（`coco_src/combat_tasks.py`）；
- `HomeTab._task()` 改为严格解析 `coco_src.combat_tasks`，自动战斗/刷4C 卡片不再按类名回退宿主同名任务；
- `manifest.json` 注册 coco 自动战斗与刷4C任务。

**刷4C「限时提前开放」兼容（补回宿主 v4.0.1.11 已有、coco 镜像 v2.0.10 缺失的处理）**

- 点「直接挑战」后先弹的「提前到达目标位置可能影响剧情体验，是否确认前往？」现在会被识别并点确认
  （四项全中才点：取消按钮模板在 + OCR 读到完整提示文案 + 左侧仅一个「取消」+ 右侧仅一个「确认」）；
  修复前表现为：界面一直停在素材获取首领列表页，`team_start_challenge` 10 秒超时后报「传送到首领失败」；
- 讨伐强敌确认后可能**直接加载进副本**、跳过地图与编队界面：识别后不再点等级页/「开启挑战」；
- 素材获取列表还开着时不再用地图/队伍界面特征误判（`boss_proceed` 阈值 0.9 挡住）；
- 只改桥接层，**不改 `src_mirror` 镜像**（镜像仍只跟上游 coco-ww）；其它传送模式（梦魇祓除等）走上游原逻辑。

**测试**：`tests/test_combat_tasks.py` 17 项（包装类/配置迁移/finder 回退/provider 注册 + 新增 11 项
提前开放处理：剧情确认、直达副本、列表页不误判、地图入口、周本、其它模式回退、标志位复位、弹窗识别四项）。

## 2.8.0（2026-12-25，悬浮按键框设置补进宿主设置页「游戏」）

- **补上设置页入口（对齐原版 coco-ww）**：插件加载时（`TaskManager` 初始化、主窗口/设置页构建前）
  由 `coco_src.register_keybar_basic_settings()` 把 `悬浮按键框` 开关与 `按键框位置` 下拉注册进宿主
  `Basic Options`（`add_settings` 同上游：分组 `Game`、说明「战斗时在游戏画面上显示当前角色这一段按哪些键」、
  `sub_configs: {True: [按键框位置]}` 打开才显示位置、位置选项 上方/下方）；存宿主
  `configs/Basic Options.json`（不再存插件 `configs/HomeTab.json`）；
- 首页「自动战斗」卡片上的「悬浮按键框」开关与「按键框位置」按钮改为读写同一份 Basic Options 配置，
  与设置页同源；`_PluginKeyBarConfig` 读取 Basic Options；
- 升级迁移：首次加载时把旧 `HomeTab.json` 里的 `Keybar Show`/`Keybar Place` 一次性迁移到 Basic Options
  （旧键由新默认配置自动丢弃）；之后 `HomeTab.json` 只剩背景图与自动打本页签状态；
- 宿主兼容：不修改宿主 `config.py`，仅运行时在宿主已创建的 Basic Options 配置对象上补键；插件停用/未加载时
  不注册；
- 测试：`tests/test_keybar.py` 新增 3 项（注册默认值/分组/下拉选项与 `sub_configs`、幂等且保留用户值、
  无宿主 Basic Options 时安全返回）；隔离宿主 E2E 断言改为校验 Basic Options 落盘与设置项元数据。

## 2.7.0（2026-12-25，工坊三源联动对齐 + 自动打本切换提速）

**工坊三源并集与下载兜底（`src_mirror/src/char/Workshop.py` 重写）**

- 工坊索引改为三源并发并集：主源 `wk321425/coco-ww-char-code` + `derek3411888/ok-ww-char-code` +
  `yamadafz/ok-ww-char-code`；按 `(slug, 文件名)` 合并、主源优先，单源失败不影响其余，全部失败退回过期缓存；
  实测并集 97 条（原单源 80 条，补回 yamada 独有 16 条、derek 独有 1 条），与工坊插件页看到的一致；
- 每个索引/队伍/文件请求都展开成「原始 GitHub + ghfast.top/gh-proxy.com 加速 + jsDelivr」并发抢答，
  域名白名单校验（`cfokwwchar.ok-script.com`/`raw.githubusercontent.com`/`ghfast.top`/`gh-proxy.com`/`cdn.jsdelivr.net`）；
- 下载地址兼容与修复：`okwwcharcode.ok-script.com` 旧地址自动改写到主源 raw；索引 `rawUrl` 指向已下线的
  `ok-oldking/ok-ww-char-code` 时按 `LIVE_REPOS` 换成在线社区快照仓库（derek/yamada）重试；
  候选还包括 `downloadUrl` 与主源 `codes/<文件名>` 兜底，失败时错误信息列出各地址失败原因；
- 新增本地磁盘缓存（`cache/char/workshop_net/`，TTL 12 小时，过期缓存可作短暂回退），
  索引/队伍详情/下载文件分层缓存，缓存命中毫秒级；`refresh_workshop_codes` 走 `force=True` 强制刷新；
- 保持旧接口兼容（`fetch_workshop_file`、`parse_workshop_index`、`workshop_entries`、
  `workshop_code_members`、`team_workshop_members` 等签名/返回不变）。

**「刷新工坊索引」「下载要用的轴」与自动打本联动（`endgame/axis_catalog.py`、`endgame/team_code.py`、`EndgameTab.py`）**

- `team_code.download_workshop_entries(entries, workers=2)`：先并发下载（默认 2 线程，避免代理/网络
  拥塞下超时），再按原顺序串行写入存档库（同队伍多版本写 `state.json` 必须串行）；
  拆出 `apply_workshop_archive` 复用，`ensure_local_copy` 保留兼容；
- EndgameTab「下载要用的轴」改用上面的并发下载；完成（或「刷新工坊索引」完成）后清空方案缓存、
  更新目录 stamp；
- 新增 `axis_catalog.local_catalog_stamp()`：工坊缓存戳 + `configs/custom_teams`、`custom_team_variants`
  两层目录 `(name, mtime_ns, is_dir)` 摘要；`EndgameTab.showEvent` 发现 stamp 变化（工坊角色代码页
  导入/删除队伍、下载轴进存档库、刷新索引、其他进程更新缓存）就在后台静默 `_load_catalog(quiet=True)`
  重读目录并重算，回到「自动打本」页签即可看到新队伍/新轴，无需重启或手动刷新。

**自动打本页签切换卡顿与方案计算优化（`endgame/planner.py`、`tower_buffs.py`、`wastes_tokens.py`、`characters.py`、`EndgameTab.py`）**

- 方案计算提速：`member_profile` 加 `lru_cache`；`best_packing` 的 `bound`/`search` 与 `_fits/_spend`
  对固定三成员队伍做内联快速路径（保持分支定界逻辑不变）；`floor_gain`/`token_gain` 加 `lru_cache`，
  `preference` 缓存 tuple 版本；`team_modes` 跳过非双形态角色；
  实测（离屏同环境）矩阵方案 0.73~0.83s → 0.26s、海墟 0.77s → 0.19s；
- 方案结果 LRU 缓存（`_plan_cache`，最多 16 条，键 = 玩法 + 选项 + 角色库 JSON + 目录 id）；
  `has_picks` 有手动选择时按清除选择后的选项缓存自动建议；`_show_plan` 同一方案对象去重；
- 配队/增益下拉性能：`PickCombo` 直接继承 `QComboBox`（不再触发每次构造宿主 `ComboBox` 的
  弹层/主题重建）；新增 `LazyCombo`，增益/轴下拉首次打开弹层时才建 `QListView`/主题；
  整表重建期间 `setUpdatesEnabled(False)`；
  实测切页签 0.72~0.83s → 0.05~0.27s（命中缓存 0.05~0.09s）。

## 2.6.1（2026-12-24，OKWW-GB 宿主交互修正 + 改动总账）

- **修复自动战斗卡片/刷 4C 页签在 OKWW-GB 上不显示**：`HomeTab._task()` 原来只用 `get_task_by_class`
  匹配类对象；宿主任务以 `src.task.AutoCombatTask` / `src.task.FarmEchoTask` 注册，镜像/兜底导入的
  `coco_src.task.*` 类模块名不同导致匹配失败 → 卡片被 `setVisible(False)` 隐藏（连带 keybar 开关看不到）。
  现在按类对象取不到时按类名回退（`get_task_by_class_name` + 任务列表类名），自动战斗卡片/刷 4C 恢复正常；
- **去掉首页重复的「启动 F9」与状态胶囊**：OKWW-GB 主窗口顶部始终有全局运行栏（连接状态 + 启动鸣潮 F9），
  首页自带按钮调用的也是同一个 `run_bar.toggle_executor`（无逻辑冲突，纯重复 UI）；检测到宿主运行栏时
  隐藏首页 `run_button` 与 `status_chip`；
- 新增 `docs/适配改动总账.md`：完整记录插件相对原版 coco-ww v2.0.10 的全部适配改动（命名空间/角色/战斗/
  录制/keybar/UI/资源/测试）；README 加链接；`docs/keybar适配说明.md`、`docs/上游v2.0.10合并说明.md` 同步。

## 2.6.0（2026-12-24，悬浮按键框 keybar 移植 + 首页开关/位置）

- **移植上游 coco-ww v2.0.10 的「悬浮按键框」**：`src_mirror/src/keybar/`（`__init__`/`bar`/`flow`/`row`/`watch`
  共 5 文件，导入按插件规则改写为 `coco_src`），打本/自动战斗/手打时在游戏画面显示当前场上角色这一段
  按了哪些键、长按几秒、接下来按什么；窗口点得穿、不抢焦点，只在游戏窗口前台时显示；键位显示来自
  实际发出的输入 + 游戏日志（不挑队伍代码写法），历史轨迹存 `cache/keybar/`；
- **钩子只挂插件自己的 coco 引擎**：`watch.py` 挂 `coco_src.combat.CombatCheck`、`coco_src.task.BaseWWTask`、
  `coco_src.recorder.recorder` 的输入方法与 `user32.SendInput`；宿主自带自动战斗/刷 4C 不显示（与跑轴记录
  范围一致）。与 `AxisRecorder` 共存（上游同为 recorder 补丁族）；
- **首页开关/位置（存插件自己的 `configs/HomeTab.json`，不动宿主 Basic Options）**：
  `HomeTab` 自动战斗卡片新增「悬浮按键框」开关（`Keybar Show`，默认关）与「按键框位置：上方/下方」
  按钮（`Keybar Place`，默认上方，开关打开后才显示）；开关/位置即时生效（KeyBar 每次读取插件配置）；
- **生命周期**：`HomeTab.showEvent` 首次创建 `KeyBar`（`coco_src.keybar.bar.KeyBar`），
  `HomeTab.dispose()`（插件停用/卸载、应用退出时由宿主控制器调用）释放窗口并卸载 watch 钩子；
  异常只记日志，不影响主页；
- **测试**：移植上游 `tests/test_keybar.py`（58 项，flow/watch/bar/row 全过，运行需宿主内嵌 python +
  `QT_QPA_PLATFORM=offscreen`，PYTHONPATH 含内置插件目录与宿主 working）；隔离宿主 E2E 增加 keybar 断言
  （创建/配置读写/停用释放/重启启用重建）。

## 2.5.1（2026-12-24，注释修正）

- 镜像 `src_mirror/src/task/BossBook.py` 两处注释按游戏真实机制更正：「限时提前开放」会把
  新/复刻角色材料首领从原地区置顶到最前（同一时刻只出现一处），解锁传送点或卡池结束后
  移回原地区默认顺序（原注释误写为"主线没推完也能提前打/地区里重复出现"）；
- 仅注释，无行为变化；同步 OKWW-GB 内置副本。

## 2.5.0（2026-12-24，适配 OKWW-GB：两插件交互修复 + 跑轴记录 + 矩阵 UI + 角色同步）

**两插件（ok_coco_battle / ok-team-workshop-GB）与宿主交互修复**

- **队伍代码加载修复**：插件镜像的 `CustomCharLoader` 加载 `configs/custom_teams` 队伍代码时
  把 `from src.` / `import src` 按行改写为 `coco_src`（源码与行号不变）；此前队伍代码继承
  宿主 `src.char.BaseChar`，过不了 `coco_src.char.BaseChar` 继承校验，**所有导入型队伍代码
  在插件里都会加载失败并回退内置代码**；
- **镜像补齐 16 个角色文件**（Aalto/Augusta/Brant/Chisa/Chixia/Hsin/JingRan/Lingyang/Linnai/
  Lumi/Lupa/Mornye/Phoebe/Phrolova/Suoming/Yangyang，来自 v2.0.10 并改写命名空间）：
  此前缺的这些角色走宿主兜底，`coco_src.char.CharFactory` 里混入宿主 BaseChar 子类；
  补齐后 59 个角色类全部继承 coco BaseChar，`Hsin`/`Suoming`/`Phoebe` 等队伍代码子类化正常；
- **内置代码命名空间统一**：`read_builtin_char_code`/`_normalize_code`/`code_digest` 统一把
  `coco_src` 导入还原成 `src` 再比较/摘要/写出；`builtin_code_history.json` 追加宿主 OKWW-GB
  自带内置角色代码摘要（8 个差异文件），工坊在 OKWW-GB 新建/切内置的队伍在 coco 侧正确
  识别为内置副本；导出/写出的队伍代码保持原版 `src` 写法，工坊、宿主、原版 coco-ww 互通；
- 工坊 vendor loader 切代码模式时清理过期 `builtin_copies`（见 ok-team-workshop-GB v1.2.6）；
- `HomeTab`「队伍代码」按钮：仍按 `CharacterCodeTab` 找页面（工坊插件页面类名一致），
  增加 `WorkshopTab`/页面标题兜底与未启用工坊时的明确提示。

**跑轴自动记录（AxisRecorderTask）**

- manifest `tasks` 注册 `["coco_src.recorder.AxisRecorder", "AxisRecorderTask"]`（宿主 loader
  识别为 TriggerTask）；默认开启（上游一致），设置项在「触发任务」页；记录存 `logs/axis_runs`；
- 镜像内 6 个 PATCH_POINTS 全部命中；宿主生产布局下实例安装/卸载 recorder 通过
  （`_axis_recorder` 挂上/摘下正常、无 failed_reason）；只 patch `coco_src` 引擎，
  **范围= coco 打本（深塔/矩阵/海墟）+ 手打模式；宿主自带自动战斗/刷 4C 不记录**（按批准方案 A）。

**矩阵「全自动分析」UI 补齐**

- 插件 `EndgameTab` 按上游补「总分到」「每队最多重打 N 次」「估计多拿 X 分也重打」
  「椰果轴凹 N 次」四个控件，沿用 `MatrixTask.CONFIG_TARGET/RETRY/LUCK/COCO` 键与默认值；
  重打那一行仅在矩阵全自动分析下显示。

**角色同步（v2.0.10 落后补齐）**

- 镜像 `char/Anna.py`（上游 164 行完整版：主C/辅助双打法、欲壑/赤月魅影/月蚀）与
  `char/YangYangSp.py`（声骸按到进冷却为止）；Anna 的 `anna_ember/anna_moon/anna_scythe`
  标签与 3 张模板以插件 `assets/templates/`（FeatureSet 命名空间 `ok_coco_battle/`）提供，
  `Anna.py` 使用对应命名空间特征名；宿主 `Labels` 无需改动；
- 全部 5 个现有导入型队伍（Aemeath/Linnai/Mornye、Danjin/Rover/ShoreKeeper、Hiyuki/Lucilla/
  Suisui、Hsin/ShoreKeeper/Suoming、Phoebe/Verina/Zani）在宿主生产布局下逐成员加载通过。

## 2.4.0（2026-12-24，同步上游 coco-ww v2.0.6→v2.0.10 + 适配 OKWW-GB v4.0.1）

同步上游 coco-ww v2.0.8~v2.0.10 的引擎能力（20 个上游提交，镜像更新 29 个文件 + 新增
`src_mirror/src/char/builtin_code_history.json`；`globals.py` 保留群友 onnx 回退不改）：

- 角色：新增安娜（`char/Anna.py` 经宿主兜底加载宿主 Anna；CharFactory/endgame 登记安娜）；
  Hiyuki/Lucilla/Qingxiao/Suisui 大幅更新（穗穗声骸、归刃/识人等）；CustomCharLoader
  同步内置代码历史（`builtin_code_history.json`，认旧内置副本）；群友改动（globals onnx
  优先回退、OnnxYolo8Detect DirectML 兼容、103 个宿主持有文件）全部保留；
- 战斗/识别：CharFactory 防切人灰头像误认（DOUBT_SCORE）；BaseCombatTask 挂
  `_drop_doubted_chars`；AxisWatch 前台 F 判定；MacroKit/BaseWWTask 书本扫描改点滚动条；
- 打本：Tower/Matrix/Wastes/planner/endgame 系列同步 v2.0.10 增量（深塔/矩阵模型、
  海墟信物/模型、队伍代码、矩阵卡等）；
- 刷 4C（镜像内）：FarmEchoTask 上游改按 Boss 名字选（BossBook），并保留插件自有
  `click_solo_challenge` 兼容工坊旧队伍代码；修复「排在列表后面的 Boss 找不到」；
- 群友初版补丁复核（`docs/群友改动记录.md`）：上游 v2.0.10 已修/重写的采用上游
  （Onnx float32 预处理、BaseCombatTask/BaseWWTask/WastesTask 重写）；上游仍未修的
  CombatCheck/FKeyStart 锁定等待与 Onnx DirectML 两行保留最小补丁；
- 宿主适配/冲突排查：插件 manifest 仍只注册深塔/矩阵/海墟 3 个任务；宿主自带
  自动战斗/刷 4C 任务不被插件覆盖、插件 HomeTab 的对应页签在宿主环境自动隐藏
  （不重复注册同名任务）；OKWW-GB v4.0.1 宿主下 15 个引擎模块 + 4 个页签导入冒烟全过。

## 2.3.0（2026-12-21，同步上游 coco-ww v2.0.6，维护者指示）

同步上游 coco-ww v2.0.4→v2.0.6（全部集中在冥歌海墟）：

- 8 个引擎文件更新（镜像=旧上游零插件适配，直接取新版并改写 `coco_src.*`）：
  endgame/planner、settings、wastes_run、wastes_tokens；task/MatrixTask、TowerTask；
- 2 个新引擎模块：endgame/wastes_model.py（怪物/信物建模）、task/arena_common.py
  （共享走位/重试/F 核验/倒下看护）；
- **WastesTask.py 取上游整版**：上游 v2.0.6 已原生实现并实机验证（12-21 无尽湍渊 4/4 全过）
  走漩涡换下半、场内没打成 esc「返回海墟」重打（最多 3 次）、按 F 核验、结算页防误记——
  镜像 12-12 自研的 walk_to_challenge/锁敌绕圈/结算按钮坐标逻辑**退役删除**（见 docs/），
  含可选 YOLO 开战点模型（assets/wastes_model/wastes.onnx）支持一并移除；
- CustomCharLoader.py：补回 2026-12-21 宿主加密形态补丁（read_builtin_char_code 容器回退），
  修复镜像与 OKWW 内置副本不一致（§13b「逐文件一致」）；
- 验证：9 文件反向改写与上游逐字节一致；生产布局运行时冒烟（镜像优先/宿主兜底、
  9 模块导入、WastesTask MRO=StartCheck/FallenWatch mixin）全过。

## 2.2.0（追溯记录，2026-12-20 提交 91ca5c5）

同步上游 coco-ww v2.0.4 引擎（三方合并，基线锁定）：base-lock、结算页自动停、镜像新增
matrix_affixes/matrix_cards/wastes_tokens 等模块。

## 2.1.0（待审核，未发布）

同步上游 coco-ww v2.0.3 的引擎能力（只补缺口、不覆盖：镜像 12-12 实机改进全部保留）：

- 新增 4 个引擎模块 + 1 个数据文件（自上游 v2.0.3 原样引入，导入已改写 `coco_src.*`）：
  `endgame/matrix_model.py`（矩阵战斗模拟，1148 行）、`endgame/matrix_cards.py`（增幅回路卡识别）、
  `endgame/damage_profile.py`（队伍伤害画像）、`recorder/gamelog.py`（跑轴游戏日志）、
  `endgame/axis_overrides.json`（轴文件名手工校正表）。
- 17 个引擎文件合入上游 v2.0.3 增量（三方合并，基线 = 上游 v2.0.2 快照）：
  矩阵部分模型重排（MatrixTask/matrix_run/planner/settings）、深塔按 plan_tower 重排（TowerTask/tower_run）、
  海墟两种打法（按配队表/全自动分析，WastesTask/settings）、MacroKit 结算界面判断、
  team_code 启动轴门（`note_program_f_press(pressed=)`，持宏队伍「F 之后等待」语义对齐手动）、
  recorder/gamelog 挂钩（recorder/runs/feedback/AxisRecorder/RecorderTab）、TeamDetails 场景扩展。
- WastesTask 冲突人工裁决：保留镜像状态机（walk_to_challenge/锁敌/结算确认按钮/try-finally），
  仅移植上游「F 之后等待」两处调用语义（`pressed=walked` / `pressed=False`）。
- 未引入：上游 gui/*（插件页签为独立实现）；宿主独有角色文件继续走 coco_src 宿主兜底。
- **「自动打本」页新增「打法」下拉（EndgameTab.py）**：按配队表 / 全自动分析，每个本各存各的
  （`mode_options[玩法]['style']`，与引擎 `settings.mode_style` 同一份存取）；改打法即重排配队表
  （全自动分析时配队表显示程序要怎么排）；开始按钮的悬停说明随打法换。两个开关、打法与玩法页签
  的联动照上游 EndgameTab 同款模式（blockSignals 防循环触发）。
- 验证：compileall 全绿；全插件 368 条 import AST 符号核对通过；上游增量逐行落入核对通过；
  宿主 python + 生产同款布局（目录联接宿主 src）导入冒烟测试 19/19 通过。
  实机打本流程待维护者实测。

## 2.0.0

- 适配 OKWW-GB v3.8.30.21 宿主架构（v1.1.0 在该宿主上插件任务必然加载失败，两个根因均已修复）：
  - 修复 `EndgameTab.py` 续行符后跟空行导致的 `SyntaxError`；
  - 原 `coco_finder.py` 的 meta_path 开关先天失效——宿主启动时 `src.*` 已缓存进
    `sys.modules`，开关永远拦截不到。改为 **coco_src 私有命名空间**：
    插件代码统一走 `import coco_src.*`（自带镜像优先、宿主原版兜底），
    350 处导入机械改写，宿主文件零改动；
  - manifest 任务与页签指向同一类对象（宿主按 `(module, qualname)` 匹配，
    两者必须一致才能挂上任务）。
- 移除 1.1.0 的 `settings.json` / `coco_enabled` 开关设计；
  插件启停统一走 OKWW-GB 插件管理页的「启用/停用」按钮（即时生效，不删文件）。
- `coco_finder.py` 为 1.x 遗留存档，2.0 起不再使用，保留仅供参考。
- 数据包（角色头像 + 队伍数据）`coco_data_1.0.0.zip` 随
  [OKWW-GB v3.8.30.20 Release](https://github.com/Moore-king/OKWW-GB/releases/tag/v3.8.30.20) 分发。

## 1.1.0

- 纯插件架构：不改动宿主任何文件，删除目录即完全还原
- 战斗引擎由 coco_finder.py 运行时切换，settings.json 的 coco_enabled 控制启用
- 提供深塔 / 矩阵 / 海墟三套打本任务
- 四个页签：首页、详细面板、自动打本、跑轴复盘
