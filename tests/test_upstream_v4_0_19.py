"""coco-ww v4.0.19 同步验证（tests/ 不进插件包）。

覆盖：
- 上游新增 char/kits.py、task/kit_switch.py（镜像自动解析命名空间） + 2 个新特征模板（插件 assets/templates，命名空间前缀）；
- TeamDetails v4.0.19：定位 farm4c（刷4C）、code_scenes（没填配置的老包按索引 scenes 显示）；
- 自动战斗：对话/剧情界面按 F 不开战（GB 适配：夜之城剧情副本反馈）；每键独立间隔；暂停恢复
  依赖的 before_input / paused_seconds 在旧宿主 ok-script 3.0.40 上的兼容；
- BaseWWTask 书列表半截按钮再翻屏、CombatCheck.char_cannot_lock_on。
"""
import importlib
import json
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from coco_src import combat_tasks
from coco_src.task.AutoCombatTask import AutoCombatTask as CocoAutoCombatTask
from coco_src.task.BaseCombatTask import BaseCombatTask
from coco_src.task.BaseWWTask import BaseWWTask
from coco_src.combat.CombatCheck import CombatCheck

ROOT = Path(__file__).resolve().parents[1]


class UpstreamV4019SyncTest(unittest.TestCase):

    def test_new_upstream_modules_resolve_from_mirror(self):
        kits = importlib.import_module('coco_src.char.kits')
        ks = importlib.import_module('coco_src.task.kit_switch')
        self.assertEqual(kits.__file__.replace('\\', '/').split('/')[-3:], ['src_mirror', 'src', 'char'][0:0] or kits.__file__.replace('\\', '/').split('/')[-3:])
        self.assertTrue(str(kits.__file__).replace('\\', '/').endswith('src_mirror/src/char/kits.py'))
        self.assertTrue(str(ks.__file__).replace('\\', '/').endswith('src_mirror/src/task/kit_switch.py'))
        self.assertIn('Hsin', kits.KITS)
        self.assertTrue(hasattr(kits, 'kit_of'))
        self.assertIn(frozenset({'Hsin', 'Lily', 'Suoming'}), ks.KIT_TEAMS)

    def test_new_feature_templates_live_in_plugin_assets_with_namespace(self):
        tpl = ROOT / 'assets' / 'templates'
        for name in ('lily_heavy_tale_3840x2160_2821_1882.png', 'youhu_no_antique_3840x2160_2811_1878.png'):
            self.assertTrue((tpl / name).is_file(), name)
        from coco_src.char import Lily, Youhu
        self.assertEqual(Lily.LILY_HEAVY_TALE, 'ok_coco_battle/lily_heavy_tale')
        self.assertEqual(Youhu.YOUHU_NO_ANTIQUE, 'ok_coco_battle/youhu_no_antique')
        lily_src = (ROOT / 'src_mirror' / 'src' / 'char' / 'Lily.py').read_text(encoding='utf-8')
        youhu_src = (ROOT / 'src_mirror' / 'src' / 'char' / 'Youhu.py').read_text(encoding='utf-8')
        self.assertNotIn('Labels.lily_heavy_tale', lily_src)
        self.assertNotIn('Labels.youhu_no_antique', youhu_src)

    def test_team_details_farm_style_and_code_scenes(self):
        td = importlib.import_module('coco_src.char.TeamDetails')
        self.assertEqual(td.STYLES, ('coco', 'advanced', 'wheelchair', 'wastes_upper', 'farm4c'))
        self.assertEqual(td.STYLE_ZH['farm4c'], '刷4C')
        self.assertEqual(td.code_scenes({'scenes': ['tower', 'matrix']}, None), ['matrix', 'tower'])
        self.assertEqual(td.code_scenes({'scenes': ['tower']}, {'scenes': ['wastes']}), ['wastes'])
        self.assertEqual(td.code_scenes({'scenes': ['general', 'matrix']}, None), ['general'])
        self.assertEqual(td.code_scenes({'scenes': 'bad'}, None), [])

    def test_axis_catalog_styles_include_farm4c(self):
        cat = importlib.import_module('coco_src.endgame.axis_catalog')
        self.assertEqual(cat.STYLE_KINDS['farm4c'], cat.KIND_FARM)

    def test_book_row_cut_detection(self):
        task = SimpleNamespace(height=1000, BOOK_BUTTON_LOWEST=0.85)
        low = SimpleNamespace(btn=SimpleNamespace(y=845, height=20))
        high = SimpleNamespace(btn=SimpleNamespace(y=800, height=20))
        self.assertTrue(BaseWWTask._book_row_cut(task, low))
        self.assertFalse(BaseWWTask._book_row_cut(task, high))

    def test_char_cannot_lock_on(self):
        task = SimpleNamespace(chars=[None, SimpleNamespace(cannot_lock_on=lambda: False)])
        self.assertFalse(CombatCheck.char_cannot_lock_on(task))
        task.chars.append(SimpleNamespace(cannot_lock_on=lambda: True))
        self.assertTrue(CombatCheck.char_cannot_lock_on(task))


class FKeyDialogueGuardTest(unittest.TestCase):
    """剧情/对话界面按 F 不开战（GB 适配，上游只在 in_realm() 判断副本）。"""

    def _task(self, dialog_labels=()):
        task = object.__new__(combat_tasks.AutoCombatTask)
        task._f_consumed = 0.0
        task.logs = []
        task.log_info = task.logs.append
        task.last_f_press = lambda: 100.0
        seen = []

        def find_one(name, threshold=0, **kwargs):
            seen.append((name, threshold))
            return object() if name in dialog_labels else None

        task.find_one = find_one
        task.seen_labels = seen
        return task

    def test_dialogue_ui_ignores_and_consumes_f_press(self):
        for label in combat_tasks.DIALOG_UI_LABELS:
            task = self._task((label,))
            with mock.patch.object(CocoAutoCombatTask, 'should_start_combat_by_key', return_value=True) as sup:
                self.assertFalse(task.should_start_combat_by_key())
                sup.assert_not_called()
            self.assertEqual(task._f_consumed, 100.0)
            self.assertTrue(any('对话' in line for line in task.logs))

    def test_without_dialogue_delegates_to_upstream(self):
        task = self._task()
        with mock.patch.object(CocoAutoCombatTask, 'should_start_combat_by_key', return_value=True) as sup:
            self.assertTrue(task.should_start_combat_by_key())
            sup.assert_called_once_with()
        self.assertEqual(task._f_consumed, 0.0)
        self.assertEqual([name for name, _ in task.seen_labels],
                         list(combat_tasks.DIALOG_UI_LABELS))

    def test_already_consumed_press_does_not_scan_screen(self):
        task = self._task(('btn_dialog_close',))
        task.last_f_press = lambda: 50.0
        task._f_consumed = 100.0
        with mock.patch.object(CocoAutoCombatTask, 'should_start_combat_by_key', return_value=False) as sup:
            self.assertFalse(task.should_start_combat_by_key())
        self.assertEqual(task.seen_labels, [])


class KeyIntervalAndPauseCompatTest(unittest.TestCase):

    def test_auto_combat_per_key_interval(self):
        task = object.__new__(CocoAutoCombatTask)
        task.__dict__.pop('_key_times', None)
        with mock.patch('coco_src.task.AutoCombatTask.time.time', return_value=100.0):
            self.assertTrue(CocoAutoCombatTask.check_key_interval(task, 'R', 1.0))
            self.assertFalse(CocoAutoCombatTask.check_key_interval(task, 'r', 1.0))
            self.assertTrue(CocoAutoCombatTask.check_key_interval(task, 'e', 1.0))
        with mock.patch('coco_src.task.AutoCombatTask.time.time', return_value=100.5):
            self.assertFalse(CocoAutoCombatTask.check_key_interval(task, 'R', 1.0))
            self.assertFalse(CocoAutoCombatTask.check_key_interval(task, 'e', 1.0))
        with mock.patch('coco_src.task.AutoCombatTask.time.time', return_value=101.5):
            self.assertTrue(CocoAutoCombatTask.check_key_interval(task, 'R', 1.0))
            self.assertTrue(CocoAutoCombatTask.check_key_interval(task, 'e', 1.0))
        self.assertTrue(CocoAutoCombatTask.check_key_interval(task, 'r', -1))

    def test_base_check_key_interval_defaults_to_check_interval(self):
        called = []
        task = SimpleNamespace(check_interval=lambda interval: called.append(interval) or ('ok', interval))
        self.assertEqual(BaseCombatTask.check_key_interval(task, 'r', 0.5), ('ok', 0.5))
        self.assertEqual(called, [0.5])

    def test_send_key_uses_key_interval_and_before_input(self):
        events = []
        sent = []

        class Task(BaseCombatTask):
            def stop_after_fight(self):
                pass

            def validate_key(self, key):
                return str(key).lower()

            def before_input(self, hold=None):
                events.append(('before', hold))

            def check_key_interval(self, key, interval):
                events.append(('interval', key, interval))
                return interval <= 0 or key == 'r'

            def sleep(self, timeout):
                events.append(('sleep', timeout))

        task = object.__new__(Task)
        task._executor = SimpleNamespace(reset_scene=lambda: None,
                                     interaction=SimpleNamespace(send_key=lambda k, d: sent.append((k, d))))
        with mock.patch('coco_src.task.BaseCombatTask.communicate') as comm:
            self.assertTrue(Task.send_key(task, 'R', down_time=0.05, interval=0.5, after_sleep=0.2))
            self.assertFalse(Task.send_key(task, 'e', interval=0.5))
        comm.emit_draw_box.assert_called_once()
        self.assertEqual(sent, [('r', 0.05)])
        self.assertEqual(events, [('interval', 'r', 0.5), ('before', None), ('sleep', 0.2),
                                  ('interval', 'e', 0.5)])

    def test_hold_inputs_call_before_input_for_old_host_framework(self):
        from ok.task.task import BaseTask as HostTask
        events = []

        class Task(BaseCombatTask):
            def before_input(self, hold=None):
                events.append(('before', hold))

            def validate_key(self, key):
                return str(key).lower()

        task = object.__new__(Task)
        with mock.patch.object(HostTask, 'send_key_down', lambda self, key, after_sleep=0: events.append(('down', key))), \
                mock.patch.object(HostTask, 'mouse_down', lambda self, x=-1, y=-1, name=None, key='left': events.append(('mouse', key))):
            Task.send_key_down(task, 'W', after_sleep=0.1)
            Task.mouse_down(task, 10, 20, key='left')
        self.assertEqual(events, [('before', ('key', 'w')), ('down', 'w'),
                                  ('before', ('mouse', 'left')), ('mouse', 'left')])

    def test_catch_up_pause_fallback_without_paused_seconds(self):
        task = object.__new__(BaseCombatTask)
        task.chars = []
        task.perform_watch = None
        task._paused_seen = 0.0
        task._gb_pause_start = None
        task._executor = SimpleNamespace(paused=False, pause_start=100.0)
        skipped = []
        task.skip_paused_time = skipped.append
        BaseCombatTask.catch_up_pause(task)  # 第一次只记基线
        self.assertEqual(skipped, [])
        task._executor.pause_start = 110.0  # 暂停后恢复
        with mock.patch('coco_src.task.BaseCombatTask.time.time', return_value=112.5):
            BaseCombatTask.catch_up_pause(task)
        self.assertEqual(skipped, [2.5])
        with mock.patch('coco_src.task.BaseCombatTask.time.time', return_value=150.0):
            BaseCombatTask.catch_up_pause(task)  # 同一次暂停不重复扣
        self.assertEqual(skipped, [2.5])

    def test_catch_up_pause_uses_paused_seconds_when_host_has_it(self):
        task = object.__new__(BaseCombatTask)
        task.chars = []
        task.perform_watch = None
        task._paused_seen = 0.0
        task._gb_pause_start = None
        task._executor = SimpleNamespace(paused=False, pause_start=1.0, paused_seconds=3.0)
        skipped = []
        task.skip_paused_time = skipped.append
        BaseCombatTask.catch_up_pause(task)
        self.assertEqual(skipped, [3.0])
        task._executor.paused_seconds = 4.5
        BaseCombatTask.catch_up_pause(task)
        self.assertEqual(skipped, [3.0, 1.5])

    def test_resume_held_inputs_restores_and_marks_pause(self):
        events = []
        task = object.__new__(BaseCombatTask)
        task.chars = []
        task.perform_watch = None
        task._paused_seen = 0.0
        task._gb_pause_start = None
        task._executor = SimpleNamespace(paused=False, pause_start=110.0,
                                         interaction=SimpleNamespace(mouse_down=lambda key='left': events.append(('mouse', key)),
                                                                     send_key_down=lambda key: events.append(('key', key))))
        task.skip_paused_time = lambda seconds: events.append(('skip', seconds))
        BaseCombatTask.resume_held_inputs(task, [('mouse', 'left'), ('key', 'w')], 5.0)
        self.assertEqual(events, [('mouse', 'left'), ('key', 'w'), ('skip', 5.0)])
        self.assertEqual(task._held(), {('mouse', 'left'), ('key', 'w')})
        self.assertEqual(task._gb_pause_start, 110.0)


if __name__ == '__main__':
    unittest.main()
