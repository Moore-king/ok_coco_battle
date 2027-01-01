"""coco-ww 剩余未合并项补全（不进插件包）：

- `task/WWOneTimeTask.py` 镜像上游新版（深塔/矩阵/海墟开跑把游戏切前台 + 超时提示），
  不再走宿主 ok-ww 的旧版兜底；鼠标复位卡按类名找宿主注册的那张（镜像没有 MouseResetTask）；
- manifest 注册 `FStartCombatTask` 兼容壳（旧队伍代码按类名找它读「按 F 开始战斗」开关/延迟）；
- 工坊 `assets/images` 51 张特性参考图 + `_get_char_head_image` 头像兜底在工坊测试里覆盖。
"""
import importlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

WW = importlib.import_module("coco_src.task.WWOneTimeTask")


class _Window:
    def __init__(self, foreground=False, becomes=False):
        self.foreground = foreground
        self.becomes = becomes
        self.bring_calls = 0

    def is_foreground(self):
        return self.foreground

    def bring_to_front(self):
        self.bring_calls += 1
        if self.becomes:
            self.foreground = True


class _Exec:
    def __init__(self, mr=None, interaction=None):
        self.interaction = interaction
        self._mr = mr

    def get_task_by_class_name(self, name):
        return self._mr if name == "MouseResetTask" else None


class _Task(WW.WWOneTimeTask):
    game_to_front = True

    def __init__(self, window, mr=None, interaction=None):
        self.hwnd = window
        self.executor = _Exec(mr, interaction)
        self.logs = []
        self.slept = []
        self.resets = []

    def log_info(self, msg):
        self.logs.append(msg)

    def sleep(self, sec):
        self.slept.append(sec)

    def reset_combat_state(self, reason):
        self.resets.append(reason)


class WWOneTimeTaskMirrorTest(unittest.TestCase):

    def test_mirror_file_replaces_host_fallback(self):
        path = str(Path(WW.__file__).resolve()).replace("\\", "/")
        self.assertTrue(path.endswith("src_mirror/src/task/WWOneTimeTask.py"), path)
        self.assertEqual(WW.WWOneTimeTask.__module__, "coco_src.task.WWOneTimeTask")
        self.assertTrue(hasattr(WW.WWOneTimeTask, "bring_game_to_front"))

    def test_mouse_reset_called_by_name_and_farm_does_not_switch_front(self):
        mr = SimpleNamespace(run=mock.Mock())
        window = _Window(foreground=False)
        task = _Task(window, mr)
        task.game_to_front = False
        task.run()
        self.assertEqual(mr.run.call_count, 1)
        self.assertEqual(window.bring_calls, 0)
        self.assertEqual(task.resets, ["onetime task start"])
        self.assertIn(0.5, task.slept)

    def test_missing_mouse_reset_card_does_not_crash(self):
        task = _Task(_Window(foreground=True), None)
        task.game_to_front = False
        task.run()
        self.assertIn(0.5, task.slept)

    def test_game_to_front_brings_window_and_succeeds(self):
        mr = SimpleNamespace(run=mock.Mock())
        window = _Window(foreground=False, becomes=False)
        task = _Task(window, mr)
        original_sleep = task.sleep

        def sleep(sec):
            original_sleep(sec)
            if sec == 0.1:  # 切完前台后面那一下等待里窗口就绪
                window.foreground = True

        task.sleep = sleep
        task.run()
        self.assertEqual(window.bring_calls, 1)
        self.assertIn(0.1, task.slept)
        self.assertEqual(task.logs, [])

    def test_already_front_does_nothing(self):
        mr = SimpleNamespace(run=mock.Mock())
        window = _Window(foreground=True)
        task = _Task(window, mr)
        task.run()
        self.assertEqual(window.bring_calls, 0)
        self.assertNotIn(0.1, task.slept)

    def test_windows_refuses_front_logs_and_continues(self):
        mr = SimpleNamespace(run=mock.Mock())
        window = _Window(foreground=False, becomes=False)
        task = _Task(window, mr)
        with mock.patch.object(WW, "FRONT_WAIT", 0):
            task.run()
        self.assertEqual(window.bring_calls, 1)
        self.assertEqual(len(task.logs), 1)
        self.assertIn("鸣潮没切到前台", task.logs[0])
        self.assertIn(0.5, task.slept)

    def test_farm_echo_task_keeps_game_to_front_off(self):
        from coco_src.task.FarmEchoTask import FarmEchoTask
        self.assertFalse(FarmEchoTask.game_to_front)
        for name in ("TowerTask", "MatrixTask", "WastesTask"):
            module = importlib.import_module(f"coco_src.task.{name}")
            self.assertTrue(getattr(module, name).game_to_front, name)


class FStartCombatTaskRegistrationTest(unittest.TestCase):

    def test_manifest_registers_hidden_shell(self):
        import coco_src
        manifest = json.loads((Path(coco_src.__file__).resolve().parent.parent / "manifest.json")
                              .read_text(encoding="utf-8"))
        self.assertIn(["coco_src.combat.FKeyStart", "FStartCombatTask"], manifest["tasks"])

    def test_shell_forwards_settings_from_auto_combat(self):
        from coco_src.combat import AxisWatch
        from coco_src.combat.FKeyStart import FStartCombatTask
        fake_auto = SimpleNamespace(f_start_enabled=True, f_start_delay=0.4, f_grace_limit=1.2)
        shell = object.__new__(FStartCombatTask)
        shell._executor = SimpleNamespace(
            trigger_tasks=[shell], onetime_tasks=[fake_auto],
            get_task_by_class=lambda cls: fake_auto, get_task_by_class_name=lambda name: None,
        )
        self.assertTrue(shell.enabled)
        self.assertEqual(shell.f_start_delay, 0.4)
        self.assertEqual(shell.grace_limit, 1.2)
        runner = SimpleNamespace(executor=SimpleNamespace(trigger_tasks=[shell], onetime_tasks=[fake_auto]))
        self.assertEqual(AxisWatch.f_settings(runner), (True, 0.4))
        fake_auto.f_start_enabled = False
        self.assertFalse(shell.enabled)
        self.assertEqual(AxisWatch.f_settings(runner), (False, 0.4))

    def test_shell_constructs_hidden_from_task_page(self):
        from ok.util.config import Config
        from coco_src.combat.FKeyStart import FStartCombatTask
        old = Config.config_folder
        Config.config_folder = tempfile.mkdtemp(prefix="fstart_")
        try:
            fake_auto = SimpleNamespace(f_start_enabled=True, f_start_delay=0.25, f_grace_limit=0.5)
            executor = SimpleNamespace(scene=None, interaction=None, trigger_tasks=[], onetime_tasks=[fake_auto],
                                       get_task_by_class=lambda cls: fake_auto,
                                       get_task_by_class_name=lambda name: None,
                                       get_all_tasks=lambda: [fake_auto])
            task = FStartCombatTask(executor, SimpleNamespace())
            self.assertFalse(task.visible)
            self.assertEqual(task.trigger_interval, 60)
            self.assertTrue(task.default_config.get("_enabled"))
            self.assertTrue(task.enabled)
            self.assertEqual(task.f_start_delay, 0.25)
        finally:
            Config.config_folder = old


if __name__ == "__main__":
    unittest.main()
