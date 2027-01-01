"""上游 coco-ww v4.0.18 GUI 跟进（不进插件包）：

- 配队表矩阵模式一行一张卡片 + 整行拖动换出场顺序（TableRowDrag）；
- 奇点扩张「增幅」列多出「算力支援」项（AID_CHOICE）、挑献祭三人（AidPickDialog）、按位置存 matrix_aids；
- 定位 UI：选轴面板按定位（轮椅/进阶/椰果/海墟上半）出筛选标签、PickChoice.kind 用 entry.style、悬停详情卡；
- 自动矩阵「开始」前 ask_matrix_aid 门禁（非全自动分析不问、不弹窗）。
"""
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _code(members, name, style, scenes=("matrix",), notes="第一行介绍"):
    return {
        "name": name, "author": "tester", "version": "1.0.0",
        "description": f"{notes}\n场景：矩阵", "members": list(members),
        "team": ", ".join(members), "style": style, "scenes": list(scenes),
        "filename": f"{name}.py", "timestamp": 1000,
    }


class _Book:
    def chain(self, name, rover_form=None):
        return 0


class UpstreamV418UITest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])
        from ok.util.config import Config
        cls.Config = Config
        cls._old_folder = Config.config_folder
        cls.tmp = tempfile.mkdtemp(prefix="egui_")
        Config.config_folder = cls.tmp
        import EndgameTab as EG
        cls.EG = EG

    @classmethod
    def tearDownClass(cls):
        cls.Config.config_folder = cls._old_folder
        import shutil
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _matrix_page(self):
        EG = self.EG
        page = EG.EndgameTab()
        self.addCleanup(page.deleteLater)
        for name, chain in (("Anna", 2), ("Linnai", 0), ("Mornye", 6),
                            ("Baizhi", 0), ("Verina", 0), ("ShoreKeeper", 0)):
            page.book.set_used(name, True)
            page.book.set_chain(name, chain)
        codes = [
            _code(("Anna", "Linnai", "Mornye"), "Team_A", "wheelchair"),
            _code(("Anna", "Baizhi", "Verina"), "Team_B", "advanced"),
            _code(("ShoreKeeper", "Baizhi", "Verina"), "Team_C", "wheelchair"),
            _code(("Mornye", "Baizhi", "ShoreKeeper"), "Team_D", "coco"),
        ]
        page.options["matrix_stable"] = True
        page.only_owned_check.setChecked(False)
        page.catalog = EG.build_catalog(codes)
        page.mode_tabs.set_current(EG.MODE_MATRIX)
        page._on_mode_changed(EG.MODE_MATRIX)
        page._sync_mode_options()
        page._update_mode_view()
        page._replan()
        return page

    def test_pick_kind_labels_include_rotation_styles(self):
        EG = self.EG
        for key, label in (("wheelchair", "轮椅"), ("advanced", "进阶"), ("coco", "椰果"),
                           ("wastes_upper", "海墟上半")):
            self.assertEqual(EG.PICK_KIND_LABELS.get(key), label)
        for key in (EG.STYLE_COCO, EG.KIND_WASTES_UPPER, EG.KIND_WHEELCHAIR, EG.KIND_ADVANCED):
            self.assertIn(key, EG.PICK_KIND_ORDER)

    def test_details_card_text_renders_team_details(self):
        from coco_src.char.TeamDetails import clean_details
        EG = self.EG
        team = ("Anna", "Linnai", "Mornye")
        details = clean_details({
            "scenes": ["matrix"], "style": "wheelchair", "any_slot": True,
            "members": [
                {"char": "Anna", "chain": 2, "weapon": "signature", "refine": 1, "er": 260},
                {"char": "Linnai", "chain": 0, "weapon": "signature", "refine": 1, "er": 130},
                {"char": "Mornye", "chain": 6, "weapon": "signature", "refine": 1, "er": 125},
            ],
            "notes": "第一行介绍\n备注",
        }, team, need_style=True)
        html = EG.details_card_text(details, notes_limit=300)
        self.assertIn("轮椅", html)
        self.assertIn("场景", html)
        self.assertIn("<img", html)
        self.assertIn("共效", html)

    def test_matrix_plan_cards_drag_and_aid_option(self):
        EG = self.EG
        page = self._matrix_page()
        plan = page.plan
        self.assertEqual(plan.mode, EG.MODE_MATRIX)
        self.assertEqual(page.plan_table.rowCount(), len(plan.rows))
        # 矩阵配队表：一行一张卡片，拖动的行范围按同子模式分组
        self.assertTrue(page.row_drag.cards)
        self.assertTrue(page.plan_table.showGrid() is False)
        stable_rows = [i for i, r in enumerate(plan.rows) if r.key[1] == EG.MATRIX_STABLE]
        sing_rows = [i for i, r in enumerate(plan.rows) if r.key[1] == EG.MATRIX_SINGULARITY]
        self.assertGreaterEqual(len(stable_rows), 2)
        self.assertGreaterEqual(len(sing_rows), 2)
        self.assertEqual(page._drag_rows(stable_rows[0]), (stable_rows[0], stable_rows[-1]))
        self.assertEqual(page._drag_rows(sing_rows[0]), (sing_rows[0], sing_rows[-1]))
        # 增幅列：奇点扩张行有「算力支援」项；稳态行没有
        def buff_items(row):
            combo = page.plan_table.cellWidget(row, EG.BUFF_COLUMN)
            return [(combo.itemText(i), combo.itemData(i)) for i in range(combo.count())]
        sing_items = buff_items(sing_rows[0])
        self.assertEqual(sing_items[-1], ("算力支援…", EG.AID_CHOICE))
        self.assertTrue(all(data != EG.AID_CHOICE for _text, data in buff_items(stable_rows[0])))
        # 选算力支援：存 matrix_aids，重排后该行 combo 显示「算力支援」且 plan.aids 认到献祭的人
        item = plan.rows[sing_rows[0]]
        picked = ("Baizhi", "Verina", "ShoreKeeper")
        page._pin_team(item.key)
        page._save_aids({EG.slot_id(item.key): picked})
        page._replan()
        row = next(i for i, r in enumerate(page.plan.rows) if r.key == item.key)
        combo = page.plan_table.cellWidget(row, EG.BUFF_COLUMN)
        self.assertEqual(combo.currentText(), "算力支援")
        self.assertEqual(combo.currentData(), EG.AID_CHOICE)
        self.assertEqual(page.plan.aids.get(item.key), picked)
        self.assertEqual(page.options["matrix_aids"][EG.slot_id(item.key)], list(picked))
        # 整行拖动：第一队挪到第二队，两队都记成手选、人跟着走
        first, second = page.plan.rows[sing_rows[0]], page.plan.rows[sing_rows[1]]
        first_team = tuple(first.entry.members) if isinstance(first, EG.TeamPick) else None
        second_team = tuple(second.entry.members) if isinstance(second, EG.TeamPick) else None
        page._on_row_moved(sing_rows[0], sing_rows[1])
        moved_first = page.plan.rows[sing_rows[0]]
        moved_second = page.plan.rows[sing_rows[1]]
        self.assertEqual(tuple(moved_first.entry.members), second_team)
        self.assertEqual(tuple(moved_second.entry.members), first_team)
        self.assertIn(EG.slot_id(second.key), page.options["manual_teams"])
        # 定位：PickChoice.kind 用 entry.style（进阶队归进阶而不是普通）
        adv = [c for c in page.plan.choices if c.entry.style == "advanced"]
        if adv:
            self.assertEqual(page._pick_choice(adv[0]).kind, "advanced")
        wheel = [c for c in page.plan.choices if c.entry.style == "wheelchair"]
        self.assertTrue(wheel)
        self.assertEqual(page._pick_choice(wheel[0]).kind, "wheelchair")

    def test_clear_manual_and_row_delete_shift_aids(self):
        EG = self.EG
        page = self._matrix_page()
        sing = [r for r in page.plan.rows if isinstance(r, EG.TeamPick) and r.key[1] == EG.MATRIX_SINGULARITY]
        self.assertGreaterEqual(len(sing), 2)
        page._save_aids({EG.slot_id(sing[0].key): ["Baizhi", "Verina", "ShoreKeeper"]})
        # 删掉第 1 队：第 2 队的算力支援前移到第 1 位
        page._save_aids({EG.slot_id(sing[1].key): ["Baizhi", "Verina", "ShoreKeeper"]})
        page._on_team_removed(sing[0].key)
        aids = page.options.get("matrix_aids") or {}
        self.assertIn("matrix|singularity|1", aids)
        self.assertNotIn("matrix|singularity|2", aids)
        # 全部改回自动：清掉 matrix_aids
        page.options["matrix_aids"] = {"matrix|singularity|1": ["Baizhi", "Verina", "ShoreKeeper"]}
        page._clear_manual()
        self.assertEqual(page.options.get("matrix_aids"), {})

    def test_ask_matrix_aid_skips_in_plan_mode(self):
        from coco_src.MatrixAidDialog import ask_matrix_aid
        EG = self.EG
        task = SimpleNamespace(enabled=True, paused=False,
                               config={EG.MatrixTask.CONFIG_REHEARSAL: False,
                                       EG.MatrixTask.CONFIG_SUB: "奇点扩张"})
        from coco_src.endgame.settings import is_auto, load_settings
        if is_auto(load_settings(), EG.MODE_MATRIX):
            self.skipTest("默认设置是全自动分析")
        task.aid_plan = ("old",)
        self.assertTrue(ask_matrix_aid(task, None))
        self.assertEqual(task.aid_plan, ())
        # 首页右卡的「开始」同样过这道门禁：别的页签直接放行; 矩阵在按配队表打法下不弹窗
        from HomeTab import HomeTab
        self.assertTrue(HomeTab._ask_before_start(SimpleNamespace(), SimpleNamespace(key="tower"), task))
        task.aid_plan = ("old",)
        self.assertTrue(HomeTab._ask_before_start(SimpleNamespace(), SimpleNamespace(key="matrix"), task))
        self.assertEqual(task.aid_plan, ())

    def test_aid_pick_dialog_picks_three(self):
        from PySide6.QtWidgets import QWidget
        from coco_src.MatrixAidDialog import AidPickDialog
        parent = QWidget()
        parent.resize(1280, 800)
        self.addCleanup(parent.deleteLater)
        dialog = AidPickDialog(parent, "第 1 队", _Book(),
                               ("Anna", "Linnai", "Mornye", "ShoreKeeper", "Verina"), (), {}, {})
        self.addCleanup(dialog.deleteLater)
        self.assertEqual(len(dialog.members), 3)
        self.assertTrue(dialog.validate())


    def test_endgame_alignment_with_upstream(self):
        EG = self.EG
        page = self._matrix_page()
        # 深塔每层怪/干扰、海墟特性/放大镜怪都接进本页配队选项（以前只传了金色信物和抗性）
        opts = page._plan_options()
        for field_name in ("tower_effects", "wastes_features", "wastes_monsters"):
            self.assertTrue(hasattr(opts, field_name), field_name)
        self.assertEqual(opts.matrix_aids, page.options.get("matrix_aids") or {})
        self.assertEqual(len(page._wastes_cache()), 4)
        self.assertEqual(page._tower_effects(), {})
        # 配队表按内容定高、表内不另出竖向滚动条（整页一起滚）
        self.assertEqual(page.plan_table.verticalScrollBarPolicy(), EG.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        header = page.plan_table.horizontalHeader().sizeHint().height() + 2 * page.plan_table.frameWidth()
        rows_h = sum(page.plan_table.rowHeight(r) for r in range(page.plan_table.rowCount()))
        self.assertGreaterEqual(page.plan_table.height(), header + rows_h)
        # 「用哪份轴」格子右边小字用 axis_tag（类别/要下载/共几份）
        first_pick = next(r for r in page.plan.rows if isinstance(r, EG.TeamPick))
        row = page.plan.rows.index(first_pick)
        axis_combo = page.plan_table.cellWidget(row, EG.AXIS_COLUMN)
        self.assertTrue(hasattr(axis_combo, "tag"))
        self.assertEqual(axis_combo.tag(),
                         EG.axis_tag(first_pick.candidate.entry,
                                     len(page._team_axes(first_pick.candidate.entry))))
        # 全自动分析不看手选：点了手动格子只提示、不打开面板
        page.options["mode_options"] = EG.with_mode_style(page.options, EG.MODE_MATRIX, EG.STYLE_AUTO)
        self.assertTrue(page._manual_blocked())
        page.options["mode_options"] = EG.with_mode_style(page.options, EG.MODE_MATRIX, EG.STYLE_PLAN)
        self.assertFalse(page._manual_blocked())
        # 离开再回到这页时在后台跟上工坊索引（sync_workshop）
        called = []
        old_sync, old_busy, old_syncing = EG.sync_workshop, page.busy, page.syncing
        EG.sync_workshop = lambda: called.append(1) or 0
        try:
            page.busy, page.syncing = False, False
            page._sync_workshop()
            import time
            for _ in range(50):
                self.app.processEvents()
                if called:
                    break
                time.sleep(0.01)
        finally:
            EG.sync_workshop, page.busy, page.syncing = old_sync, old_busy, old_syncing
        self.assertEqual(called, [1])


if __name__ == "__main__":
    unittest.main()
