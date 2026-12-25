# 悬浮按键框（keybar）适配说明（插件 v2.6.0 移植；v2.8.0 补宿主设置页入口，2026-12-25）

- 来源：原版 coco-ww v2.0.10 `src/keybar/`（`__init__`/`bar`/`flow`/`row`/`watch` 共 5 文件）与
  `tests/test_keybar.py`（908 行）。逐文件拷贝进 `src_mirror/src/keybar/`，只做命名空间改写：
  `from src.*` → `from coco_src.*`（bar.py 的 gamelog、row.py 的 endgame.characters、watch.py 的 recorder/
  CombatCheck/BaseWWTask），并把报错文案里“重启 coco-ww”改为“重启”；其余逻辑保持上游原样。
- 宿主接入（`HomeTab.py`）：
  - v2.6.1：`HomeTab._task()` 增加按类名回退（宿主任务 `src.task.AutoCombatTask/FarmEchoTask` 与
    coco_src 类对象模块名不同，否则自动战斗卡片整张隐藏→keybar 开关也看不到）；检测到宿主有全局运行栏时
    隐藏首页自带的 `status_chip` 与 `run_button`（与宿主右上角启动按钮重复，调用同一 `run_bar.toggle_executor`）。
  - 配置（v2.8.0 起）：`悬浮按键框`（默认 False）、`按键框位置`（默认 '上方'）注册进宿主
    `Basic Options`（`coco_src.register_keybar_basic_settings()` 在插件加载时调用上游 `add_settings`，
    分组 `Game`、`sub_configs` 打开开关才显示位置、下拉 上方/下方；存 `configs/Basic Options.json`）；
    首页 `ToggleRow`/`按键框位置` 按钮与设置页同源读写这两个键；`_PluginKeyBarConfig` 直接读 Basic Options。
    旧版 `Keybar Show`/`Keybar Place`（`configs/HomeTab.json`，v2.6.0~2.7.0）首次加载一次性迁移后不再使用。
    `add_settings` 只改运行期已创建的宿主 Basic Options 对象，不改宿主 `config.py` 文件。
  - 位置：自动战斗卡片底部新增 `ToggleRow(40, label='悬浮按键框')` 与「按键框位置：上方/下方」按钮
    （开关打开才显示）。
  - 生命周期：`HomeTab.showEvent` → `_ensure_key_bar()` 创建 `coco_src.keybar.bar.KeyBar`，
    并把 `HomeTab.dispose` 接到 `QApplication.aboutToQuit`；插件停用/卸载时宿主控制器调用
    `HomeTab.dispose()` → `KeyBar.dispose()`（停定时器、卸载 watch 补丁、关窗）。
- 覆盖范围：watch 只套 `coco_src` 引擎（CombatCheck/BaseWWTask/输入方法/recorder 族补丁）与
  `user32.SendInput`，所以只显示 coco 打本（深塔/矩阵/海墟）和手打模式；宿主自带自动战斗/刷 4C 不显示
  （与 AxisRecorderTask 范围一致）。与 AxisRecorder 同时开启时沿用上游的补丁叠加方式（各自用
  `ORIGINAL_ATTR`/`_layers` 记录原函数）。
- 上游 `__init__.py` 的 `add_settings`（v2.8.0 起由插件加载时调用，补进宿主设置页「游戏」）。
- 测试：`tests/test_keybar.py` 移植版 + 设置注册（61 项）全部通过；命令：
  `cd <working> && set PYTHONPATH=<builtin ok_coco_battle>;<repo>/tests;<working> && set QT_QPA_PLATFORM=offscreen && python -m unittest test_keybar`。
  真机悬浮显示/位置/点击穿透需游戏内验收。
