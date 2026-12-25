"""上游同步助手 tests/test_sync_upstream.py（不进插件包）。"""
import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_sync_module():
    path = ROOT / 'tools' / 'sync_upstream.py'
    spec = importlib.util.spec_from_file_location('ok_coco_sync_upstream', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SyncUpstreamTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.sync = _load_sync_module()

    def _tree(self, tmp, upstream_files, mirror_files):
        up = Path(tmp) / 'up' / 'src'
        mirror = Path(tmp) / 'mirror'
        for base, files in ((up, upstream_files), (mirror, mirror_files)):
            for rel, content in files.items():
                path = base / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding='utf-8')
        return Path(tmp) / 'up', up, mirror

    def test_rewrite_namespace_handles_imports(self):
        text = 'from src.char.BaseChar import BaseChar\nimport src as src\nimport src\n'
        out = self.sync.rewrite_namespace(text)
        self.assertIn('from coco_src.char.BaseChar import BaseChar', out)
        self.assertIn('import coco_src as src', out)
        self.assertNotIn('from src.', out)

    def test_report_classifies_clean_new_adapted_and_local(self):
        with tempfile.TemporaryDirectory() as tmp:
            up, up_src, mirror = self._tree(tmp, {
                'char/BaseChar.py': 'from src.Labels import Labels\n',
                'recorder/recorder.py': 'import src\nprint(src.__path__)\n',
                'task/FarmEchoTask.py': 'from src.task.BaseWWTask import BaseWWTask\n',
                'task/NewBoss.py': 'from src.char.BaseChar import BaseChar\n',
            }, {
                'char/BaseChar.py': 'from coco_src.Labels import Labels\n',
                'recorder/recorder.py': 'import coco_src as src\nprint(src.__path__)\n',
                'task/FarmEchoTask.py': ('from coco_src.task.BaseWWTask import BaseWWTask\n'
                                         '# GB adapter\n'),
                'char/Workshop.py': '# local only\n',
                'task/LocalMisc.py': '# mirror only\n',
            })
            report = self.sync.build_report(up_src, mirror)
            self.assertEqual(sorted(report['clean']), ['char/BaseChar.py', 'recorder/recorder.py'])
            self.assertEqual(report['upstream_new'], ['task/NewBoss.py'])
            self.assertEqual(report['adapted'], ['task/FarmEchoTask.py'])
            self.assertEqual(report['known_local_only'], ['char/Workshop.py'])
            self.assertEqual(report['mirror_only'], ['task/LocalMisc.py'])

            # apply 只写 new，不改 adapted
            written = self.sync.apply_new(up_src, mirror)
            self.assertEqual(written, ['task/NewBoss.py'])
            new_text = (mirror / 'task/NewBoss.py').read_text(encoding='utf-8')
            self.assertIn('from coco_src.char.BaseChar import BaseChar', new_text)
            self.assertIn('# GB adapter', (mirror / 'task/FarmEchoTask.py').read_text(encoding='utf-8'))

    def test_show_diff_reports_adapter_delta(self):
        with tempfile.TemporaryDirectory() as tmp:
            up, up_src, mirror = self._tree(tmp, {
                'task/FarmEchoTask.py': 'from src.task.BaseWWTask import BaseWWTask\n',
            }, {
                'task/FarmEchoTask.py': 'from coco_src.task.BaseWWTask import BaseWWTask\n# GB adapter\n',
            })
            diff = self.sync.show_diff(up_src, 'task/FarmEchoTask.py', mirror)
            self.assertIn('+', diff)
            self.assertIn('# GB adapter', diff)

    def test_known_excluded_files_are_not_flagged(self):
        with tempfile.TemporaryDirectory() as tmp:
            up, up_src, mirror = self._tree(tmp, {
                'Labels.py': 'x = 1\n',
                'gui/HomeTab.py': 'x = 1\n',
            }, {
                'char/__init__.py': '',
                'task/TacetTask.py': 'x = 1\n',
            })
            report = self.sync.build_report(up_src, mirror)
            self.assertEqual(report['upstream_new'], [])
            self.assertEqual(sorted(report['known_upstream_skipped']), ['Labels.py', 'gui/HomeTab.py'])
            self.assertEqual(report['mirror_only'], [])
            self.assertEqual(sorted(report['known_local_only']), ['char/__init__.py', 'task/TacetTask.py'])

    def test_upstream_src_accepts_repo_root_or_src(self):
        with tempfile.TemporaryDirectory() as tmp:
            up, up_src, _mirror = self._tree(tmp, {'a.py': 'x = 1\n'}, {})
            self.assertEqual(self.sync._upstream_src(up), up_src)
            self.assertEqual(self.sync._upstream_src(up_src), up_src)


if __name__ == '__main__':
    unittest.main()
