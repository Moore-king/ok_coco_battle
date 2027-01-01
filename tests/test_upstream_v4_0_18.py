"""上游 coco-ww v4.0.18 同步回归 + GB 桥接新能力（不进插件包）：

- 名字学习过滤：同一滚动位置连读两帧只算一屏、跨不同滚动位置才学、2 字名要多屏、找不到自动剔除（防「日日」）；
- 战歌重奏/讨伐强敌头像图鉴（复用宿主 v4.0.3+ `src.task.boss_picker`）：旧名字配置迁移为图鉴编号、
  选了头像目标走模板逐行找人；没选/旧宿主回退镜像的名字/序号选择；
- 云游戏出错重启（复用宿主 v4.0.3+ `src.cloud_restart`）：仅云游戏 + 传送 + 配置 >0 才生效，默认关。
"""
import unittest
from unittest import mock

from coco_src import combat_tasks
from coco_src.task import BaseWWTask, BossBook
from coco_src.task.FarmEchoTask import FarmEchoTask as CocoFarmEchoTask


class _LearningTask:
    game_lang = 'zh_CN'

    def __init__(self):
        self.learned_calls = []

    def tr(self, message):
        return message

    def log_info(self, *args, **kwargs):
        pass


class NameLearningFilterTest(unittest.TestCase):

    def _learn(self, seen, screens, nests=()):
        task = _LearningTask()
        with mock.patch.object(BossBook, 'learn_names', side_effect=lambda category, stable: task.learned_calls.append((category, list(stable))) or []):
            BaseWWTask.BaseWWTask._learn_book_names(task, 'zhange', seen, {}, set(nests), screens)
        return task.learned_calls[-1][1] if task.learned_calls else []

    def test_same_screen_double_read_is_not_enough(self):
        # 「日日」：同一屏（同一组按钮高度）连读两帧只算一屏，不学
        screens = {BossBook.norm('日日'): {((0.3, 0.45),)}}
        self.assertEqual(self._learn(['日日'], screens), [])

    def test_seen_on_two_scroll_positions_is_learned(self):
        screens = {BossBook.norm('新首领名'): {((0.3, 0.45),), ((0.1, 0.25),)}}
        self.assertEqual(self._learn(['新首领名'], screens), ['新首领名'])

    def test_two_char_name_needs_three_screens(self):
        key = BossBook.norm('刻托')
        self.assertEqual(self._learn(['刻托'], {key: {((0.3,),), ((0.1,),)}}), [])
        self.assertEqual(self._learn(['刻托'], {key: {((0.3,),), ((0.1,),), ((0.6,),)}}), ['刻托'])

    def test_nests_are_never_learned(self):
        key = BossBook.norm('新首领名')
        self.assertEqual(self._learn(['新首领名'], {key: {((1,),), ((2,),)}}, nests={key}), [])


class _FakePicker:
    WEEKLY, FIELD = 'Weekly Challenge', 'Boss Challenge'
    IDS = {'Weekly Challenge': '_weekly_portrait', 'Boss Challenge': '_field_portrait'}
    NAMES = {
        'Weekly Challenge': ('划定时代之锚', '定序诸理之律'),
        'Boss Challenge': ('刻托', '芬莱克', '海维夏'),
    }

    class BossRows:
        selected_calls = []

        @staticmethod
        def select(task, mode, name, sample):
            _FakePicker.BossRows.selected_calls.append((mode, name))
            return object()

    @staticmethod
    def selected(config):
        mode = config.get('Teleport to Boss')
        if mode not in _FakePicker.IDS:
            return None
        code = config.get(_FakePicker.IDS[mode], 0)
        if not code:
            return None
        return mode, code, _FakePicker.NAMES[mode][code - 1], 'sample'

    @staticmethod
    def install_ui(task):
        _FakePicker.ui_installed.append(task)


_FakePicker.ui_installed = []


class _PortraitTask(combat_tasks.FarmEchoTask):
    game_lang = 'zh_CN'


class PortraitPickerBridgeTest(unittest.TestCase):

    def _task(self, **config):
        task = object.__new__(_PortraitTask)
        task.default_config = {}
        task.config_description = {}
        task.config_type = {'Teleport to Boss': {'sub_configs': {
            'Weekly Challenge': ['Weekly Boss Name', 'Boss Level'],
            'Boss Challenge': ['Boss Challenge Name', 'Boss Level'],
            'Special Nightmare': ['Special Nightmare Name', 'Boss Level']}}}
        task.config = dict(config)
        task._boss_picker = _FakePicker
        task.info_set_calls = []
        task.info_set = lambda key, value: task.info_set_calls.append((key, value))
        task.draw_boxes = lambda **kwargs: None
        task.click = lambda *a, **k: None
        return task

    def test_setup_adds_portrait_keys_and_hides_legacy_names(self):
        task = self._task()
        with mock.patch.object(combat_tasks, '_host_module', return_value=_FakePicker):
            combat_tasks.FarmEchoTask._setup_portrait_picker(task)
        self.assertEqual(task.default_config['_weekly_portrait'], 0)
        self.assertEqual(task.default_config['_field_portrait'], 0)
        sub = task.config_type['Teleport to Boss']['sub_configs']
        self.assertEqual(sub['Weekly Challenge'], ['Which Weekly Boss to Teleport', 'Boss Level'])
        self.assertEqual(sub['Boss Challenge'], ['Which Boss Challenge to Teleport', 'Boss Level'])
        self.assertEqual(sub['Special Nightmare'], ['Special Nightmare Name', 'Boss Level'])
        self.assertEqual(task.config_type['Weekly Boss Name'], {'hidden': True})
        self.assertEqual(task.config_type['Boss Challenge Name'], {'hidden': True})
        self.assertNotIn('hidden', task.config_type['Which Weekly Boss to Teleport'])

    def test_setup_without_host_picker_keeps_name_dropdowns(self):
        task = self._task()
        with mock.patch.object(combat_tasks, '_host_module', return_value=None):
            combat_tasks.FarmEchoTask._setup_portrait_picker(task)
        self.assertIsNone(task._boss_picker)
        self.assertEqual(task.default_config, {})

    def test_old_name_config_migrates_to_portrait_code(self):
        task = self._task(**{'Weekly Boss Name': '沙多里斯（划定时代之锚）',
                             'Boss Challenge Name': '芬莱克'})
        combat_tasks.FarmEchoTask._migrate_name_selection_to_portrait(task)
        self.assertEqual(task.config['_weekly_portrait'], 1)
        self.assertEqual(task.config['_field_portrait'], 2)

    def test_existing_portrait_is_not_overwritten(self):
        task = self._task(**{'Weekly Boss Name': '沙多里斯（划定时代之锚）', '_weekly_portrait': 2,
                             '_field_portrait': 0})
        combat_tasks.FarmEchoTask._migrate_name_selection_to_portrait(task)
        self.assertEqual(task.config['_weekly_portrait'], 2)

    def test_click_uses_portrait_template_when_selected(self):
        _FakePicker.BossRows.selected_calls.clear()
        task = self._task(**{'Teleport to Boss': 'Boss Challenge', '_field_portrait': 2})
        result = combat_tasks.FarmEchoTask.click_book_target_by_name(task, 'qiangdi', '芬莱克', 1)
        self.assertEqual(result, '芬莱克')
        self.assertEqual(_FakePicker.BossRows.selected_calls, [('Boss Challenge', '芬莱克')])
        self.assertEqual(task.book_button_kind, None)

    def test_click_falls_back_to_name_when_no_portrait_selected(self):
        task = self._task(**{'Teleport to Boss': 'Boss Challenge', '_field_portrait': 0})
        called = []
        with mock.patch.object(CocoFarmEchoTask, 'click_book_target_by_name',
                               side_effect=lambda *a, **k: called.append((a, k)) or '芬莱克'):
            result = combat_tasks.FarmEchoTask.click_book_target_by_name(task, 'qiangdi', '芬莱克', 1)
        self.assertEqual(result, '芬莱克')
        self.assertEqual(called, [(('qiangdi', '芬莱克', 1, 30), {})])

    def test_special_nightmare_never_uses_portrait(self):
        task = self._task(**{'Teleport to Boss': 'Special Nightmare', '_field_portrait': 2})
        called = []
        with mock.patch.object(CocoFarmEchoTask, 'click_book_target_by_name',
                               side_effect=lambda *a, **k: called.append((a, k)) or 'x'):
            combat_tasks.FarmEchoTask.click_book_target_by_name(task, 'mengyan', '梦魇·赫卡忒', 1)
        self.assertEqual(called, [(('mengyan', '梦魇·赫卡忒', 1, 30), {})])


class CloudRestartBridgeTest(unittest.TestCase):

    def test_enabled_only_for_browser_teleport_and_config_above_zero(self):
        class FakeCloud:
            @staticmethod
            def restart_limit(task):
                return int(task.config.get('Cloud Error Restarts', '0') or 0)

        def task(browser=True, teleport='Weekly Challenge', restarts='0', cur=None):
            t = object.__new__(combat_tasks.FarmEchoTask)
            t.config = {'Cloud Error Restarts': restarts, 'Teleport to Boss': teleport}
            t.is_browser = lambda: browser
            t._executor = mock.Mock(current_task=cur if cur is not None else t)
            return t

        with mock.patch.object(combat_tasks, '_host_module', return_value=FakeCloud):
            t0 = task(restarts='0'); self.assertIs(t0.executor.current_task, t0)
            self.assertFalse(combat_tasks._cloud_auto_restart_enabled(t0))
            self.assertTrue(combat_tasks._cloud_auto_restart_enabled(task(restarts='1')))
            self.assertFalse(combat_tasks._cloud_auto_restart_enabled(task(browser=False, restarts='3')))
            self.assertFalse(combat_tasks._cloud_auto_restart_enabled(task(teleport='No', restarts='3')))
            other = object()
            self.assertFalse(combat_tasks._cloud_auto_restart_enabled(task(restarts='3', cur=other)))
        with mock.patch.object(combat_tasks, '_host_module', return_value=None):
            self.assertFalse(combat_tasks._cloud_auto_restart_enabled(task(restarts='3')))

    def test_run_wraps_farm_once_with_cloud_restart(self):
        calls = []

        class FakeCloud:
            @staticmethod
            def restart_limit(task):
                return 1

            @staticmethod
            def run_with_cloud_restart(task, runner, name=None):
                calls.append((name, runner()))
                return 'restarted'

        t = object.__new__(combat_tasks.FarmEchoTask)
        t.config = {'Cloud Error Restarts': '1', 'Teleport to Boss': 'Weekly Challenge'}
        t.is_browser = lambda: True
        t._executor = mock.Mock()
        t._executor.current_task = t
        t.log_info = lambda *a, **k: None
        real_farm = combat_tasks.FarmEchoTask._farm_once
        with mock.patch.object(combat_tasks, '_host_module', return_value=FakeCloud), \
                mock.patch.object(CocoFarmEchoTask, 'run', return_value='plain'):
            combat_tasks.FarmEchoTask._farm_once = lambda self, retries=3: 'plain'
            try:
                result = combat_tasks.FarmEchoTask.run(t)
            finally:
                combat_tasks.FarmEchoTask._farm_once = real_farm
        self.assertEqual(result, 'restarted')
        self.assertEqual(calls[0][1], 'plain')


if __name__ == '__main__':
    unittest.main()
