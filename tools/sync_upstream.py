"""ok_coco_battle 镜像同步助手：上游 coco-ww 发新版后先跑一遍，得到「可直接同步」与
「需人工三方合并」清单（v3.0.1）。

镜像 `src_mirror/src/` 是上游 `wk321425/coco-ww` 的 `src/` 改写命名空间（`src` → `coco_src`）
而来，同时带少量 GB 适配改动（见 docs/适配改动总账.md）。本脚本只读扫描对比：

  1. clean      镜像 == rewrite(上游)               → 上游没改或已同步；
  2. upstream-new 上游新增、镜像没有               → --apply 时按 rewrite(上游) 新增；
  3. adapted    镜像 != rewrite(上游)               → 镜像有本地适配（或上游改到该文件），
                                                    仅列 diff 摘要，**不自动覆盖**，人工三方合并；
  4. mirror-only 镜像有、上游没有                   → 本地自有文件或上游已删，人工确认。

用法（在 ok_coco_battle 仓库根）：
    python tools/sync_upstream.py --upstream <上游 coco-ww 仓库/src 或 仓库根>
    python tools/sync_upstream.py --upstream ... --show task/FarmEchoTask.py   # 看某文件上游新版 vs 本地映射版
    python tools/sync_upstream.py --upstream ... --apply                        # 只写入 upstream-new 文件
同步完跑：插件 tests/ + 宿主隔离 E2E + tests/test_host_contract.py，再更新 docs/适配改动总账.md。
"""
import argparse
import difflib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIRROR = ROOT / 'src_mirror' / 'src'

# 上游 v2.0.10 对照核对（2026-12-26）后固化的两个已知集合：
# - NOT_MIRRORED：上游有、插件镜像故意不收（宿主运行库兜底 / 插件自带页签替代 GUI / 桌面与导出入口）
# - LOCAL_ONLY：镜像有、上游没有（包 __init__ + 群友 xiancil 搬运的未注册旧任务，总账登记保留）
# 两边都不在集合里的新增/独有文件才报为 upstream-new / mirror-only 要人确认。
NOT_MIRRORED = {
    'Labels.py', '__init__.py', 'desktop_shortcut.py', 'game_launcher.py', 'log_export.py',
    'task/MouseResetTask.py', 'task/WWOneTimeTask.py', 'task/process_feature.py', 'task/task_icons.py',
    'scene/WWScene.py',
    'gui/CharacterCodeTab.py', 'gui/DashboardTab.py', 'gui/EndgameTab.py', 'gui/HomeTab.py', 'gui/LogExport.py',
    # 2026-12-27 上游 v4.0.11 新增「其他 → 抽卡记录」功能（gacha/ 5 文件 + gui 4 个页签/面板）；插件无上游 OtherTab，页签自带
    'gacha/__init__.py', 'gacha/icons.py', 'gacha/odds.py', 'gacha/records.py', 'gacha/source.py',
    'gui/GachaForecast.py', 'gui/GachaManual.py', 'gui/GachaPanel.py', 'gui/OtherTab.py',
    # 2026-12-30 上游 v4.0.12~v4.0.15 新增「其他 → 悬浮大地图」（mapoverlay/ 35 文件 + gui/Map* 6 个面板/导出/工坊页 +
    # gui/Background.py 后台线程助手只被 Map* 用）；维护者明确不合并进插件（有更成熟的地图项目），不镜像。
    'gui/Background.py', 'gui/MapExport.py', 'gui/MapPanel.py', 'gui/MapPreview.py',
    'gui/MapRoutePicture.py', 'gui/MapTrails.py', 'gui/MapWorkshop.py',
    'mapoverlay/__init__.py', 'mapoverlay/aim.py', 'mapoverlay/app.py', 'mapoverlay/area.py',
    'mapoverlay/arrow.py', 'mapoverlay/base.py', 'mapoverlay/beacon.py', 'mapoverlay/bigmap.py',
    'mapoverlay/camera.py', 'mapoverlay/draw.py', 'mapoverlay/editor.py', 'mapoverlay/edits.py',
    'mapoverlay/eyes.py', 'mapoverlay/grab.py', 'mapoverlay/heights.py', 'mapoverlay/host.py',
    'mapoverlay/look.py', 'mapoverlay/maps.py', 'mapoverlay/marks.py', 'mapoverlay/minimap.py',
    'mapoverlay/mouse.py', 'mapoverlay/picker.py', 'mapoverlay/place.py', 'mapoverlay/roll.py',
    'mapoverlay/route.py', 'mapoverlay/search.py', 'mapoverlay/track.py', 'mapoverlay/trails.py',
    'mapoverlay/trust.py', 'mapoverlay/watermark.py', 'mapoverlay/whichmap.py', 'mapoverlay/window.py',
    'mapoverlay/worker.py', 'mapoverlay/workshop.py', 'mapoverlay/world.py',
    # 2027-01-01 上游 v4.0.16~v4.0.18 新增矩阵「算力支援」：gui/MatrixAidDialog.py（选献祭三人对话框）与
    # gui/TableRowDrag.py（配队表整行拖动）不直接镜像（要改 coco_src 命名空间并接插件页签的头像/布局），
    # 适配版在插件自有 coco_src/MatrixAidDialog.py 与 coco_src/TableRowDrag.py（2027-01-02 起）。
    'gui/MatrixAidDialog.py', 'gui/TableRowDrag.py',
}

LOCAL_ONLY = {
    'char/Workshop.py', 'char/builtin_code_history.json',
    'char/__init__.py', 'combat/__init__.py', 'task/__init__.py',
    'task/BaseCombatTaskOk.py', 'task/DailyTask.py', 'task/DiagnosisTask.py', 'task/DomainTask.py',
    'task/FarmMapTask.py', 'task/FiveToOneTask.py', 'task/MultiAccountConfigTask.py',
    'task/MultiAccountDailyTask.py', 'task/NightmareNestTask.py', 'task/RahaiBlocksTask.py', 'task/TacetTask.py',
}

_LINE_IMPORT_SRC = re.compile(r'(?m)^([ \t]*)import[ \t]+src[ \t]*$')
_IMPORT_SRC = re.compile(r'(?m)^([ \t]*(?:from|import)[ \t]+)src(?=[.\s,;]|$)')


def rewrite_namespace(text):
    """上游 `src` 导入 → 镜像 `coco_src`（裸 `import src` 写成 `import coco_src as src`，代码体仍用 src）。"""
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    text = _LINE_IMPORT_SRC.sub(r'\1import coco_src as src', text)
    return _IMPORT_SRC.sub(r'\1coco_src', text)


def _py_files(folder):
    folder = Path(folder)
    return {p.relative_to(folder).as_posix(): p for p in folder.rglob('*.py')
            if '__pycache__' not in p.parts}


def _normalize(text):
    return text.replace('\r\n', '\n').replace('\r', '\n')


def _upstream_src(path):
    path = Path(path)
    if (path / 'src').is_dir():
        return path / 'src'
    if path.name == 'src' and path.is_dir():
        return path
    raise SystemExit(f'找不到上游 src 目录: {path}')


def build_report(upstream_src, mirror=MIRROR):
    upstream_src = Path(upstream_src)
    mirror = Path(mirror)
    up = _py_files(upstream_src)
    local = _py_files(mirror)
    report = {'clean': [], 'upstream_new': [], 'adapted': [], 'mirror_only': [],
              'known_local_only': [], 'known_upstream_skipped': [],
              'upstream_files': len(up), 'mirror_files': len(local)}
    for rel, path in sorted(up.items()):
        expected = rewrite_namespace(path.read_text(encoding='utf-8-sig'))
        target = mirror / rel
        if rel not in local:
            (report['known_upstream_skipped'] if rel in NOT_MIRRORED
             else report['upstream_new']).append(rel)
            continue
        actual = _normalize(target.read_text(encoding='utf-8-sig'))
        if actual == expected:
            report['clean'].append(rel)
        else:
            report['adapted'].append(rel)
    for rel in sorted(set(local) - set(up)):
        (report['known_local_only'] if rel in LOCAL_ONLY else report['mirror_only']).append(rel)
    return report


def show_diff(upstream_src, rel, mirror=MIRROR):
    expected = rewrite_namespace((Path(upstream_src) / rel).read_text(encoding='utf-8-sig'))
    target = Path(mirror) / rel
    if not target.is_file():
        return f'{rel}: 镜像没有该文件（上游新增，按 rewrite 新增即可）'
    actual = _normalize(target.read_text(encoding='utf-8-sig'))
    diff = difflib.unified_diff(expected.splitlines(), actual.splitlines(),
                                fromfile=f'upstream(rewritten)/{rel}', tofile=f'mirror/{rel}', lineterm='')
    return '\n'.join(diff) or f'{rel}: 无差异'


def apply_new(upstream_src, mirror=MIRROR):
    """只新增 upstream-new 文件（rewrite 后写入）；adapted 文件绝不自动覆盖。"""
    upstream_src = Path(upstream_src)
    mirror = Path(mirror)
    report = build_report(upstream_src, mirror)
    written = []
    for rel in report['upstream_new']:
        code = rewrite_namespace((upstream_src / rel).read_text(encoding='utf-8-sig'))
        target = mirror / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(code, encoding='utf-8', newline='\n')
        written.append(rel)
    return written


def main(argv=None):
    parser = argparse.ArgumentParser(description='coco-ww 上游 src → ok_coco_battle src_mirror 同步预检')
    parser.add_argument('--upstream', required=True, help='上游 coco-ww 仓库根或 src 目录')
    parser.add_argument('--apply', action='store_true', help='只写入 upstream-new（新增）文件')
    parser.add_argument('--show', default='', help='显示某文件 上游映射版 vs 镜像 的 unified diff')
    parser.add_argument('--json', action='store_true', help='输出 JSON 报告')
    args = parser.parse_args(argv)
    upstream_src = _upstream_src(args.upstream)
    if args.show:
        print(show_diff(upstream_src, args.show.strip().replace('\\', '/')))
        return 0
    report = build_report(upstream_src)
    if args.apply and report['upstream_new']:
        report['written'] = apply_new(upstream_src)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"上游文件 {report['upstream_files']} / 镜像文件 {report['mirror_files']}")
        print(f"clean {len(report['clean'])} | upstream-new {len(report['upstream_new'])} | "
              f"adapted {len(report['adapted'])} | mirror-only {len(report['mirror_only'])} | "
              f"已知不镜像 {len(report['known_upstream_skipped'])}")
        for label, key in (('新增(可 --apply)', 'upstream_new'), ('需人工三方合并', 'adapted'),
                           ('镜像独有(待确认)', 'mirror_only')):
            for rel in report[key]:
                print(f"  [{label}] {rel}")
        if report.get('written'):
            print('已写入新增文件: ' + ', '.join(report['written']))
        if report['adapted'] and not args.apply:
            print('提示: 逐个用 --show <rel> 看「上游新版映射版 vs 本地镜像」差异；本地适配改动不要丢。')
    return 0


if __name__ == '__main__':
    sys.exit(main())
