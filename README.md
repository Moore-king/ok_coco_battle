# ok_coco_battle — COCO 战斗引擎桥接插件

把 [coco-ww](https://github.com/wk321425/coco-ww) 的战斗引擎与打本体系以**插件**形式接入 OKWW-GB：
自动战斗 / 刷 4C 声骸 / 深塔 / 矩阵 / 海墟统一走 coco 战斗引擎；插件自身不改宿主文件，
宿主侧适配以 `OKWW-GB/tools/host_patches` 登记（19 条）并随其升级自动重打。

**准则：不动原版 ok-ww 任何文件。** 插件代码全部走 `coco_src.*` 私有命名空间
（自带镜像优先、宿主原版兜底），宿主对插件的启停通过插件管理页控制，
删除本插件目录即完全还原 ok 原版。

## 项目来源与维护

- **上游原版**：[wk321425/coco-ww](https://github.com/wk321425/coco-ww)（本插件镜像基线 **v4.0.11**，2026-12-27 同步；上一基线 v2.0.10。
  战斗引擎与打本逻辑只跟随它更新；上游仓库另含独立整合版 coco-ww）
- 相对原版 coco-ww 做了哪些适配改动：见 [docs/适配改动总账.md](docs/适配改动总账.md)
- 三条更新线（ok-ww→OKWW-GB、coco-ww→本插件、本插件适配宿主）SOP 与宿主契约面：见 [docs/上游同步与宿主适配.md](docs/上游同步与宿主适配.md)

- 本项目接替群友 [xiancil/ok_coco_battle](https://github.com/xiancil/ok_coco_battle)
  （v1.1.0）继续维护更新；2.0.0 起适配 OKWW-GB v3.8.30.21+ 宿主架构，
  上游 1.1.0 的 settings.json 开关设计已废弃；
- **持续适配 OKWW-GB 更新**：随 OKWW-GB 宿主版本演进一步步适配（含内置副本同步；当前适配 OKWW-GB v4.0.2.03），
  是 coco 战斗 / 打本能力在 OKWW-GB 上的长期维护形态；原独立整合包 coco-ww-GB
  已于 2026-12-24 停更，相关功能请使用本插件；
- **v3.0.0 起自动战斗 / 刷 4C 声骸也由本插件的 COCO 引擎任务接管**（宿主原生同名任务让位，
  插件停用自动还原）；任务名称、入口位置与原有配置保持不变；v3.0.1 起刷 4C 设置页隐藏 3 个旧序号项
  （按 Boss 名字选，旧配置自动换算/外文兜底保留），新增 `tools/sync_upstream.py` 上游镜像同步预检；
  v3.0.2 起「重新挑战」点击被游戏吞掉时自动复核弹窗并重新取框再点（最多 3 次），不再盲等 120 秒后停整夜任务；
  跑轴复盘「⋯」菜单新增「删除本局…」（连同整局画面/游戏日志移到回收站，带确认，只删当前一局）；
  首页「悬浮按键框」开关/位置改动后，设置页「游戏」里同一项即时同步刷新，不再等重启；
  v3.0.3 起「跑轴记录」默认关闭（需要时任务页手动开启），并给工坊宏加「场上长时间没怪」兜底：
  打完/换波没怪时不再空挥，深塔/矩阵/海墟保持等下一波或结算，怪回来自动继续。
  v3.0.4 起同步上游 coco-ww v4.0.11：悬浮按键框在游戏后台时也显示（排在盖住游戏的窗口下面、只比游戏高一层），
  跑轴复盘选项栏间距跟进上游；上游新增的「抽卡记录」页不属本插件范围（不镜像）。
  v3.0.5 起刷 4C 声骸拾取：梦魇声骸击败后约 3.5–7 秒自动刷新下一个 BOSS，击杀后走位找声骸窗口很短；
  改为战斗中每 0.5 秒顺手看屏幕有没有「吸收」F 提示、有就按 F 吸走（没捡的留到下一场战斗靠近时吸），
  按 F 后等待由 1 秒 + 1.5 秒轮询压到 0.2 秒 + 0.4 秒确认；走路顺序保持原版「先后退 1 秒再前进 3 秒」。
- 插件化改造方法（纯插件架构、命名空间隔离、用户数据与代码分离、
  合规打包与发布）参考 [okwwgb-plugin-guide 插件开发手册](https://github.com/Moore-king/okwwgb-plugin-guide)。

## 结构

```
ok_coco_battle/
├── manifest.json          # 插件清单（自动战斗/刷4C + 3 个打本任务 + 触发任务「跑轴记录」+ 4 个页签）
├── coco_src/__init__.py   # 私有命名空间入口（别名包 finder：镜像优先 + 桥接层 + 基础设施宿主兜底）
├── coco_src/combat_tasks.py # 自动战斗/刷4C 包装类（独立配置 + 「限时提前开放」兼容 + 重新挑战点击复核重试 + 战斗中顺手拾取声骸）
├── coco_src/run_cleanup.py # 跑轴记录删除（一局 4~5 个文件移到回收站；导入包空了一并回收）
├── coco_src/keybar_settings.py # 首页悬浮按键框开关/位置 → 宿主设置页同类控件即时同步
├── src_mirror/src/        # coco 战斗引擎镜像（含 keybar 悬浮按键框、角色文件已补齐）
├── HomeTab.py             # 首页
├── DashboardTab.py        # 详细面板
├── EndgameTab.py          # 自动打本（深塔/矩阵/海墟）
├── AxisRecorderTab.py     # 跑轴复盘入口（桥接层扩展「⋯ → 删除本局…」）
├── coco_finder.py         # （遗留存档，2.0 起停用，保留仅供参考）
├── docs/上游同步与宿主适配.md # 上游同步/宿主契约/发版闸门
├── tools/sync_upstream.py # coco-ww src → src_mirror 同步预检（tools/ 不进插件包）
└── README.md
```

## 安装

1. 把 Release 附件 `ok_coco_battle-<版本>.zip` 解压出的 `ok_coco_battle` 文件夹
   放进 `OKWW-GB\ok-ww\data\apps\ok-ww\working\ok_import\`；
2. 装数据包 `coco_data_1.0.0.zip`
   （[OKWW-GB v3.8.30.20 Release](https://github.com/Moore-king/OKWW-GB/releases/tag/v3.8.30.20)
   附件）：解压后把 `configs\` 与 `assets\` 按同样结构复制进
   `OKWW-GB\ok-ww\data\apps\ok-ww\working\`（configs = 队伍数据，
   assets = 角色头像；两处都是用户数据区，软件内更新不会删除它们）；
3. 重启 OKWW-GB，侧栏出现「COCO 战斗与打本」相关页签即成功。

## 启停

2.0 起不再有 settings.json 开关。插件在 OKWW-GB 的
「插件管理」页统一启停：每张插件卡片带「启用/停用」按钮，
即时生效、无需重启、不删文件。

## 队伍数据

队伍代码与角色头像属于数据（非代码），安装时放入
`working\configs\custom_teams*` 与 `working\assets\char_heads\`
（用户数据区，软件内更新不会删除）。

## 依赖说明

页签内的打本编排（`src/endgame/*`）、跑轴记录/复盘（`src/recorder/*`）、全部角色
（`src/char/*`）以插件镜像形式提供；其余宿主基础设施模块（`Labels`/`WWScene`/
`WWOneTimeTask` 等）由 coco_src finder 回落宿主原版。

- **跑轴记录**：manifest 已注册触发任务 `coco_src.recorder.AxisRecorder`（「跑轴记录」），
  **默认关闭**（发行包口径，需要时在任务页手动开启），记录 coco 打本战斗与手打模式到 `logs/axis_runs`，在「跑轴复盘」页查看；
  覆盖范围只 patch `coco_src` 引擎（宿主自带自动战斗/刷 4C 不记录，避免改动宿主战斗类）。
  帧/局数保留可在「触发任务」里按设置调整。
- **队伍代码**：与 ok-team-workshop-GB 共用 `configs/custom_teams*`；加载队伍代码时把
  `from src.` 改写为 `from coco_src.`，比较/导出内置代码时统一还原成 `src` 写法，
  保证工坊/宿主/原版 coco-ww 的导入型队伍代码与导出文件互通。
- **与工坊交互**：首页「队伍代码」按钮会跳到 ok-team-workshop-GB 提供的页面；
  未启用工坊插件时给出提示。自动打本的「刷新工坊索引」「下载要用的轴」与工坊页一致走三源并集
  （主源 + derek3411888 + yamadafz，并发 + 加速镜像 + 本地缓存）；在工坊页导入/删除队伍或下载轴后，
  回到「自动打本」页签会自动识别新内容并重算。
- **悬浮按键框（keybar）**：移植上游 coco-ww 的按键提示窗，打的时候在游戏画面显示当前角色这一段
  按了哪些键、长按几秒、接下来按什么（窗口点得穿、不抢焦点）。开关在首页「自动战斗」卡片底部
  「悬浮按键框」（默认关），打开后可切换位置（上方/下方）；同一套开关也在宿主「设置 → 游戏」里
  （`悬浮按键框` / `按键框位置`，存 `configs/Basic Options.json`），
  不动宿主设置。只监听 coco 打本/自动战斗/手打的输入（宿主自带自动战斗/刷 4C 不显示），
  与「跑轴记录」可同时开。历史轨迹缓存存 `cache/keybar/`。
