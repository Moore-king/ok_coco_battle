"""删除跑轴记录（桥接层）：把一局的全部文件移到回收站。

上游「跑轴复盘」页（src_mirror/src/recorder/RecorderTab.py，只跟上游不改）只有
「清空导出原图」，没有删除某一局的入口。这里提供逻辑，供插件入口 AxisRecorderTab.py
的「删除本局…」调用，也可以单独单测（不依赖 Qt）。

一局 = 同前缀的若干文件（沿用上游命名）：
    <stamp>_<team>.jsonl        时间线本体（列表读它）
    <stamp>_<team>.media        整局画面
    <stamp>_<team>.media.idx    画面索引
    <stamp>_<team>.game.json    游戏日志对轴（没对上的局没有）
    <stamp>_<team>.video.json   录屏对时（开了录屏的局才有）
导入的反馈包：<记录目录>/imported/<包名>/axis_runs/<局>.jsonl；删掉包里最后一局时，
整个包文件夹也一起移到回收站。
"""
import os
import re
import sys

RUN_NAME_RE = re.compile(r'^\d{8}_\d{6}_.*\.jsonl$')
RUN_SUFFIX = '.jsonl'
SIDECAR_SUFFIXES = ('.media', '.media.idx', '.video.json', '.game.json')
IMPORT_DIR = 'imported'
AXIS_DIR = 'axis_runs'


def import_pack_of(run_path):
    """导入的反馈包里的局 -> 那个包的文件夹；本地记录的局 -> None。"""
    folder = os.path.dirname(os.path.abspath(run_path))
    pack = os.path.dirname(folder)
    if os.path.basename(folder) == AXIS_DIR and os.path.basename(os.path.dirname(pack)) == IMPORT_DIR:
        return pack
    return None


def run_related_files(run_path):
    """这一局的全部现存文件：.jsonl（必须存在，不存在抛 FileNotFoundError）加同前缀伴随文件。"""
    run_path = os.path.abspath(run_path)
    if not os.path.isfile(run_path):
        raise FileNotFoundError(run_path)
    stem = run_path[:-len(RUN_SUFFIX)] if run_path.endswith(RUN_SUFFIX) else run_path
    files = [run_path]
    for suffix in SIDECAR_SUFFIXES:
        path = stem + suffix
        if os.path.isfile(path):
            files.append(path)
    return files


def _check_place(run_path, out_dir=None):
    """核对这是在记录目录里的合法局文件，返回 (规范路径, 记录目录, 导入包文件夹或 None)。"""
    run_path = os.path.abspath(run_path)
    if not RUN_NAME_RE.match(os.path.basename(run_path)):
        raise ValueError(f'不是跑轴记录文件: {run_path}')
    pack = import_pack_of(run_path)
    if pack is not None:
        base = os.path.dirname(os.path.dirname(pack))
    else:
        base = os.path.dirname(run_path)
    if out_dir is not None:
        wanted = os.path.abspath(out_dir)
        if os.path.normcase(base) != os.path.normcase(wanted):
            raise ValueError(f'这一局不在当前记录目录里: {run_path}')
    return run_path, base, pack


def delete_run(run_path, out_dir=None, recycle=None):
    """把这一局移到回收站；返回被移走的路径列表（含整个导入包文件夹，若有）。

    recycle 默认 recycle_paths（Windows 走 Shell 的回收站）；单测可注入假实现。
    只允许删记录目录下的本地局或 imported/<包>/axis_runs 下的导入局；别的路径直接拒绝。
    """
    run_path, _base, pack = _check_place(run_path, out_dir)
    files = run_related_files(run_path)
    move = recycle or recycle_paths
    done = move(files)
    removed = list(done) if done else list(files)
    if pack is not None:
        run_dir = os.path.dirname(run_path)
        remaining = []
        if os.path.isdir(run_dir):
            remaining = [n for n in os.listdir(run_dir) if RUN_NAME_RE.match(n)]
        if not remaining:
            # 包里没有别的局了：整个反馈包（feedback.json 等）一起移到回收站
            move([pack])
            removed.append(pack)
    return removed


class _SHFILEOPSTRUCTW:
    """延迟构建 ctypes 结构体：非 Windows 或单测不触发 ctypes 加载。"""

    @staticmethod
    def build():
        import ctypes
        from ctypes import wintypes

        class SHFILEOPSTRUCTW(ctypes.Structure):
            _fields_ = [
                ('hwnd', wintypes.HWND),
                ('wFunc', wintypes.UINT),
                ('pFrom', wintypes.LPCWSTR),
                ('pTo', wintypes.LPCWSTR),
                ('fFlags', ctypes.c_ushort),
                ('fAnyOperationsAborted', wintypes.BOOL),
                ('hNameMappings', ctypes.c_void_p),
                ('lpszProgressTitle', wintypes.LPCWSTR),
            ]

        return ctypes, SHFILEOPSTRUCTW


def recycle_paths(paths):
    """把文件/文件夹移到系统回收站（Windows Shell FOF_ALLOWUNDO），返回移走的路径列表。"""
    paths = [os.path.abspath(p) for p in paths if os.path.exists(p)]
    if not paths:
        return []
    if sys.platform == 'win32':
        ctypes, SHFILEOPSTRUCTW = _SHFILEOPSTRUCTW.build()
        FO_DELETE = 0x0003
        FOF_SILENT, FOF_NOCONFIRMATION, FOF_ALLOWUNDO, FOF_NOERRORUI = 0x0004, 0x0010, 0x0040, 0x0400
        buf = '\0'.join(paths) + '\0\0'
        op = SHFILEOPSTRUCTW()
        op.wFunc = FO_DELETE
        op.pFrom = buf
        op.fFlags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI
        rc = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        if rc != 0 or op.fAnyOperationsAborted:
            raise OSError(f'移到回收站失败 (SHFileOperation rc={rc}, aborted={bool(op.fAnyOperationsAborted)})')
        return paths
    # 非 Windows 没有回收站接口（插件只发 Windows；单测注入 recycle）
    import shutil
    for path in paths:
        if os.path.isdir(path):
            shutil.rmtree(path)
        else:
            os.remove(path)
    return paths
