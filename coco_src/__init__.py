"""插件私有引擎命名空间（coco_src）——ok_coco_battle 的适配桥。

背景（为什么需要这个包）：
宿主 ok-ww 启动时已把 src.*（BaseCombatTask、BaseChar 等）导入并缓存进
sys.modules，之后插件才开始加载。原设计的 coco_finder 开关（meta_path 按
settings.json 决定 src.* 由镜像还是宿主提供）拿不到已被缓存的宿主模块，
镜像里 coco 版的 BaseCombatTask（TeamChangedException 等异常）永远加载不到，
插件任务 import 必然失败。

本包把 coco 引擎镜像以独立的顶层名 `coco_src` 提供，插件全部代码统一走
coco_src.*：镜像优先（coco 引擎），宿主 src 兜底（镜像缺的文件，如
src/char/Aalto.py 这类宿主独有的角色）。与宿主 src.* 完全隔离：
- 宿主任务继续用宿主 src，行为零改动；
- 插件任务/页签稳定拿到 coco 引擎，不依赖导入顺序与开关时机；
- 不改动宿主任何文件。

manifest 任务经宿主 import_plugin_class 以 `_ok_plugin_<hash>.coco_src.*`
加载，为与页签的 `from coco_src... import` 拿到同一个类对象
（TaskExecutor.get_task_by_class 按 (cls.__module__, __qualname__) 匹配），
本包把 manifest 声明的任务模块预导入后注册到两个模块名下。
"""
import importlib
import importlib.machinery
import importlib.util
import json
import sys
from pathlib import Path

_PLUGIN = Path(__file__).resolve().parent.parent   # ok_coco_battle/
_MIRROR = _PLUGIN / 'src_mirror' / 'src'           # coco 引擎镜像（优先）
_LOCAL = Path(__file__).resolve().parent           # 插件自有 coco_src 桥接模块（如 combat_tasks.py）
_HOST = _PLUGIN.parent.parent / 'src'              # 宿主 working/src（仅白名单模块兜底）

# 搜索路径：镜像 / 本地桥接在前（coco 引擎生效）。宿主 src 只在白名单里按需解析，
# 不再把宿主目录挂进 coco_src.__path__ —— 否则缺角色/缺任务时会静默混入 ok-ww 的类。
__path__ = [str(_MIRROR), str(_LOCAL)]

# 允许从宿主 src 兜底的非战斗基础设施模块（coco-ww 镜像里本就没有的框架胶水）。
# 角色、战斗任务、Boss 选择等战斗层缺文件时必须报错，禁止回退宿主版本。
_HOST_FALLBACK_ALLOWED = frozenset({
    'Labels',
    'scene',
    'scene/WWScene',
    'task/WWOneTimeTask',
    'task/task_icons',
})
_LOCAL_ROOTS = (_MIRROR, _LOCAL)


class _CocoSrcFinder:
    """coco_src.* 统一解析：镜像优先，本地桥接其次，白名单基础设施宿主兜底。"""

    @staticmethod
    def _probe(root, rel):
        candidate = root / rel
        pkg_init = candidate / '__init__.py'
        mod_file = candidate.with_suffix('.py') if candidate.suffix != '.py' else candidate
        return pkg_init, mod_file, candidate

    @classmethod
    def find_spec(cls, fullname, path=None, target=None):
        if not fullname.startswith('coco_src.'):
            return None
        rel = fullname[len('coco_src.'):].replace('.', '/')
        file_spec = None
        search = []
        for root in _LOCAL_ROOTS:
            pkg_init, mod_file, candidate = cls._probe(root, rel)
            if pkg_init.is_file() or candidate.is_dir():
                search.append(str(candidate))
                if file_spec is None and pkg_init.is_file():
                    file_spec = pkg_init
            elif mod_file.is_file() and file_spec is None:
                file_spec = mod_file
        if file_spec is not None or search:
            if file_spec is not None:
                spec = importlib.util.spec_from_file_location(fullname, file_spec)
            else:
                spec = importlib.machinery.ModuleSpec(fullname, None, is_package=True)
            if search:
                spec.submodule_search_locations = search
            return spec
        if rel in _HOST_FALLBACK_ALLOWED and _HOST.is_dir():
            pkg_init, mod_file, candidate = cls._probe(_HOST, rel)
            if pkg_init.is_file() or candidate.is_dir():
                if pkg_init.is_file():
                    spec = importlib.util.spec_from_file_location(fullname, pkg_init)
                else:
                    spec = importlib.machinery.ModuleSpec(fullname, None, is_package=True)
                spec.submodule_search_locations = [str(candidate)]
                return spec
            if mod_file.is_file():
                return importlib.util.spec_from_file_location(fullname, mod_file)
            return None
        if _HOST.is_dir():
            pkg_init, mod_file, candidate = cls._probe(_HOST, rel)
            if candidate.is_dir() or mod_file.is_file() or pkg_init.is_file():
                raise ModuleNotFoundError(
                    'COCO 引擎镜像缺少模块 coco_src.%s：已禁止回退宿主 src（避免 coco 战斗层混用 ok-ww 角色/任务）'
                    % rel.replace('/', '.'),
                    name=fullname,
                )
        return None


def _install_finder():
    if not any(type(f).__name__ == '_CocoSrcFinder' for f in sys.meta_path):
        sys.meta_path.insert(0, _CocoSrcFinder())


_install_finder()

# 让顶层名 `coco_src` 也解析到本模块，插件代码的 from coco_src... 与
# namespace 加载共享同一棵模块树。
sys.modules.setdefault('coco_src', sys.modules[__name__])


def _register_manifest_tasks():
    """把 manifest 声明的任务模块在 namespace 与顶层两个名字下指向同一模块。"""
    try:
        manifest = json.loads((_PLUGIN / 'manifest.json').read_text(encoding='utf-8'))
    except Exception:
        return
    for entry in manifest.get('tasks', []) or []:
        mod_path = entry[0] if isinstance(entry, (list, tuple)) else entry
        if not isinstance(mod_path, str) or not mod_path.startswith('coco_src.'):
            continue
        rest = mod_path[len('coco_src.'):]
        try:
            module = importlib.import_module(mod_path)
        except Exception:
            continue
        parts = rest.split('.')
        for i in range(1, len(parts) + 1):
            sub = '.'.join(parts[:i])
            try:
                sys.modules.setdefault(f'{__name__}.{sub}', sys.modules['coco_src.' + sub])
            except KeyError:
                pass


_register_manifest_tasks()


def _register_host_combat_provider() -> str:
    """向 OKWW-GB 宿主注册战斗提供者：插件启用时由 coco 任务接管自动战斗/刷4C。

    宿主只认通用契约（ok.core.plugins.register_combat_provider）；旧宿主没有该接口时
    静默跳过（插件任务仍可在自己的页签里用）。插件停用/卸载后宿主按 namespace 自动
    还原原生任务，不需要插件反向操作。
    """
    try:
        from ok.core.plugins import register_combat_provider
    except Exception:
        return 'no-host-api'
    try:
        register_combat_provider({
            'namespace': 'ok_coco_battle',
            'replaces': {
                'AutoCombatTask': ('coco_src.combat_tasks', 'AutoCombatTask'),
                'FarmEchoTask': ('coco_src.combat_tasks', 'FarmEchoTask'),
            },
        })
        return 'ok'
    except Exception as error:  # noqa: BLE001
        try:
            from ok import Logger
            Logger.get_logger(__name__).error(f'战斗提供者注册失败 {error}')
        except Exception:
            pass
        return f'failed({type(error).__name__})'


_HOST_COMBAT_PROVIDER = _register_host_combat_provider()


def register_keybar_basic_settings(global_config=None) -> str:
    """把悬浮按键框开关/位置挂进宿主设置页「游戏」分组（Basic Options）。

    上游 coco-ww 在 config.py 里静态调用 keybar.add_settings(basic)；OKWW-GB 不在宿主
    config.py 里写插件设置，改为插件加载时（TaskManager 初始化、主窗口/设置页构建之前）
    把两个键补进宿主已创建的 Basic Options ConfigOption 与 Config 实例，设置页即出现
    「悬浮按键框」开关与「按键框位置」下拉（位置随开关显示），存宿主用户配置。
    """
    try:
        from ok import og
        from coco_src.keybar import PLACE, SHOW, add_settings
        gc = global_config if global_config is not None else getattr(og, 'global_config', None)
        if gc is None:
            return 'no-global-config'
        option = (getattr(gc, 'config_options', {}) or {}).get('Basic Options')
        config = (getattr(gc, 'configs', {}) or {}).get('Basic Options')
        if option is None or config is None:
            return 'no-basic-options'
        if not getattr(option, '_keybar_settings_added', False):
            add_settings(option)
            option._keybar_settings_added = True
        for key, default in ((SHOW, False), (PLACE, '上方')):
            if key not in config:
                config[key] = default
        return 'ok'
    except Exception as error:  # noqa: BLE001
        try:
            from ok import Logger
            Logger.get_logger(__name__).error(f'keybar 设置注册失败 {error}')
        except Exception:
            pass
        return f'failed({type(error).__name__})'


_KEYBAR_SETTINGS_REGISTERED = register_keybar_basic_settings()
