"""OKWW-GB 宿主桥测试：coco 战斗任务包装类 / 配置迁移 / finder 回退策略 / provider 注册。"""
import importlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from ok.util.config import Config

from coco_src import combat_tasks
from coco_src.task.AutoCombatTask import AutoCombatTask as CocoAutoCombatTask
from coco_src.task.FarmEchoTask import FarmEchoTask as CocoFarmEchoTask


class CombatTaskBridgeTest(unittest.TestCase):

    def test_wrapper_classes_keep_host_names_and_distinct_configs(self):
        self.assertEqual(combat_tasks.AutoCombatTask.__name__, 'AutoCombatTask')
        self.assertEqual(combat_tasks.FarmEchoTask.__name__, 'FarmEchoTask')
        self.assertEqual(combat_tasks.AutoCombatTask.__module__, 'coco_src.combat_tasks')
        self.assertTrue(issubclass(combat_tasks.AutoCombatTask, CocoAutoCombatTask))
        self.assertTrue(issubclass(combat_tasks.FarmEchoTask, CocoFarmEchoTask))
        self.assertEqual(combat_tasks.AutoCombatTask.COCO_CONFIG_NAME, 'CocoAutoCombatTask')
        self.assertEqual(combat_tasks.AutoCombatTask.LEGACY_CONFIG_NAME, 'AutoCombatTask')
        self.assertEqual(combat_tasks.FarmEchoTask.COCO_CONFIG_NAME, 'CocoFarmEchoTask')
        self.assertEqual(combat_tasks.FarmEchoTask.LEGACY_CONFIG_NAME, 'FarmEchoTask')

    def test_provider_registered_for_host(self):
        from ok.core.plugins import get_combat_providers
        providers = {p['namespace']: p for p in get_combat_providers()}
        self.assertIn('ok_coco_battle', providers)
        replaces = providers['ok_coco_battle']['replaces']
        self.assertEqual(replaces['AutoCombatTask'], ('coco_src.combat_tasks', 'AutoCombatTask'))
        self.assertEqual(replaces['FarmEchoTask'], ('coco_src.combat_tasks', 'FarmEchoTask'))

    def test_finder_blocks_host_combat_fallback(self):
        # 宿主有 src/task/CultivationTask.py，但 coco 镜像没有 → 禁止回退，必须明确报错
        with self.assertRaises(ModuleNotFoundError) as ctx:
            importlib.import_module('coco_src.task.CultivationTask')
        self.assertIn('禁止回退宿主 src', str(ctx.exception))

    def test_finder_allows_infrastructure_fallback(self):
        # 白名单基础设施仍可从宿主加载（Labels / task_icons / WWOneTimeTask）
        labels = importlib.import_module('coco_src.Labels')
        self.assertTrue(hasattr(labels, 'Labels'))


class ConfigMigrationTest(unittest.TestCase):

    def _fake_task(self):
        defaults = {
            'Keep': False,
            'Num': 0,
            'Ratio': 0.0,
            'WrongType': 3,
            'NewKey': 'new',
            '_enabled': False,
        }
        return SimpleNamespace(default_config=defaults,
                               validate=lambda key, value: (True, None))

    def test_migrates_compatible_keys_once_without_touching_legacy(self):
        with tempfile.TemporaryDirectory(prefix='okww_cocomig_') as tmp:
            Config.config_folder = tmp
            try:
                legacy_path = Path(tmp) / 'AutoCombatTask.json'
                legacy = {'Keep': True, 'Num': 7, 'Ratio': 2, 'WrongType': 'bad',
                          '_enabled': True, 'UnknownKey': 9}
                legacy_path.write_text(json.dumps(legacy), encoding='utf-8')
                task = self._fake_task()
                combat_tasks._load_plugin_config(task, 'CocoAutoCombatTask', 'AutoCombatTask')
                self.assertTrue((Path(tmp) / 'CocoAutoCombatTask.json').is_file())
                self.assertEqual(task.config['Keep'], True)
                self.assertEqual(task.config['Num'], 7)
                self.assertEqual(task.config['Ratio'], 2.0)
                self.assertIsInstance(task.config['Ratio'], float)
                self.assertEqual(task.config['WrongType'], 3)   # type mismatch skipped
                self.assertEqual(task.config['NewKey'], 'new')
                self.assertEqual(task.config['_enabled'], True)
                self.assertNotIn('UnknownKey', task.config)
                # 旧文件保持原样（插件停用时宿主任务仍读旧配置）
                self.assertEqual(json.loads(legacy_path.read_text(encoding='utf-8')), legacy)

                # 已有 coco 配置时不再从旧配置迁移/覆盖
                existing = {'Keep': False, 'Num': 1}
                (Path(tmp) / 'CocoAutoCombatTask.json').write_text(json.dumps(existing), encoding='utf-8')
                task2 = self._fake_task()
                combat_tasks._load_plugin_config(task2, 'CocoAutoCombatTask', 'AutoCombatTask')
                self.assertEqual(task2.config['Keep'], False)
                self.assertEqual(task2.config['Num'], 1)
            finally:
                Config.config_folder = 'configs'

    def test_no_legacy_file_uses_defaults(self):
        with tempfile.TemporaryDirectory(prefix='okww_cocomig2_') as tmp:
            Config.config_folder = tmp
            try:
                task = self._fake_task()
                combat_tasks._load_plugin_config(task, 'CocoFarmEchoTask', 'FarmEchoTask')
                self.assertTrue((Path(tmp) / 'CocoFarmEchoTask.json').is_file())
                self.assertEqual(task.config['Keep'], False)
                self.assertEqual(task.config['Num'], 0)
            finally:
                Config.config_folder = 'configs'


class LegacySerialSettingsTest(unittest.TestCase):

    def test_hide_legacy_serial_settings_sets_hidden_and_keeps_others(self):
        task = SimpleNamespace(config_type={'Teleport to Boss': {'type': 'drop_down', 'options': ['No']}})
        combat_tasks.hide_legacy_serial_settings(task)
        for key in combat_tasks.LEGACY_SERIAL_KEYS:
            self.assertEqual(task.config_type[key], {'hidden': True})
        self.assertEqual(task.config_type['Teleport to Boss'], {'type': 'drop_down', 'options': ['No']})
        self.assertEqual(combat_tasks.LEGACY_SERIAL_KEYS,
                         ('Which Weekly Boss to Teleport', 'Which Boss Challenge to Teleport',
                          'Which Special Nightmare to Teleport'))

    def test_farm_bridge_keeps_serial_keys_for_legacy_and_foreign_fallback(self):
        # 旧配置仍需要这三个键（on_create 序号→名字换算 / 外文客户端按序号兜底），只隐藏不删除
        source = Path(combat_tasks.__file__).read_text(encoding='utf-8')
        for key in combat_tasks.LEGACY_SERIAL_KEYS:
            self.assertIn(f"'{key}'", source)
        mirror = Path(combat_tasks.__file__).resolve().parents[1] / 'src_mirror' / 'src' / 'task' / 'FarmEchoTask.py'
        mirror_text = mirror.read_text(encoding='utf-8')
        self.assertIn('migrate_teleport_index_to_name', mirror_text)
        self.assertIn('index_key', mirror_text)


class EarlyAccessBridgeTest(unittest.TestCase):
    """刷4C「限时提前开放」处理：剧情确认弹窗 / 讨伐强敌直达副本 / 列表页不误判 / 其它模式走上游。"""

    BTN = SimpleNamespace(name='confirm_button')

    def _task(self, mode, kind, states):
        task = object.__new__(combat_tasks.FarmEchoTask)
        task.config = {'Teleport to Boss': mode}
        task.book_button_kind = kind
        task._direct_realm = False
        task.states = list(states)
        task.state = task.states[0] if task.states else {}
        task.clicks = []
        task.logs = []

        def wait_until(condition, time_out=0, settle_time=-1, raise_if_not_found=False, **kwargs):
            while task.states:
                task.state = task.states.pop(0)
                result = condition()
                if result is not None:
                    return result
            if raise_if_not_found:
                raise Exception('wait_until timeout')
            return None

        def find_one(name=None, threshold=0, **kwargs):
            state = task.state
            if name == 'boss_proceed':
                return SimpleNamespace(name='boss_proceed') if state.get('book_open') else None
            if isinstance(name, (list, tuple)):
                feature = state.get('feature')
                return SimpleNamespace(name=feature) if feature in name else None
            return None

        task.wait_until = wait_until
        task.find_one = find_one
        task.next_frame = lambda: None
        task.in_team = lambda: (bool(task.state.get('in_team')), -1, 3)
        task.in_realm = lambda: bool(task.state.get('in_realm'))
        task.click = lambda box, after_sleep=0: task.clicks.append(box)
        task.log_info = lambda message, **kwargs: task.logs.append(message)
        task.tr = lambda message: message
        # 剧情提示：状态里带 dialog 就算识别到（真实识别逻辑单独测）
        task._early_travel_confirm = lambda: task.state.get('dialog')
        return task

    def test_story_prompt_is_confirmed_then_team_screen(self):
        task = self._task('Boss Challenge', 'challenge',
                          [{'dialog': self.BTN}, {'feature': 'team_start_challenge'}])
        self.assertTrue(task.wait_after_book_click())
        self.assertEqual(task.clicks, [self.BTN])
        self.assertFalse(task._direct_realm)

    def test_boss_challenge_direct_realm_skips_level_and_challenge(self):
        task = self._task('Boss Challenge', 'challenge', [{'in_team': True, 'in_realm': True}])
        self.assertTrue(task.wait_after_book_click())
        self.assertTrue(task._direct_realm)
        with mock.patch.object(CocoFarmEchoTask, 'click_configured_boss_level') as level, \
                mock.patch.object(CocoFarmEchoTask, 'click_challenge_until_in_world') as challenge:
            self.assertIsNone(task.click_configured_boss_level())
            self.assertTrue(task.click_challenge_until_in_world())
            level.assert_not_called()
            challenge.assert_not_called()

    def test_book_page_still_open_never_matches_team_or_map_features(self):
        # 列表页还开着时，即使 team_close 在列表页能匹配到也不能当目标界面
        task = self._task('Boss Challenge', 'challenge',
                          [{'book_open': True, 'feature': 'team_close'},
                           {'feature': 'team_start_challenge'}])
        self.assertTrue(task.wait_after_book_click())
        self.assertFalse(task._direct_realm)

    def test_go_button_returns_false_for_map_screen(self):
        task = self._task('Boss Challenge', 'go', [{'feature': 'fast_travel_custom'}])
        self.assertFalse(task.wait_after_book_click())
        self.assertFalse(task._direct_realm)

    def test_weekly_challenge_waits_for_level_screen(self):
        task = self._task('Weekly Challenge', 'challenge',
                          [{'dialog': self.BTN}, {'feature': 'team_start_challenge'}])
        self.assertTrue(task.wait_after_book_click())
        self.assertEqual(task.clicks, [self.BTN])

    def test_other_modes_fall_back_to_upstream(self):
        task = self._task('Special Nightmare', 'challenge', [{}])
        with mock.patch.object(CocoFarmEchoTask, 'wait_after_book_click', return_value='upstream') as upstream:
            self.assertEqual(task.wait_after_book_click(), 'upstream')
            upstream.assert_called_once()
        self.assertFalse(task._direct_realm)

    def test_direct_realm_flag_resets_between_runs(self):
        task = self._task('Boss Challenge', 'challenge', [{'in_team': True, 'in_realm': True}])
        self.assertTrue(task.wait_after_book_click())
        self.assertTrue(task._direct_realm)
        task.states = [{'feature': 'team_start_challenge'}]
        task.state = task.states[0]
        self.assertTrue(task.wait_after_book_click())
        self.assertFalse(task._direct_realm)


class EarlyTravelConfirmTest(unittest.TestCase):
    """剧情提示识别必须四项全中，避免把别的双按钮弹窗点掉。"""

    TEXT = '提前到达目标位置可能影响剧情体验，是否确认前往？'

    def _task(self, cancel_template=True, message=None, left=None, right=None):
        task = object.__new__(combat_tasks.FarmEchoTask)

        def find_one(name=None, **kwargs):
            return SimpleNamespace(name=name) if (name == 'claim_cancel_button_hcenter_vcenter'
                                                  and cancel_template) else None

        def ocr(x=0, y=0, to_x=1, to_y=1, **kwargs):
            if (x, y, to_x, to_y) == (0.286, 0.438, 0.714, 0.527):
                return [SimpleNamespace(name=t) for t in (message if message is not None else [self.TEXT])]
            if (x, y, to_x, to_y) == (0.23, 0.59, 0.45, 0.67):
                return [SimpleNamespace(name=t) for t in (left or ['取消'])]
            if (x, y, to_x, to_y) == (0.55, 0.59, 0.77, 0.67):
                return [SimpleNamespace(name=t) for t in (right or ['确认'])]
            return []

        task.find_one = find_one
        task.ocr = ocr
        return task

    def test_full_match_returns_confirm_button(self):
        button = self._task()._early_travel_confirm()
        self.assertIsNotNone(button)
        self.assertEqual(button.name, '确认')

    def test_missing_cancel_template_returns_none(self):
        self.assertIsNone(self._task(cancel_template=False)._early_travel_confirm())

    def test_wrong_message_returns_none(self):
        # 结晶波片不足之类的其它弹窗
        self.assertIsNone(self._task(message=['无法获取奖励', '是否继续进入'])._early_travel_confirm())

    def test_other_two_button_dialog_returns_none(self):
        self.assertIsNone(self._task(left=['取消'], right=['继续'])._early_travel_confirm())
        self.assertIsNone(self._task(left=['取消', '取消'], right=['确认'])._early_travel_confirm())


if __name__ == '__main__':
    unittest.main()
