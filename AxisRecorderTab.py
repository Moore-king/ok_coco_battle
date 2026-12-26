# 引擎加载说明：本插件全部代码统一走私有命名空间 coco_src（见 coco_src/__init__.py），
# 不再用 coco_finder 的 meta_path 开关（宿主启动时 src.* 已缓存，开关拿不到）。

"""「跑轴复盘」页的插件入口。

页面实现留在 src/recorder/RecorderTab.py —— 它依赖 src.recorder 包里十几个
兄弟模块（recorder / AxisRecorder / live / media / runs / screenrec / rawinput /
latency / diagnostics / feedback / manual），整包搬进插件目录会破坏这些相对导入。
所以这里只做入口转发：插件目录在，页面在；插件目录删掉，页面一起消失。

桥接层扩展（不改 src_mirror，镜像只跟上游）：在「⋯」菜单增「删除本局…」——
把当前选中的这一局（.jsonl + 整局画面 .media/.media.idx + 游戏日志 .game.json +
录屏对时 .video.json）移到回收站；带确认，只删这一局，正在记录中的局不让删，
导入的反馈包删掉最后一局时整个包也一起移到回收站。删除逻辑见 coco_src.run_cleanup。
"""
import os

from PySide6.QtGui import QAction

from coco_src.recorder.RecorderTab import AxisRecorderTab as _MirrorAxisRecorderTab
from coco_src.run_cleanup import delete_run, import_pack_of


class AxisRecorderTab(_MirrorAxisRecorderTab):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.more_button.setToolTip('打开反馈包、对上游戏日志、打开文件夹、删除本局、清空导出原图')
        self.delete_action = QAction('删除本局…', self)
        self.delete_action.triggered.connect(self._delete_current_run)
        self.more_menu.insertAction(self.clear_action, self.delete_action)
        self._update_delete_action()

    def load(self, path):
        super().load(path)
        self._update_delete_action()

    def _update_delete_action(self):
        action = getattr(self, 'delete_action', None)
        if action is None:
            return  # 基类 __init__ 末尾的 refresh()->load() 早于本类补菜单
        run = self.run
        action.setEnabled(run is not None)
        action.setToolTip('先在上面选一局' if run is None else
                          '把当前这一局的记录、整局画面、游戏日志移到回收站\n只删这一局，别的局不动')

    @staticmethod
    def _when(name):
        stamp = name[:15]
        return f'{stamp[4:6]}-{stamp[6:8]} {stamp[9:11]}:{stamp[11:13]}:{stamp[13:15]}' if len(stamp) == 15 else name

    def _delete_current_run(self):
        run = self.run
        if run is None:
            return
        if run.end is None and self._recording():
            self._toast('warning', '这一局还在记录中', '打完再删')
            return
        try:
            team = ' / '.join(run.char_name(i) for i in sorted(run.names))
        except Exception:
            team = ''
        text = (f'把这一局（{self._when(os.path.basename(run.path))}'
                f'{" · " + team if team else ""}）的记录、整局画面、游戏日志移到回收站？\n'
                f'只删这一局，别的局不动，回收站里可以还原。')
        if import_pack_of(run.path) is not None:
            text += '\n这是导入的反馈包里的局；包里没有别的局时，整个反馈包也一起移到回收站。'
        if not self._confirm('删除本局', text):
            return
        try:
            removed = delete_run(run.path, self.out_dir)
        except Exception as e:
            self._toast('error', '删除失败', str(e) or repr(e))
            return
        self.run = None
        self.refresh(force=True)
        self._update_delete_action()
        self._toast('success', '已删除本局', f'{len(removed)} 项已移到回收站')


__all__ = ['AxisRecorderTab']
