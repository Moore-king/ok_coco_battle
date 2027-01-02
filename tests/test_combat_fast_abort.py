"""v3.0.9 重开 / 暂停菜单快速刹停：ESC 暂停菜单与加载黑屏时立即收手并清空角色实例。

跑法（QT_QPA_PLATFORM=offscreen，PYTHONPATH 指向插件本体 + 本目录 + 宿主 working）：
    cd OKWW-GB/ok-ww/data/apps/ok-ww/working
    PYTHONPATH="<...>/ok_import/ok_coco_battle;<...>/ok_coco_battle/tests;<working>" \
        <python> -m unittest test_combat_fast_abort
"""
import time
import unittest
from types import SimpleNamespace
from unittest import mock

import numpy as np

from coco_src import combat_tasks as ct
from coco_src.task.AutoCombatTask import AutoCombatTask as CocoAutoCombatTask
from coco_src.task.BaseCombatTask import NotInCombatException


def make_fake_task(**extra):
    calls = []

    class FakeTask:
        _in_combat = True
        _gb_abort_combat = False
        _gb_abort_reason = ''
        _gb_esc_check_pending = False
        _gb_esc_check_at = 0.0
        _gb_self_esc_down = False
        _gb_self_esc_until = 0.0
        paused = False
        chars = ['old']
        freeze_durations = [1.0]

        def __init__(self):
            for k, v in extra.items():
                setattr(self, k, v)

        def log_info(self, *args, **kwargs):
            calls.append(('log_info', args))

        def reset_auto_combat(self, reason):
            calls.append(('reset_auto_combat', reason))
            self._in_combat = False
            self.chars = [None, None, None]
            self.freeze_durations = []

        def in_team(self):
            return (True, 0, 3)

        def is_game_foreground(self):
            return True

    task = FakeTask()
    task.calls = calls
    return task


class FastAbortHelperTest(unittest.TestCase):

    def test_black_frame_sampling(self):
        self.assertTrue(ct._gb_is_black_frame(np.zeros((64, 64, 3), dtype=np.uint8)))
        self.assertFalse(ct._gb_is_black_frame(np.full((64, 64, 3), 30, dtype=np.uint8)))
        self.assertFalse(ct._gb_is_black_frame(np.zeros((16, 16, 3), dtype=np.uint8)))
        self.assertFalse(ct._gb_is_black_frame(None))

    def test_watcher_esc_edge_only_in_combat_foreground_unpaused(self):
        w = ct._GbAbortWatcher()
        task = make_fake_task()
        self.assertTrue(w.on_esc_sample(True, False, task))
        self.assertTrue(task._gb_esc_check_pending)
        # 按住不放不重复触发 / 不刷新时间
        old_at = task._gb_esc_check_at
        task._gb_esc_check_pending = False
        w.on_esc_sample(True, True, task)
        self.assertFalse(task._gb_esc_check_pending)
        w.on_esc_sample(False, True, task)
        # 不在战斗 / 不在前台 / 暂停中都不挂标记
        task._in_combat = False
        w.on_esc_sample(True, False, task)
        self.assertFalse(task._gb_esc_check_pending)
        task._in_combat = True
        task.is_game_foreground = lambda: False
        w.on_esc_sample(True, False, task)
        self.assertFalse(task._gb_esc_check_pending)
        task.is_game_foreground = lambda: True
        task.paused = True
        w.on_esc_sample(True, False, task)
        self.assertFalse(task._gb_esc_check_pending)
        self.assertLessEqual(abs(task._gb_esc_check_at - old_at), 1.0)

    def test_self_sent_esc_ignored(self):
        w = ct._GbAbortWatcher()
        task = make_fake_task()
        ct._gb_note_self_esc(task, 0.02)
        w.on_esc_sample(True, False, task)
        self.assertFalse(task._gb_esc_check_pending)
        ct._gb_note_self_esc(task)
        self.assertTrue(ct._gb_self_esc_active(task))
        ct._gb_note_self_esc_up(task)
        self.assertFalse(task._gb_self_esc_down)
        task._gb_self_esc_until = 0.0
        w.on_esc_sample(True, False, task)
        self.assertTrue(task._gb_esc_check_pending)

    def test_esc_pending_waits_for_settle_then_checks_team_hud(self):
        # 未到 0.15s：不判、不消耗
        task = make_fake_task(_gb_esc_check_pending=True, _gb_esc_check_at=time.time() - 0.05)
        self.assertFalse(ct._gb_fast_abort_check(task))
        self.assertTrue(task._gb_esc_check_pending)
        # 到点且队伍 HUD 消失（暂停菜单）：收手 + 抛脱战 + 清空角色
        task = make_fake_task(_gb_esc_check_pending=True, _gb_esc_check_at=time.time() - 0.30)
        task.in_team = lambda: (False, None, 0)
        with self.assertRaises(NotInCombatException):
            ct._gb_fast_abort_check(task)
        self.assertFalse(task._gb_esc_check_pending)
        self.assertEqual(task.chars, [None, None, None])
        self.assertEqual(task.freeze_durations, [])
        self.assertTrue(any(c[0] == 'reset_auto_combat' and 'pause menu' in c[1] for c in task.calls))

    def test_esc_pending_cleared_when_team_hud_visible(self):
        task = make_fake_task(_gb_esc_check_pending=True, _gb_esc_check_at=time.time() - 0.30)
        self.assertFalse(ct._gb_fast_abort_check(task))
        self.assertFalse(task._gb_esc_check_pending)
        self.assertEqual(task.calls, [])

    def test_esc_pending_expires_after_window(self):
        task = make_fake_task(_gb_esc_check_pending=True, _gb_esc_check_at=time.time() - 5.0)
        task.in_team = lambda: (False, None, 0)
        self.assertFalse(ct._gb_fast_abort_check(task))
        self.assertFalse(task._gb_esc_check_pending)
        self.assertEqual(task.calls, [])

    def test_black_abort_flag_resets_and_raises(self):
        task = make_fake_task(_gb_abort_combat=True, _gb_abort_reason='loading screen')
        with self.assertRaises(NotInCombatException):
            ct._gb_fast_abort_check(task)
        self.assertFalse(task._gb_abort_combat)
        self.assertEqual(task._gb_abort_reason, '')
        self.assertEqual(task.chars, [None, None, None])
        self.assertTrue(any(c[0] == 'reset_auto_combat' and 'loading screen' in c[1] for c in task.calls))

    def test_poll_black_requires_sustained_dark_frames(self):
        w = ct._GbAbortWatcher()
        executor = SimpleNamespace(_last_frame=np.zeros((64, 64, 3), dtype=np.uint8), paused=False)
        task = make_fake_task(executor=executor)
        t0 = 100.0
        self.assertEqual(w.poll_black(task, t0, 0.0), t0)
        self.assertEqual(w.poll_black(task, t0 + 0.20, t0), t0)
        self.assertFalse(task._gb_abort_combat)
        self.assertEqual(w.poll_black(task, t0 + 0.40, t0), 0.0)
        self.assertTrue(task._gb_abort_combat)
        # 亮屏 / 不在战斗 / 暂停时不计时
        task2 = make_fake_task(executor=executor)
        executor._last_frame = np.full((64, 64, 3), 50, dtype=np.uint8)
        self.assertEqual(w.poll_black(task2, t0, t0), 0.0)
        task3 = make_fake_task(executor=executor)
        task3._in_combat = False
        self.assertEqual(w.poll_black(task3, t0, t0), 0.0)

    def test_bridge_overrides_and_run_auto_combat_clears_chars(self):
        self.assertIsNot(ct.AutoCombatTask.sleep, CocoAutoCombatTask.sleep)
        self.assertIsNot(ct.AutoCombatTask.next_frame, CocoAutoCombatTask.next_frame)
        self.assertIsNot(ct.AutoCombatTask.run_auto_combat, CocoAutoCombatTask.run_auto_combat)
        fake = object.__new__(ct.AutoCombatTask)
        fake.chars = ['a', 'b', 'c']
        fake.freeze_durations = [2.0]
        fake._gb_abort_combat = True
        fake._gb_abort_reason = 'x'
        fake._gb_esc_check_pending = True
        fake._gb_esc_check_at = 123.0
        with mock.patch.object(CocoAutoCombatTask, 'run_auto_combat', return_value=True), \
                mock.patch.object(ct, '_gb_ensure_watcher', lambda task: None):
            self.assertTrue(fake.run_auto_combat())
        self.assertEqual(fake.chars, [None, None, None])
        self.assertEqual(fake.freeze_durations, [])
        self.assertFalse(fake._gb_abort_combat)
        self.assertFalse(fake._gb_esc_check_pending)

    def test_bridge_send_key_tracks_self_esc_only(self):
        fake = object.__new__(ct.AutoCombatTask)
        fake._gb_self_esc_down = False
        fake._gb_self_esc_until = 0.0
        with mock.patch.object(CocoAutoCombatTask, 'send_key', lambda self, key, *a, **kw: 'sent'), \
                mock.patch.object(CocoAutoCombatTask, 'send_key_down', lambda self, key, *a, **kw: 'down'), \
                mock.patch.object(CocoAutoCombatTask, 'send_key_up', lambda self, key, *a, **kw: 'up'):
            self.assertEqual(ct.AutoCombatTask.send_key(fake, 'f', 0.02), 'sent')
            self.assertFalse(ct._gb_self_esc_active(fake))
            self.assertEqual(ct.AutoCombatTask.send_key(fake, 'esc', 0.02), 'sent')
            self.assertTrue(ct._gb_self_esc_active(fake))
            fake._gb_self_esc_until = 0.0
            self.assertEqual(ct.AutoCombatTask.send_key_down(fake, 'esc'), 'down')
            self.assertTrue(fake._gb_self_esc_down)
            self.assertEqual(ct.AutoCombatTask.send_key_up(fake, 'esc'), 'up')
            self.assertFalse(fake._gb_self_esc_down)


if __name__ == '__main__':
    unittest.main()
