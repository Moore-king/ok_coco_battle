"""COCO 战斗引擎运行时开关（ok_coco_battle）。

原理：ok 原版 src/ 一字不动。开关开启（打本模式）时，本插件的 MetaPathFinder
拦截被覆盖的 61 个 src.* 模块，从插件自带镜像加载 coco 版本——内存里跑的是
coco 引擎，宿主文件零改动；开关关闭时这 61 个模块回落宿主原版，纯 ok 行为。
新增的 45 个模块（endgame/recorder/打本任务等）宿主本来没有，始终由插件提供。

开关状态存本插件目录 settings.json（coco_enabled，默认 false=平时用 ok 原版）。
"""
import importlib.util
import json
import sys
from pathlib import Path

PLUGIN_DIR = Path(__file__).resolve().parent
MIRROR_ROOT = PLUGIN_DIR / "src_mirror" / "src"
SETTINGS_FILE = PLUGIN_DIR / "settings.json"

# 镜像里有、ok 原版也有的模块 = 覆盖类（受开关控制）
_OVERRIDE_MODULES = None
# 镜像里有、ok 原版没有的模块 = 纯新增（始终由插件提供）
_ADDITIVE_MODULES = None


def _scan_mirror():
    """清点镜像模块，按“宿主是否存在同名文件/目录”分为覆盖类与纯新增类。

    包（目录）也参与分类：宿主有同名目录 = 覆盖类包（受开关控制，OFF 时整体
    回落宿主）；宿主没有 = 纯新增包（endgame/recorder 等，始终由插件提供）。
    """
    global _OVERRIDE_MODULES, _ADDITIVE_MODULES
    if _OVERRIDE_MODULES is not None:
        return
    override, additive = set(), set()
    root = Path(_OK_SRC_ROOT) if _OK_SRC_ROOT else None
    for p in MIRROR_ROOT.rglob("*"):
        rel = p.relative_to(MIRROR_ROOT).as_posix()
        if "__pycache__" in rel or rel.endswith((".pyc", ".log")):
            continue
        is_pkg = p.is_dir()
        if rel.endswith("__init__.py"):
            rel = rel[: -len("/__init__.py")]
            is_pkg = True
        elif not rel.endswith(".py"):
            is_pkg = True
        else:
            is_pkg = False
            rel = rel[:-3]          # 去掉 .py
        if not rel:
            continue
        mod = "src." + rel.replace("/", ".")
        # 宿主对应物: 包=目录; 文件=.py（宿主可能是命名空间包, 无 __init__）
        if is_pkg:
            host_p = (root / rel) if root is not None else None
            host_exists = bool(host_p and host_p.is_dir())
        else:
            host_p = (root / (rel + ".py")) if root is not None else None
            host_exists = bool(host_p and host_p.is_file())
        (override if host_exists else additive).add(mod)
    _OVERRIDE_MODULES, _ADDITIVE_MODULES = override, additive


def _coco_enabled():
    try:
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8")).get("coco_enabled") is True
    except Exception:
        return False


def set_coco_enabled(enabled: bool):
    SETTINGS_FILE.write_text(json.dumps({"coco_enabled": bool(enabled)}, ensure_ascii=False),
                             encoding="utf-8")
    sys.modules.pop(__name__ + ".CocoFinder", None)


class _CocoLoader:
    """从插件镜像加载模块（exec 源码, 命名空间仍用 src.* 保持互相导入一致）。"""

    @staticmethod
    def create_spec(full_name):
        rel = full_name[len("src."):]
        base = MIRROR_ROOT / rel.replace(".", "/")
        host_base = (Path(_OK_SRC_ROOT) / rel.replace(".", "/")) if _OK_SRC_ROOT else None
        spec_file = None
        for cand in (base.with_suffix(".py"), base / "__init__.py",
                     host_base.with_suffix(".py") if host_base else None,
                     host_base / "__init__.py" if host_base else None):
            if cand and cand.is_file():
                spec_file = cand
                break
        if spec_file is None:
            return None
        spec = importlib.util.spec_from_file_location(full_name, spec_file)
        # 包的搜索路径 = 镜像目录 + 宿主目录（镜像缺的子模块回落宿主，
        # 如 coco CharFactory 引用的 src.char.Aalto 由 ok 原版提供）
        search = []
        if base.is_dir():
            search.append(str(base))
        if host_base and host_base.is_dir():
            search.append(str(host_base))
        if search:
            spec.submodule_search_locations = search
        return spec


class CocoFinder:
    """meta_path 首位：按开关状态决定 src.* 模块由插件镜像还是宿主原版提供。"""

    def find_spec(self, fullname, path=None, target=None):
        if not fullname.startswith("src."):
            return None
        _scan_mirror()
        import os as _o
        print(f"[finder] {fullname} | enabled={_coco_enabled()} | settings={SETTINGS_FILE} exists={SETTINGS_FILE.is_file()} | override={fullname in _OVERRIDE_MODULES}")
        is_override = fullname in _OVERRIDE_MODULES or any(
            fullname.startswith(m + ".") for m in _OVERRIDE_MODULES)
        if fullname in _ADDITIVE_MODULES:
            # 纯新增模块（宿主没有）：覆盖包前缀不能拦它，始终由镜像提供
            spec = _CocoLoader.create_spec(fullname)
            print(f"[finder-decision] {fullname} -> mirror-additive ({spec.origin if spec else 'None'})")
            return spec
        if is_override and not _coco_enabled():
            print(f"[finder-decision] {fullname} -> host-fallback (OFF)")
            return None                    # 开关关闭 → 回落宿主 ok 原版
        print(f"[finder-decision] {fullname} | enabled={_coco_enabled()} | in_additive={fullname in _ADDITIVE_MODULES} | is_override={is_override}")
        if fullname in _ADDITIVE_MODULES or is_override:
            spec = _CocoLoader.create_spec(fullname)
            print(f"[finder-decision] {fullname} -> mirror ({spec.origin if spec else 'None'})")
            return spec
        print(f"[finder-decision] {fullname} -> host-fallback (non-override)")
        return None                        # 其余 src.* → 宿主原版


# ok 原版 src 模块名单（用于区分覆盖/新增）——由宿主 working/src 清点
_OK_SRC_MODULES = set()
_OK_SRC_ROOT = ""


def scan_ok_src(working_dir):
    """插件导入时清点宿主 src 模块名单（ok 原版）。"""
    global _OK_SRC_MODULES, _OK_SRC_ROOT
    root = Path(working_dir) / "src"
    _OK_SRC_ROOT = str(root)
    mods = set()
    if root.is_dir():
        for p in root.rglob("*.py"):
            rel = p.relative_to(root).with_suffix("").as_posix()
            if rel.endswith("__init__"):
                mods.add("src." + rel[: -len("/__init__")].replace("/", "."))
            else:
                mods.add("src." + rel.replace("/", "."))
    _OK_SRC_MODULES = mods


def install_finder():
    _scan_mirror()
    if not any(type(f) is CocoFinder for f in sys.meta_path):
        sys.meta_path.insert(0, CocoFinder())
