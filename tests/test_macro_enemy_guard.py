"""工坊宏/打本「场上长时间没怪还空挥」框架兜底 + 发行包默认关闭行为回归测试。

覆盖 (OKWW-GB 适配):
- CombatCheck._tick_macro_enemy_guard / enemy_visible / _mark_macro_no_enemy_idle / abort_macro_no_enemy
- BaseCombatTask.do_check_in_combat 打本(深蓝/矩阵/海墟) idle 等下一波或结算, 非打本按脱战收手
- BaseCombatTask.stop_after_fight 宏按键前判定无怪抛 NotInCombatException
- BaseChar.perform 在 idle 状态跳过角色代码(不空挥)
- 跑轴记录 AxisRecorderTask 默认关闭
"""
import time
import unittest
from types import SimpleNamespace
from unittest import mock

from coco_src.combat import CombatCheck as cc_mod
from coco_src.combat.CombatCheck import CombatCheck, MACRO_NO_ENEMY_ABORT, MACRO_IDLE_HUD_GONE_LIMIT
from coco_src.task.BaseCombatTask import BaseCombatTask, NotInCombatException


class FakeScene:
    def __init__(self):
        self._in_combat = None

    def in_combat(self):
        return self._in_combat

    def set_in_combat(self):
        self._in_combat = True
        return True

    def set_not_in_combat(self):
        self._in_combat = False
        return False

    def reset_abyss_start(self):
        pass


class FakeTask(BaseCombatTask):
    """借 BaseCombatTask 的 super() 解析；不跑 __init__，状态由 make_check 填。"""


class FakeBox:
    def scale(self, *args, **kwargs):
        return self


def make_check(enemy=False, hud=True, remaining=30.0):
    c = object.__new__(FakeTask)
    c.scene = FakeScene()
    c.out_of_combat_reason = ''
    c.cds = {}
    c._in_combat = True
    c.skip_combat_check = False
    c.boss_lv_mask = None
    c.boss_lv_template = None
    c._in_liberation = False
    c._last_liberation = 0
    c.has_count_down = False
    c.last_out_of_combat_time = 0
    c.boss_lv_box = None
    c.boss_health = None
    c.boss_health_box = None
    c.last_in_realm_not_combat = 0
    c.has_lavitator = False
    c.can_break = False
    c.esc_count = 0
    c._f_grace_since = -1.0
    c._end_seen_since = 0.0
    c._macro_enemy_seen_at = 0.0
    c._macro_enemy_checked_at = 0.0
    c._macro_enemy_idle = False
    c._macro_idle_hud_gone_at = 0.0
    c._abyss_combat_active = False
    c._abyss_force_combat_until = 0
    c._abyss_timer_checked_at = 0
    c._abyss_timer_value = None
    c._team_check_at = 0.0
    c._team_change_streak = 0
    c._team_change_sig = None
    c._team_check_in_progress = False
    c._result_seen = False
    c.logs = []
    c.log_info = c.logs.append
    c.state = SimpleNamespace(enemy=enemy, hud=hud, remaining=remaining)
    c.enemy_visible = lambda: c.state.enemy
    c.in_team = lambda *a, **k: (c.state.hud, 0, 3)
    c.keep_target_locked = lambda: None
    c.get_abyss_remaining_time = lambda *a, **k: c.state.remaining
    return c


class EnemyVisibleTest(unittest.TestCase):

    def _fake(self):
        c = object.__new__(CombatCheck)
        c.boxes = {}
        c.find_best_match_in_box = lambda box, names, threshold=0.6: c.match
        c.check_health_bar = lambda: False
        c.boss_still_alive = lambda: False
        c.get_target_names = lambda: ('has_target', 'no_target')
        c.is_browser = lambda: False
        c.allow_target_box_short_combat_check = lambda: False
        c.get_box_by_name = lambda name: FakeBox()
        c.match = None
        return c

    def test_health_bar_or_boss_means_visible(self):
        c = self._fake()
        c.check_health_bar = lambda: True
        self.assertTrue(CombatCheck.enemy_visible(c))

    def test_no_health_no_target_box_means_not_visible(self):
        c = self._fake()
        self.assertFalse(CombatCheck.enemy_visible(c))

    def test_has_target_box_means_visible_and_no_target_not(self):
        c = self._fake()
        c.match = SimpleNamespace(name='has_target')
        self.assertTrue(CombatCheck.enemy_visible(c))
        c.match = SimpleNamespace(name='no_target')
        self.assertFalse(CombatCheck.enemy_visible(c))

    def test_ocr_error_treated_as_visible_not_false_abort(self):
        c = self._fake()
        c.check_health_bar = mock.Mock(side_effect=RuntimeError('ocr'))
        self.assertTrue(CombatCheck.enemy_visible(c))


class MacroEnemyGuardTest(unittest.TestCase):

    def test_does_not_check_without_macro_skip_or_abyss_guard(self):
        c = make_check(enemy=False)
        c.skip_combat_check = False
        c._abyss_combat_active = False
        calls = []
        c.enemy_visible = lambda: calls.append(1) or False
        self.assertFalse(CombatCheck._tick_macro_enemy_guard(c))
        self.assertEqual(calls, [])

    def test_rate_limited_within_half_second(self):
        c = make_check(enemy=False)
        c.skip_combat_check = True
        c._macro_enemy_seen_at = time.time() - 99
        c._macro_enemy_checked_at = time.time()
        calls = []
        c.enemy_visible = lambda: calls.append(1) or False
        self.assertFalse(CombatCheck._tick_macro_enemy_guard(c))
        self.assertEqual(calls, [])

    def test_first_sighting_starts_timer_then_times_out_after_5s(self):
        c = make_check(enemy=False)
        c.skip_combat_check = True
        # 第一下只记「从这一刻起没怪」, 不立刻判死
        self.assertFalse(CombatCheck._tick_macro_enemy_guard(c))
        self.assertGreater(c._macro_enemy_seen_at, 0)
        # 把首次见到没怪的时刻拨到 5 秒前 → 正好超时
        c._macro_enemy_checked_at = 0
        c._macro_enemy_seen_at = time.time() - MACRO_NO_ENEMY_ABORT - 0.1
        self.assertTrue(CombatCheck._tick_macro_enemy_guard(c))
        self.assertGreaterEqual(MACRO_NO_ENEMY_ABORT, 5.0)

    def test_enemy_seen_resets_timer(self):
        c = make_check(enemy=True)
        c.skip_combat_check = True
        c._macro_enemy_checked_at = 0
        self.assertFalse(CombatCheck._tick_macro_enemy_guard(c))
        self.assertAlmostEqual(c._macro_enemy_seen_at, time.time(), delta=0.5)

    def test_hud_absent_does_not_count_no_enemy_time(self):
        c = make_check(enemy=False, hud=False)
        c.skip_combat_check = True
        c._macro_enemy_seen_at = time.time() - 30
        c._macro_enemy_checked_at = 0
        self.assertFalse(CombatCheck._tick_macro_enemy_guard(c))
        self.assertAlmostEqual(c._macro_enemy_seen_at, time.time(), delta=0.5)

    def test_liberation_skips_guard(self):
        c = make_check(enemy=False)
        c.skip_combat_check = True
        c._in_liberation = True
        c._macro_enemy_seen_at = time.time() - 30
        c._macro_enemy_checked_at = 0
        self.assertFalse(CombatCheck._tick_macro_enemy_guard(c))

    def test_abyss_active_alone_ticks_guard_even_without_task_skip(self):
        c = make_check(enemy=False)
        c.skip_combat_check = False
        c._abyss_combat_active = True
        c._macro_enemy_checked_at = 0
        c._macro_enemy_seen_at = time.time() - MACRO_NO_ENEMY_ABORT - 0.1
        self.assertTrue(CombatCheck._tick_macro_enemy_guard(c))

    def test_mark_idle_in_overworld_clears_combat(self):
        c = make_check(enemy=False)
        c.skip_combat_check = True
        c._in_combat = True
        c.scene.set_in_combat()
        c._macro_enemy_seen_at = time.time() - 5.2
        c._macro_enemy_checked_at = 0
        self.assertTrue(CombatCheck._tick_macro_enemy_guard(c))
        CombatCheck._mark_macro_no_enemy_idle(c)
        self.assertTrue(c._macro_enemy_idle)
        self.assertFalse(c._in_combat)
        self.assertFalse(c.skip_combat_check)
        self.assertFalse(c._abyss_combat_active)
        self.assertFalse(c.scene.in_combat())
        self.assertTrue(any('宏收手' in line for line in c.logs))

    def test_mark_idle_in_abyss_keeps_combat_wait_state(self):
        c = make_check(enemy=False)
        c.skip_combat_check = True
        c._abyss_combat_active = True
        c._abyss_force_combat_until = 0
        c._macro_enemy_seen_at = time.time() - 5.2
        c._macro_enemy_checked_at = 0
        CombatCheck._mark_macro_no_enemy_idle(c)
        self.assertTrue(c._macro_enemy_idle)
        self.assertTrue(c._abyss_combat_active)
        self.assertTrue(c._in_combat)
        self.assertTrue(c.scene.in_combat())

    def test_enemy_reappears_clears_idle_and_logs_resume(self):
        c = make_check(enemy=False)
        c.skip_combat_check = True
        c._macro_enemy_seen_at = time.time() - 5.2
        c._macro_enemy_checked_at = 0
        CombatCheck._mark_macro_no_enemy_idle(c)
        c._macro_enemy_checked_at = 0
        c.state.enemy = True
        self.assertFalse(CombatCheck._tick_macro_enemy_guard(c))
        self.assertFalse(c._macro_enemy_idle)
        self.assertTrue(any('恢复' in line for line in c.logs))

    def test_abort_raises_not_in_combat_after_mark(self):
        c = make_check(enemy=False)
        c.skip_combat_check = True
        c._in_combat = True
        c._macro_enemy_seen_at = time.time() - 5.2
        c._macro_enemy_checked_at = 0
        with self.assertRaises(NotInCombatException):
            CombatCheck.abort_macro_no_enemy(c)
        self.assertTrue(c._macro_enemy_idle)
        self.assertFalse(c._in_combat)


class BaseCombatTaskIdleTest(unittest.TestCase):

    def _base_do_check(self, c, target=False):
        return BaseCombatTask.do_check_in_combat(c, target)

    def test_abyss_idle_keeps_loop_without_running_macro(self):
        c = make_check(enemy=False, hud=True)
        c._macro_enemy_idle = True
        c._abyss_combat_active = True
        c._in_combat = True
        c._macro_enemy_checked_at = time.time()
        self.assertTrue(self._base_do_check(c))
        self.assertTrue(c._macro_enemy_idle)

    def test_abyss_idle_then_enemy_returns_exits_idle_branch(self):
        c = make_check(enemy=True, hud=True, remaining=25.0)
        c._macro_enemy_idle = True
        c._abyss_combat_active = True
        c._in_combat = True
        c._macro_enemy_checked_at = 0
        self.assertTrue(self._base_do_check(c))
        self.assertFalse(c._macro_enemy_idle)
        self.assertTrue(c._abyss_combat_active)

    def test_overworld_idle_resets_to_false_via_combat_check(self):
        c = make_check(enemy=False, hud=True)
        c._macro_enemy_idle = True
        c._in_combat = True
        c._macro_enemy_checked_at = time.time()
        res = self._base_do_check(c)
        self.assertFalse(res)
        self.assertFalse(c._macro_enemy_idle)
        self.assertIn('长时间没怪', c.out_of_combat_reason)

    def test_abyss_result_screen_recognized_by_fight_over(self):
        c = make_check(enemy=False, hud=False)
        c._macro_enemy_idle = True
        c._abyss_combat_active = True
        c._macro_enemy_checked_at = time.time()
        c.fight_over = lambda: True
        res = self._base_do_check(c)
        self.assertFalse(res)
        self.assertTrue(c._result_seen)
        self.assertFalse(c._macro_enemy_idle)

    def test_abyss_result_screen_waits_then_gives_up(self):
        c = make_check(enemy=False, hud=False)
        c._macro_enemy_idle = True
        c._abyss_combat_active = True
        c._macro_enemy_checked_at = time.time()
        c.fight_over = lambda: False
        self.assertTrue(self._base_do_check(c))
        self.assertGreater(c._macro_idle_hud_gone_at, 0)
        c._macro_idle_hud_gone_at = time.monotonic() - MACRO_IDLE_HUD_GONE_LIMIT - 0.1
        res = self._base_do_check(c)
        self.assertFalse(res)
        self.assertFalse(c._macro_enemy_idle)

    def test_stop_after_fight_aborts_macro_when_no_enemy(self):
        c = make_check(enemy=False)
        c.skip_combat_check = True
        c._in_combat = True
        c._macro_enemy_seen_at = time.time() - 5.2
        c._macro_enemy_checked_at = 0
        with self.assertRaises(NotInCombatException):
            BaseCombatTask.stop_after_fight(c)
        self.assertTrue(c._macro_enemy_idle)

    def test_stop_after_fight_noop_outside_macro(self):
        c = make_check(enemy=False)
        c.skip_combat_check = False
        c._abyss_combat_active = False
        c._in_combat = True
        c._macro_enemy_seen_at = time.time() - 20
        c._macro_enemy_checked_at = 0
        self.assertIsNone(BaseCombatTask.stop_after_fight(c))


class BaseCharIdlePerformTest(unittest.TestCase):

    def test_perform_skips_character_code_when_macro_idle(self):
        from coco_src.char import BaseChar as bc_mod
        c = object.__new__(bc_mod.BaseChar)
        c.task = SimpleNamespace(macro_enemy_idle=True)
        c.native_perform = mock.Mock(side_effect=AssertionError('character code must not run'))
        with mock.patch.object(bc_mod, 'time') as fake_time:
            c.perform()
        fake_time.sleep.assert_called_once_with(0.2)
        c.native_perform.assert_not_called()


class AxisRecorderDefaultOffTest(unittest.TestCase):

    def test_axis_recorder_task_defaults_disabled(self):
        from coco_src.recorder.AxisRecorder import AxisRecorderTask
        task = AxisRecorderTask(mock.MagicMock(), mock.MagicMock())
        self.assertIs(task.default_config.get('_enabled'), False)
        self.assertEqual(task.name, '跑轴记录')


if __name__ == '__main__':
    unittest.main()
