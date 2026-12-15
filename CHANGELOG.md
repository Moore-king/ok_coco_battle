# CHANGELOG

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
