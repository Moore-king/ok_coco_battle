"""宿主契约冒烟（OKWW-GB 升级 ok-ww 上游后先跑这套）。

验证 ok_coco_battle / 工坊依赖的 OKWW-GB 宿主扩展点仍在且行为符合约定：
- `ok.core.plugins` 战斗提供者注册表（register_combat_provider/get_combat_providers/unregister）
- `TaskManager` 的 provider 同步钩子与插件卸载入口
- 插件启停开关 / import_plugin_class 接口
- 宿主配置表单 `ConfigForm` 支持 `config_type[key] = {'hidden': True}`（v3.0.1 隐藏旧序号项）
- 插件任务页 `ImportedTaskTab` 不列重复的分组页签（host_patches tasks_page.py）

跑法同 test_keybar（宿主内置 python + offscreen；PYTHONPATH 含内置 coco 插件、插件 tests、working）：
    python -m unittest test_host_contract
"""
import inspect
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]


class HostContractTest(unittest.TestCase):

    def test_combat_provider_registry_contract(self):
        from ok.core import plugins
        for name in ('register_combat_provider', 'unregister_combat_provider', 'get_combat_providers'):
            self.assertTrue(callable(getattr(plugins, name, None)), name)
        namespace = 'contract_probe_ns'
        try:
            registered = plugins.register_combat_provider({
                'namespace': namespace,
                'replaces': {'AutoCombatTask': ('coco_src.combat_tasks', 'AutoCombatTask')},
            })
            self.assertEqual(registered['namespace'], namespace)
            providers = plugins.get_combat_providers()
            self.assertEqual(providers[-1]['namespace'], namespace)
            self.assertEqual(providers[-1]['replaces']['AutoCombatTask'],
                             ('coco_src.combat_tasks', 'AutoCombatTask'))
            plugins.unregister_combat_provider(namespace)
            self.assertNotIn(namespace, [p['namespace'] for p in plugins.get_combat_providers()])
        finally:
            plugins.unregister_combat_provider(namespace)
        with self.assertRaises(ValueError):
            plugins.register_combat_provider({'namespace': '', 'replaces': {}})

    def test_task_manager_combat_provider_hooks_exist(self):
        from ok.core.task_manager import TaskManager
        for name in ('_sync_combat_provider', '_active_combat_provider',
                     '_restore_combat_provider_swaps', '_swap_combat_provider_tasks',
                     'load_imported_tasks', 'unload_imported_script'):
            self.assertTrue(callable(getattr(TaskManager, name, None)), name)
        self.assertIn('_sync_combat_provider', inspect.getsource(TaskManager.__init__))
        self.assertIn('_sync_combat_provider', inspect.getsource(TaskManager.unload_imported_script))

    def test_plugin_switch_and_import_api_exist(self):
        from ok.core import plugins
        for name in ('plugin_enabled', 'set_plugin_enabled', 'read_plugin_switches',
                     'forget_plugin_modules', 'import_plugin_class'):
            self.assertTrue(callable(getattr(plugins, name, None)), name)

    def test_config_form_honors_hidden_config_type(self):
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        from ok.ui.qt.tasks.config_form import ConfigForm
        from ok.util.config import Config
        with tempfile.TemporaryDirectory(prefix='okww_contract_') as tmp:
            old = Config.config_folder
            Config.config_folder = tmp
            try:
                defaults = {'Teleport to Boss': 'No', 'Which Weekly Boss to Teleport': 1,
                            'Boss Level': '80', '_enabled': False}
                config_type = {
                    'Teleport to Boss': {'type': 'drop_down', 'options': ['No']},
                    'Boss Level': {'type': 'drop_down', 'options': ['80', '90']},
                    'Which Weekly Boss to Teleport': {'hidden': True},
                }
                cfg = Config('ContractConfigForm', defaults)
                form = ConfigForm(SimpleNamespace(), cfg, defaults, {}, config_type)
                self.assertEqual(form.config_keys, ['Teleport to Boss', 'Boss Level'])
            finally:
                Config.config_folder = old

    def test_imported_task_tab_has_no_duplicate_group_tab(self):
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        from ok import og
        from ok.ui.qt.plugins.imported_tabs import ImportedTaskTab
        from ok.util.config import Config

        class FakeTask:
            def __init__(self, **values):
                self.__dict__.update(values)

        with tempfile.TemporaryDirectory(prefix='okww_contract_ui_') as tmp:
            old_folder = Config.config_folder
            Config.config_folder = tmp
            old_app, old_tm, old_exec = (getattr(og, 'app', None), getattr(og, 'task_manager', None),
                                         getattr(og, 'executor', None))
            try:
                og.app = SimpleNamespace(tr=lambda s: s)
                task = FakeTask(name='自动战斗', visible=True, group_name='COCO 战斗与打本',
                                group_icon=None, enabled=False, paused=False, running=False,
                                icon=None, instruction='', description='', info='',
                                config=Config('ContractFakeTask', {'_enabled': False}),
                                default_config={'_enabled': False}, config_description={},
                                config_type={})
                og.task_manager = SimpleNamespace(imported_scripts={'probe_plugin': {'tasks': [task]}})
                og.executor = SimpleNamespace(onetime_tasks=[], trigger_tasks=[])
                page = ImportedTaskTab('probe_plugin', 'COCO 战斗与打本')
                try:
                    keys = list(page.filter_tabs.keys())
                    self.assertEqual(keys, ['all'], keys)
                    # 插件任务页任务少：分区按内容高度收紧（不拉伸填满整列留白），底部 stretch 吸收空白
                    onetime = page.onetime_section
                    self.assertEqual(onetime.maximumHeight(),
                                     onetime.content_height() + onetime.header.height() + 2)
                    self.assertEqual(page.list_column.stretch(2), 1)
                    # 主任务页维持原布局（一次性任务区占满剩余高度）
                    og.task_manager = None
                    og.executor = SimpleNamespace(onetime_tasks=[task], trigger_tasks=[])
                    from ok.ui.qt.tasks.tasks_page import TasksPage
                    main_page = TasksPage(title='Tasks')
                    try:
                        self.assertEqual(main_page.onetime_section.maximumHeight(), 16777215)
                    finally:
                        main_page.deleteLater()
                finally:
                    page.deleteLater()
            finally:
                Config.config_folder = old_folder
                og.app, og.task_manager, og.executor = old_app, old_tm, old_exec


if __name__ == '__main__':
    unittest.main()
