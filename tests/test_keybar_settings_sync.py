"""首页悬浮按键框卡片 → 宿主设置页「游戏」控件即时同步单测（无需真实 Qt）。"""
import os
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from coco_src.keybar_settings import find_setting_widgets, sync_setting_widgets


class _Signal:
    def __init__(self):
        self.emitted = []

    def emit(self, value):
        self.emitted.append(value)


class _Widget:
    def __init__(self, config, fail=False):
        self.config = config
        self.fail = fail
        self.update_calls = 0
        self.value_changed = _Signal()

    def update_value(self):
        self.update_calls += 1
        if self.fail:
            raise RuntimeError('boom')


class _Section:
    def __init__(self, widgets):
        self.config_widget_by_key = widgets


class RunCleanupKeybarSyncTest(unittest.TestCase):

    def test_sync_updates_widget_and_emits_current_value(self):
        cfg = {'悬浮按键框': False}
        widget = _Widget(cfg)
        page = SimpleNamespace(sections=[_Section({'悬浮按键框': widget})])
        synced = sync_setting_widgets(('悬浮按键框',), page=page)
        self.assertEqual(synced, ['悬浮按键框'])
        self.assertEqual(widget.update_calls, 1)
        self.assertEqual(widget.value_changed.emitted, [False])

    def test_find_widget_across_sections_and_ignore_missing(self):
        place = _Widget({'按键框位置': '下方'})
        page = SimpleNamespace(sections=[
            _Section({'其他': object()}),
            _Section({'按键框位置': place}),
            _Section({}),
        ])
        found = find_setting_widgets(page, ('悬浮按键框', '按键框位置'))
        self.assertEqual(list(found), ['按键框位置'])
        self.assertIs(found['按键框位置'], place)
        synced = sync_setting_widgets(('悬浮按键框', '按键框位置'), page=page)
        self.assertEqual(synced, ['按键框位置'])
        self.assertEqual(place.value_changed.emitted, ['下方'])

    def test_lazy_settings_page_not_built_is_not_forced(self):
        from ok import og
        called = []
        tab = SimpleNamespace(is_built=lambda: False, page=lambda: called.append('built'))
        old = getattr(og, 'main_window', None)
        og.main_window = SimpleNamespace(setting_tab=tab)
        try:
            self.assertEqual(sync_setting_widgets(('悬浮按键框',)), [])
        finally:
            og.main_window = old
        self.assertEqual(called, [])  # 没建过设置页不去强制创建

    def test_broken_widget_is_swallowed(self):
        widget = _Widget({'悬浮按键框': True}, fail=True)
        page = SimpleNamespace(sections=[_Section({'悬浮按键框': widget})])
        logs = []
        logger = SimpleNamespace(debug=lambda msg: logs.append(msg))
        self.assertEqual(sync_setting_widgets(('悬浮按键框',), page=page, logger=logger), [])
        self.assertEqual(len(logs), 1)

    def test_home_tab_writes_sync_setting_page(self):
        source = (Path(__file__).resolve().parent.parent / 'HomeTab.py').read_text(encoding='utf-8')
        self.assertIn("self._sync_keybar_setting('悬浮按键框')", source)
        self.assertIn("self._sync_keybar_setting('按键框位置')", source)
        self.assertIn('from coco_src.keybar_settings import sync_setting_widgets', source)


if __name__ == '__main__':
    unittest.main()
