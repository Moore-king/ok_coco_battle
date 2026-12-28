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


class _RechallengeClock:
    def __init__(self):
        self.t = 500.0

    def time(self):
        return self.t


class _RechallengeFake:
    """只实现「重新挑战」点击复核用到的接口：弹窗在/不在、点击是否生效、何时回队伍。"""

    _rechallenge_after_click = combat_tasks.FarmEchoTask._rechallenge_after_click
    RECHALLENGE_MAX_CLICKS = combat_tasks.FarmEchoTask.RECHALLENGE_MAX_CLICKS
    RECHALLENGE_STILL_OPEN_AFTER = combat_tasks.FarmEchoTask.RECHALLENGE_STILL_OPEN_AFTER

    def __init__(self, clock, on_click=None):
        self.clock = clock
        self.on_click = on_click        # callable(fake, n)；None=点击不生效（弹窗留在原地）
        self.dialog_open = True
        self.loaded = False
        self.load_at = None
        self.clicked = []               # [(box, relative_x, t)]
        self.box_seq = 0

    def find_one(self, name=None, **kwargs):
        if name == 'claim_cancel_button_hcenter_vcenter' and self.dialog_open:
            self.box_seq += 1
            return SimpleNamespace(name='claim_cancel_button_hcenter_vcenter', seq=self.box_seq)
        return None

    def in_team_and_world(self):
        return self.loaded and (self.load_at is None or self.clock.t >= self.load_at)

    def accept_click(self, delay=4.0):
        self.dialog_open = False
        self.loaded = True
        self.load_at = self.clock.t + delay

    def click_box(self, box, relative_x=0.5, relative_y=0.5, after_sleep=0, **kwargs):
        self.clicked.append((box, relative_x, self.clock.t))
        self.clock.t += after_sleep
        if self.on_click is not None:
            self.on_click(self, len(self.clicked))

    def wait_until(self, condition, time_out=0, settle_time=-1, raise_if_not_found=False, **_kw):
        limit = time_out if time_out and time_out > 0 else 30
        start = self.clock.t
        while self.clock.t - start <= limit + 1e-9:
            result = condition()
            if result:
                return result
            self.clock.t += 0.25
        if raise_if_not_found:
            raise AssertionError('wait_until timeout in fake task')
        return None


class RechallengeClickVerifyTest(unittest.TestCase):
    """镜像 do_run 点「重新挑战」后的复核重试（v3.0.2；群友 2026-12-26 挂机被一次空点击停掉）。"""

    def setUp(self):
        self.clock = _RechallengeClock()
        patcher = mock.patch.object(combat_tasks, 'time', self.clock)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _verify(self, fake):
        combat_tasks.FarmEchoTask.rechallenge_click_verify(fake)
        return fake

    def test_effective_click_does_not_reclick(self):
        fake = _RechallengeFake(self.clock)
        fake.accept_click(delay=4.0)          # 基础层那一次点击已生效：弹窗关闭、4s 后回队伍
        self._verify(fake)
        self.assertEqual(fake.clicked, [])

    def test_swallowed_click_is_reclicked_with_fresh_box(self):
        def on_click(fake, n):
            fake.accept_click(delay=4.0)

        fake = _RechallengeFake(self.clock, on_click)
        self._verify(fake)
        self.assertEqual(len(fake.clicked), 1)
        box, relative_x, _t = fake.clicked[0]
        self.assertEqual(relative_x, 2)
        self.assertEqual(box.seq, 2)          # seq1=复核用的读帧，重点前重新 find_one 取的新框 seq2

    def test_swallowed_twice_caps_at_three_total_clicks(self):
        fake = _RechallengeFake(self.clock, lambda fake, n: None)
        self._verify(fake)
        # 基础层 1 次 + 复核最多 2 次 = 总共 3 次；不会无限重试
        self.assertEqual(len(fake.clicked), 2)
        self.assertLess(self.clock.t - 500.0, 30.0)

    def test_loading_after_click_returns_without_reclick(self):
        # 点击生效、弹窗消失，但加载较慢（先不是 in_team）：宽限期后判 'loading' 直接交回，
        # 后续由镜像的 wait_in_team_and_world(120) 接着等
        fake = _RechallengeFake(self.clock)
        fake.dialog_open = False
        fake.loaded = True
        fake.load_at = self.clock.t + 30.0
        self._verify(fake)
        self.assertEqual(fake.clicked, [])

    def test_wait_click_feature_only_verifies_rechallenge_click(self):
        task = object.__new__(combat_tasks.FarmEchoTask)
        with mock.patch.object(CocoFarmEchoTask, 'wait_click_feature', return_value=True) as base_click, \
                mock.patch.object(combat_tasks.FarmEchoTask, 'rechallenge_click_verify') as verify:
            self.assertTrue(task.wait_click_feature('claim_cancel_button_hcenter_vcenter',
                                                    relative_x=2, settle_time=1))
            verify.assert_called_once_with()
            verify.reset_mock()
            task.wait_click_feature('claim_cancel_button_hcenter_vcenter', relative_x=0.5)
            task.wait_click_feature('pick_up_f_hcenter_vcenter', relative_x=2)
            verify.assert_not_called()
            base_click.return_value = False
            task.wait_click_feature('claim_cancel_button_hcenter_vcenter', relative_x=2)
            verify.assert_not_called()



class EchoPickupFake:
    """刷4C 声骸拾取（v3.0.5）用到的接口。"""
    ECHO_PICK_AFTER_F_SLEEP = combat_tasks.FarmEchoTask.ECHO_PICK_AFTER_F_SLEEP
    ECHO_CLAIM_CHECK_TIMEOUT = combat_tasks.FarmEchoTask.ECHO_CLAIM_CHECK_TIMEOUT
    COMBAT_ECHO_PICK_INTERVAL = combat_tasks.FarmEchoTask.COMBAT_ECHO_PICK_INTERVAL
    _press_echo_f = combat_tasks.FarmEchoTask._press_echo_f
    _try_pick_echo_during_combat = combat_tasks.FarmEchoTask._try_pick_echo_during_combat
    on_combat_check = combat_tasks.FarmEchoTask.on_combat_check

    def __init__(self, walk_result=True, f_box=object(), claim=False, find_f=False, absorb='ABSORB_RE'):
        self.absorb = absorb
        self.walk_result = walk_result
        self.f_box = f_box
        self.claim = claim
        self.find_f = find_f
        self.calls = []
        self.drops = []

    def absorb_echo_text(self):
        return self.absorb

    def walk_until_f(self, **kwargs):
        self.calls.append(('walk_until_f', kwargs))
        return self.walk_result

    def pick_f(self, handle_claim=True):
        self.calls.append(('pick_f', handle_claim))
        return 'PICKED'

    def find_f_with_text(self, target_text=None):
        self.calls.append(('find_f_with_text', target_text))
        return object() if self.find_f else None

    def find_one(self, name=None, **kwargs):
        self.calls.append(('find_one', name, kwargs))
        return self.f_box

    @property
    def f_search_box(self):
        return 'F_BOX'

    def send_key(self, key, **kwargs):
        self.calls.append(('send_key', key, kwargs))

    def wait_until(self, condition, raise_if_not_found=False, time_out=0):
        self.calls.append(('wait_until', condition, time_out))
        return True if self.claim else None

    def sleep(self, t):
        self.calls.append(('sleep', t))

    def has_claim(self):
        return self.claim

    def incr_drop(self, dropped):
        self.drops.append(dropped)

    def in_realm_check(self, time_threshold):
        self.calls.append(('in_realm_check', time_threshold))


class EchoPickupSpeedTest(unittest.TestCase):
    """刷4C 声骸拾取（v3.0.5；群友 2026-12-28 日志：梦魇声骸几秒自动刷新 BOSS）。"""

    def test_walk_find_echo_stays_upstream_backward_first(self):
        # 不再覆写：沿用镜像原版 walk_find_echo（先退 1s → 再进 3s），方向覆盖不退化
        self.assertNotIn('walk_find_echo', combat_tasks.FarmEchoTask.__dict__)
        fake = EchoPickupFake(walk_result=True)
        result = combat_tasks.FarmEchoTask.walk_find_echo(fake, backward_time=1, time_out=3)
        self.assertEqual(result, 'PICKED')
        self.assertEqual(fake.calls[0], ('walk_until_f', {
            'time_out': 3, 'backward_time': 1, 'target_text': 'ABSORB_RE',
            'raise_if_not_found': False, 'check_combat': True}))
        self.assertEqual(fake.calls[1], ('pick_f', True))

    def test_walk_find_echo_defaults_backward_then_forward(self):
        fake = EchoPickupFake(walk_result=False)
        self.assertIsNone(combat_tasks.FarmEchoTask.walk_find_echo(fake))
        self.assertEqual(fake.calls[0][1]['backward_time'], 1)
        self.assertEqual(fake.calls[0][1]['time_out'], 3)
        self.assertFalse([c for c in fake.calls if c[0] == 'pick_f'])

    def test_combat_pickup_absorbs_when_prompt_visible(self):
        fake = EchoPickupFake(find_f=True, claim=False)
        result = combat_tasks.FarmEchoTask._try_pick_echo_during_combat(fake)
        self.assertTrue(result)
        self.assertEqual(fake.calls[0], ('find_f_with_text', 'ABSORB_RE'))
        self.assertIn(('send_key', 'f', {'after_sleep': 0.2}), fake.calls)
        self.assertIn(('wait_until', fake.has_claim, 0.4), fake.calls)
        self.assertEqual(fake.drops, [True])

    def test_combat_pickup_ignores_when_no_prompt(self):
        fake = EchoPickupFake(find_f=False)
        self.assertFalse(combat_tasks.FarmEchoTask._try_pick_echo_during_combat(fake))
        self.assertFalse([c for c in fake.calls if c[0] == 'send_key'])
        self.assertEqual(fake.drops, [])

    def test_combat_pickup_throttles_half_second(self):
        fake = EchoPickupFake(find_f=True, claim=False)
        self.assertTrue(combat_tasks.FarmEchoTask._try_pick_echo_during_combat(fake))
        calls_after_first = len(fake.calls)
        self.assertFalse(combat_tasks.FarmEchoTask._try_pick_echo_during_combat(fake))
        self.assertEqual(len(fake.calls), calls_after_first)
        fake._combat_echo_pick_at -= 0.6
        self.assertTrue(combat_tasks.FarmEchoTask._try_pick_echo_during_combat(fake))
        self.assertEqual(fake.drops, [True, True])

    def test_combat_pickup_skips_unknown_language(self):
        fake = EchoPickupFake(find_f=True, absorb=None)
        self.assertFalse(combat_tasks.FarmEchoTask._try_pick_echo_during_combat(fake))
        self.assertFalse([c for c in fake.calls if c[0] == 'find_f_with_text'])
        self.assertFalse([c for c in fake.calls if c[0] == 'send_key'])

    def test_combat_pickup_claim_dialog_not_counted(self):
        fake = EchoPickupFake(find_f=True, claim=True)
        self.assertFalse(combat_tasks.FarmEchoTask._try_pick_echo_during_combat(fake))
        self.assertIn(('send_key', 'esc', {}), fake.calls)
        self.assertEqual(fake.drops, [])

    def test_on_combat_check_runs_pickup_then_realm_check(self):
        fake = EchoPickupFake(find_f=False)
        self.assertTrue(combat_tasks.FarmEchoTask.on_combat_check(fake))
        self.assertEqual(fake.calls[0], ('find_f_with_text', 'ABSORB_RE'))
        self.assertEqual(fake.calls[1], ('in_realm_check', 20))

    def test_pick_f_short_press_and_quick_claim_check(self):
        fake = EchoPickupFake(claim=False)
        result = combat_tasks.FarmEchoTask.pick_f(fake, handle_claim=True)
        self.assertTrue(result)
        self.assertIn(('send_key', 'f', {'after_sleep': 0.2}), fake.calls)
        wait = [c for c in fake.calls if c[0] == 'wait_until'][0]
        self.assertEqual(wait[1], fake.has_claim)
        self.assertEqual(wait[2], 0.4)
        self.assertFalse([c for c in fake.calls if c[0] == 'sleep'])

    def test_pick_f_claim_dialog_still_handled(self):
        fake = EchoPickupFake(claim=True)
        result = combat_tasks.FarmEchoTask.pick_f(fake, handle_claim=True)
        self.assertIsNone(result)
        self.assertIn(('send_key', 'esc', {}), fake.calls)
        self.assertEqual([c for c in fake.calls if c[0] == 'sleep'], [('sleep', 0.5), ('sleep', 0.5)])

    def test_pick_f_no_prompt_returns_none_without_pressing(self):
        fake = EchoPickupFake(f_box=None)
        result = combat_tasks.FarmEchoTask.pick_f(fake, handle_claim=True)
        self.assertIsNone(result)
        self.assertFalse([c for c in fake.calls if c[0] == 'send_key'])

    def test_pick_f_without_claim_check(self):
        fake = EchoPickupFake()
        result = combat_tasks.FarmEchoTask.pick_f(fake, handle_claim=False)
        self.assertTrue(result)
        self.assertFalse([c for c in fake.calls if c[0] == 'wait_until'])

    def test_pick_echo_uses_short_press(self):
        fake = EchoPickupFake(find_f=True, claim=False)
        result = combat_tasks.FarmEchoTask.pick_echo(fake)
        self.assertTrue(result)
        self.assertIn(('find_f_with_text', 'ABSORB_RE'), fake.calls)
        self.assertIn(('send_key', 'f', {'after_sleep': 0.2}), fake.calls)
        self.assertIn(('wait_until', fake.has_claim, 0.4), fake.calls)


if __name__ == '__main__':
    unittest.main()
