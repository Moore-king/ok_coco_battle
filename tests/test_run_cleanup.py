"""跑轴记录「删除本局…」桥接层单测（coco_src.run_cleanup + 菜单入口存在性）。"""
import json
import os
import tempfile
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from coco_src.run_cleanup import (RUN_SUFFIX, delete_run, import_pack_of, recycle_paths, run_related_files)

STEM_A = '20261226_155913_Hiyuki__Sanhua__Verina'
STEM_B = '20261226_160034_Hiyuki__Sanhua__Verina'


def _touch(path, text=''):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)
    return path


class RunCleanupCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix='okcoco_runcut_')
        self.root = self._tmp.name
        self.out = os.path.join(self.root, 'axis_runs')

    def tearDown(self):
        self._tmp.cleanup()

    def _local_run(self, stem, sidecars=('.media', '.media.idx', '.game.json')):
        _touch(os.path.join(self.out, stem + RUN_SUFFIX), '{"t":1}\n')
        for suffix in sidecars:
            _touch(os.path.join(self.out, stem + suffix), 'x')
        return os.path.join(self.out, stem + RUN_SUFFIX)

    def _fake_recycle(self):
        moved = []

        def recycle(paths):
            for path in paths:
                moved.append(path)
                if os.path.isdir(path):
                    for base, _dirs, names in os.walk(path, topdown=False):
                        for name in names:
                            os.remove(os.path.join(base, name))
                        os.rmdir(base)
                else:
                    os.remove(path)
                self.assertFalse(os.path.exists(path))
            return paths

        return moved, recycle

    def test_related_files_only_this_run_with_all_sidecars(self):
        run = self._local_run(STEM_A, ('.media', '.media.idx', '.game.json', '.video.json'))
        self._local_run(STEM_B, ('.media',))
        _touch(os.path.join(self.out, '_tab_prefs.json'), '{}')
        files = run_related_files(run)
        self.assertEqual(sorted(files), sorted(os.path.join(self.out, STEM_A + s)
                                               for s in ('.jsonl', '.media', '.media.idx', '.game.json', '.video.json')))

    def test_delete_local_run_moves_only_that_run(self):
        run_a = self._local_run(STEM_A)
        run_b = self._local_run(STEM_B)
        prefs = _touch(os.path.join(self.out, '_tab_prefs.json'), '{}')
        moved, recycle = self._fake_recycle()
        removed = delete_run(run_a, self.out, recycle=recycle)
        self.assertEqual(sorted(moved), sorted(removed))
        self.assertEqual(len(removed), 4)  # jsonl + media + media.idx + game.json
        self.assertTrue(all(os.path.basename(p).startswith(STEM_A) for p in removed))
        for suffix in ('.jsonl', '.media', '.media.idx', '.game.json'):
            self.assertFalse(os.path.exists(os.path.join(self.out, STEM_A + suffix)))
        # 别的局和页签设置原样
        for suffix in ('.jsonl', '.media', '.media.idx', '.game.json'):
            self.assertTrue(os.path.exists(os.path.join(self.out, STEM_B + suffix)))
        self.assertTrue(os.path.isfile(prefs))

    def test_delete_rejects_run_outside_out_dir(self):
        run = self._local_run(STEM_A)
        other = os.path.join(self.root, 'other_dir')
        os.makedirs(other)
        with self.assertRaises(ValueError):
            delete_run(run, other, recycle=lambda files: (_ for _ in ()).throw(AssertionError('不该删')))
        self.assertTrue(os.path.isfile(run))

    def test_delete_rejects_non_run_files(self):
        prefs = _touch(os.path.join(self.out, '_tab_prefs.json'), '{}')
        for bad in (prefs, os.path.join(self.out, 'random.jsonl'), os.path.join(self.out, STEM_A + '.media')):
            _touch(bad) if not os.path.isfile(bad) else None
            with self.assertRaises(ValueError):
                delete_run(bad, self.out, recycle=lambda files: [])
        self.assertTrue(os.path.isfile(prefs))

    def test_deleting_missing_run_raises(self):
        missing = os.path.join(self.out, STEM_A + '.jsonl')
        os.makedirs(self.out, exist_ok=True)
        with self.assertRaises(FileNotFoundError):
            delete_run(missing, self.out, recycle=lambda files: [])

    def test_imported_last_run_also_recycles_whole_pack(self):
        pack = os.path.join(self.out, 'imported', 'feedback_a')
        run = _touch(os.path.join(pack, 'axis_runs', STEM_A + '.jsonl'), '{}')
        _touch(os.path.join(pack, 'axis_runs', STEM_A + '.media'), 'x')
        _touch(os.path.join(pack, 'feedback.json'), '{}')
        self.assertEqual(import_pack_of(run), pack)
        moved, recycle = self._fake_recycle()
        removed = delete_run(run, self.out, recycle=recycle)
        self.assertEqual(removed[-1], pack)
        self.assertIn(pack, moved)
        self.assertFalse(os.path.exists(pack))
        self.assertTrue(os.path.isdir(os.path.join(self.out, 'imported')))

    def test_imported_with_other_run_keeps_pack(self):
        pack = os.path.join(self.out, 'imported', 'feedback_b')
        run_a = _touch(os.path.join(pack, 'axis_runs', STEM_A + '.jsonl'), '{}')
        run_b = _touch(os.path.join(pack, 'axis_runs', STEM_B + '.jsonl'), '{}')
        _touch(os.path.join(pack, 'feedback.json'), '{}')
        moved, recycle = self._fake_recycle()
        removed = delete_run(run_a, self.out, recycle=recycle)
        self.assertEqual(removed, [run_a])
        self.assertTrue(os.path.isfile(run_b))
        self.assertTrue(os.path.isfile(os.path.join(pack, 'feedback.json')))

    def test_ui_entry_declares_delete_action(self):
        # 轻量核对插件入口：不改 src_mirror，入口类继承镜像页并插入「删除本局…」菜单
        import inspect
        import importlib.util
        import pathlib
        here = pathlib.Path(__file__).resolve().parent.parent
        source = (here / 'AxisRecorderTab.py').read_text(encoding='utf-8')
        self.assertIn("class AxisRecorderTab(_MirrorAxisRecorderTab)", source)
        self.assertIn("more_menu.insertAction(self.clear_action, self.delete_action)", source)
        self.assertIn("'删除本局…'", source)
        # 镜像原文件不能被改：不含删除菜单字样
        mirror = (here / 'src_mirror' / 'src' / 'recorder' / 'RecorderTab.py').read_text(encoding='utf-8')
        self.assertNotIn('删除本局', mirror)
        # run_cleanup 里回收站标志允许撤销（不是永久删除）
        rc = source + (here / 'coco_src' / 'run_cleanup.py').read_text(encoding='utf-8')
        self.assertIn('FOF_ALLOWUNDO', rc)


if __name__ == '__main__':
    unittest.main()
