"""OKWW-GB 宿主桥：coco 引擎的「自动战斗」「刷4C声骸」任务包装。

coco-ww 的 src_mirror 任务直接以 coco_src 命名空间运行，但宿主 ok-ww 自己的
src.task.AutoCombatTask / src.task.FarmEchoTask 用的是另一套角色实现。若插件不
注册自己的任务，HomeTab 会回退到宿主任务，把 coco 队伍宏塞进 ok-ww 角色 → 崩。

这里做三件事：
1. 继承 coco 镜像任务类，保持类名仍是 AutoCombatTask / FarmEchoTask，让
   `-t 任务名` 与任务页索引顺序和宿主一致；TaskManager 的战斗提供者把宿主原生
   同名任务原地换成这两个插件任务（插件停用自动还原宿主任务）。
2. 配置存独立的 configs/CocoAutoCombatTask.json / CocoFarmEchoTask.json，不与
   宿主同名任务共用一份配置（宿主配置类名就是文件名）。
3. 首次创建时从宿主旧配置 AutoCombatTask.json / FarmEchoTask.json 迁移两边兼容的
   键（类型一致才迁，旧文件不动），已存在的 coco 配置不覆盖。
4. 刷4C 补回「限时提前开放」处理（宿主 v4.0.1.11 已修，coco 镜像 v2.0.10 尚无）：
   点「直接挑战」后先弹的剧情确认提示要点掉；讨伐强敌确认后可能直接加载进副本、
   跳过地图和编队界面；素材获取列表还开着时不能用地图/队伍界面特征误判。
5. 「重新挑战」点击复核（v3.0.2）：镜像 do_run 是 等按钮→点一次→wait_in_team_and_world(120)，
   点一次被游戏吞掉就只剩 120 秒盲等然后停任务；在桥接层复核弹窗是否还在，还在就重新取框再点。
6. 刷4C 声骸拾取（v3.0.5，群友 2026-12-28 反馈「跑过去捡声骸跑一半 BOSS 又刷新」）：
   梦魇声骸击败后几秒就自动刷新下一个 BOSS（3.8「连续挑战模式」下重新挑战直接刷怪不读条）。
   参考 WWA「边打边捡」的思路 + 保留原版走路顺序，三件事都只在桥接层、不动 src_mirror：
   ① 战斗中顺手拾取：镜像 on_combat_check 只在「非副本」时调 pick_f，且只认 F 图标；
      这里改成战斗检查时（0.5s 节流）看一眼屏幕有没有「吸收/Absorb」F 提示，有才按 F 吸走并计数
      ——没捡的声骸留在原地，下一场战斗中靠近了自然吸走，不跟刷新窗口硬抢；
   ② 按 F 后只短暂确认一次领奖弹窗（0.2s + 0.4s；原版 1s + 1.5s 轮询，声骸吸收无领奖窗必等满）；
   ③ 走路顺序保持镜像原版「先退 1 秒 → 再进 3 秒」（不覆写 walk_find_echo），方向覆盖不退化。
"""
import ctypes
import importlib
import os
import re
import sys
import threading
import time
import weakref

from ok import Logger
from ok.util.config import Config
from ok.util.file import get_relative_path, read_json_file

from coco_src.task import BossBook
from coco_src.task.AutoCombatTask import AutoCombatTask as _CocoAutoCombatTask
from coco_src.task.FarmEchoTask import FarmEchoTask as _CocoFarmEchoTask
from coco_src.task.task_icons import task_icon

logger = Logger.get_logger(__name__)

# 点完 Boss 行按钮后：讨伐强敌「限时提前开放」首领确认剧情提示后直接加载进副本，
# 跳过地图和编队界面——用它把「已直达副本」与普通 True/False 区分开。
DIRECT_REALM = object()
EARLY_TRAVEL_TEXT = '提前到达目标位置可能影响剧情体验是否确认前往'
TEAM_SCREEN_FEATURES = ('team_start_challenge', 'team_close')


def _config_path(name):
    return get_relative_path(Config.config_folder, f'{name}.json')


def _compatible(default, value):
    """只迁移类型兼容的值（bool 与 int/float 不混，避免 _enabled 被当数字/字符串）。"""
    if isinstance(default, bool):
        return isinstance(value, bool)
    if isinstance(default, (int, float)):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return False
        if isinstance(default, int) and not isinstance(value, int):
            return float(value).is_integer()
        return True
    return isinstance(value, type(default))


def _coerce(default, value):
    if isinstance(default, float) and isinstance(value, int) and not isinstance(value, bool):
        return float(value)
    if isinstance(default, int) and isinstance(value, float) and not isinstance(value, bool):
        return int(value)
    return value


def _load_plugin_config(task, config_name, legacy_name):
    target_path = _config_path(config_name)
    legacy_path = _config_path(legacy_name)
    first_load = not os.path.exists(target_path)
    config = Config(config_name, task.default_config, validator=task.validate)
    if first_load:
        legacy = read_json_file(legacy_path)
        if isinstance(legacy, dict):
            migrated = []
            for key, value in legacy.items():
                if key not in task.default_config:
                    continue
                if not _compatible(task.default_config[key], value):
                    continue
                value = _coerce(task.default_config[key], value)
                if config.get(key) != value:
                    config[key] = value
                migrated.append(key)
            if migrated:
                logger.info(f'migrated legacy config {legacy_name} -> {config_name}: '
                            f"{', '.join(sorted(migrated))}")
    task.config = config


# 对话/剧情界面右上角的按钮（自动播放 / 隐藏 / 关闭）：有这些就是剧情对话，不是战斗挑战。
# 剧情副本（如夜之城剧情秘境）在 coco 上游的 in_realm() 里同样算「副本」，按 F 推进对话会被
# AutoCombatTask.should_start_combat_by_key 当成「按 F 开始战斗」→ 误开自动战斗（2027-01-02 反馈）。
DIALOG_UI_LABELS = ('btn_dialog_close', 'btn_auto_play_dialog', 'btn_dialog_eye')

# ---- 重开 / 暂停菜单快速刹停（v3.0.9，GB 适配）----
# 工坊队伍宏多是长循环；按 ESC 弹出暂停菜单、或重开进入加载黑屏后，原先要等
# CombatCheck 的常规脱战判定（宏无怪 5s + 队伍 HUD 丢失 8s，或 target_enemy 超时 3s），
# 期间宏还在空按、角色实例也留在旧状态，下一局按 F 不一定从启动轴第 1 帧开始。
# 参考 Ryshcyn/ok-team-workshop 1.1.9 FStartCompat 的思路按 GB 结构重写：
# - 后台 50ms 线程只读物理 ESC 上升沿（脚本自己按的 ESC 记时间过滤）与
#   executor._last_frame 的纯黑加载屏（200ms 采样、连续 >=0.35s）；
# - 战斗线程只在 AutoCombatTask.sleep()/next_frame() 里查两个布尔位（不识别图、不清帧缓存）；
# - 命中后 reset_auto_combat（清 chars/freeze_durations + 脱战状态）并抛 NotInCombatException；
# - run_auto_combat 正常结束也清空 chars，下一局按 F 从启动轴第 1 帧开始；
# - 只作用于 AutoCombatTask，不改上游镜像文件、不加设置项、不改任何默认值。
_GB_ESC_VK = 0x1B
_GB_ESC_POLL_INTERVAL = 0.05
_GB_BLACK_POLL_INTERVAL = 0.20
_GB_BLACK_STOP_SECONDS = 0.35
_GB_BLACK_PIXEL_MAX = 12
_GB_ESC_SETTLE_SECONDS = 0.15
_GB_ESC_CHECK_WINDOW = 2.0
_GB_SELF_ESC_GRACE = 0.25


def _gb_is_black_frame(frame):
    """纯黑加载屏快速判定：32 步长抽样取最大值（不拷贝、亚毫秒）。"""
    if frame is None:
        return False
    try:
        shape = getattr(frame, 'shape', None)
        if not shape or len(shape) < 2 or shape[0] < 32 or shape[1] < 32:
            return False
        sample = frame[::32, ::32]
        return int(sample.max()) < _GB_BLACK_PIXEL_MAX
    except Exception:
        return False


def _gb_foreground(task):
    try:
        fn = getattr(task, 'is_game_foreground', None)
        if callable(fn):
            return bool(fn())
        hwnd = getattr(task, 'hwnd', None)
        return bool(hwnd is not None and hwnd.is_foreground())
    except Exception:
        return False


def _gb_task_paused(task):
    try:
        if getattr(task, 'paused', False):
            return True
        executor = getattr(task, 'executor', None) or getattr(task, '_executor', None)
        return bool(getattr(executor, 'paused', False)) if executor is not None else False
    except Exception:
        return False


def _gb_self_esc_active(task):
    return bool(getattr(task, '_gb_self_esc_down', False)
                or time.monotonic() < getattr(task, '_gb_self_esc_until', 0.0))


def _gb_note_self_esc(task, down_time=None):
    """脚本自己按 ESC 前登记（按住 / 定时两种），避免被当成玩家按的物理 ESC。"""
    if down_time is None:
        task._gb_self_esc_down = True
        return
    try:
        wait = float(down_time)
    except (TypeError, ValueError):
        wait = 0.02
    task._gb_self_esc_until = max(getattr(task, '_gb_self_esc_until', 0.0),
                                  time.monotonic() + wait + _GB_SELF_ESC_GRACE)


def _gb_note_self_esc_up(task):
    task._gb_self_esc_down = False
    task._gb_self_esc_until = max(getattr(task, '_gb_self_esc_until', 0.0),
                                  time.monotonic() + _GB_SELF_ESC_GRACE)


def _gb_clear_abort_flags(task):
    task._gb_abort_combat = False
    task._gb_abort_reason = ''
    task._gb_esc_check_pending = False
    task._gb_esc_check_at = 0.0


class _GbAbortWatcher:
    """后台监听物理 ESC 与加载黑屏（整个进程一个 daemon 线程，弱引用当前自动战斗任务）。"""

    def __init__(self):
        self._task_ref = None
        self._started = False

    def register(self, task):
        self._task_ref = weakref.ref(task)
        if not self._started and sys.platform == 'win32':
            self._started = True
            threading.Thread(target=self._watch, name='ok_coco_fast_abort_watch', daemon=True).start()

    def _task(self):
        return self._task_ref() if self._task_ref is not None else None

    def _watch(self):
        try:
            get_key_state = ctypes.windll.user32.GetAsyncKeyState
            get_key_state.restype = ctypes.c_short
        except Exception as err:
            logger.warning(f'快速刹停: 读不了键盘 ({err}), ESC 检测不可用')
            get_key_state = None
        was_down = False
        black_since = 0.0
        last_black_poll = 0.0
        while True:
            try:
                task = self._task()
                if task is not None:
                    down = bool(get_key_state(_GB_ESC_VK) & 0x8000) if get_key_state is not None else False
                    was_down = self.on_esc_sample(down, was_down, task)
                    now = time.monotonic()
                    if now - last_black_poll >= _GB_BLACK_POLL_INTERVAL:
                        last_black_poll = now
                        black_since = self.poll_black(task, now, black_since)
            except Exception as err:
                logger.error(f'快速刹停: 监视线程出错 ({err})')
            time.sleep(_GB_ESC_POLL_INTERVAL)

    def on_esc_sample(self, down, was_down, task):
        """物理 ESC 上升沿：在战斗中且不在暂停态时挂一个待核对标记（下个 tick 核队伍 HUD）。"""
        if down and not was_down and _gb_foreground(task) and not _gb_task_paused(task):
            if _gb_self_esc_active(task):
                logger.debug('快速刹停: 脚本自己按的 ESC, 忽略')
            elif getattr(task, '_in_combat', False):
                task._gb_esc_check_pending = True
                task._gb_esc_check_at = time.time()
                logger.debug('快速刹停: 检测到物理 ESC')
        return down

    def poll_black(self, task, now, black_since):
        """检查缓存的最近一帧是否为持续纯黑（重开加载屏）：返回新的起始时刻。"""
        if not getattr(task, '_in_combat', False) or _gb_task_paused(task):
            return 0.0
        executor = getattr(task, 'executor', None) or getattr(task, '_executor', None)
        frame = getattr(executor, '_last_frame', None) if executor is not None else None
        if not _gb_is_black_frame(frame):
            return 0.0
        if black_since <= 0:
            return now
        if now - black_since >= _GB_BLACK_STOP_SECONDS:
            task._gb_abort_reason = 'loading screen'
            task._gb_abort_combat = True
            logger.info('快速刹停: 检测到重开加载黑屏')
            return 0.0
        return black_since


_GB_ABORT_WATCHER = _GbAbortWatcher()


def _gb_ensure_watcher(task):
    _GB_ABORT_WATCHER.register(task)


def _gb_abort_and_reset(task, reason):
    """立即收手并清空角色实例（下一局按 F 从启动轴第 1 帧开始）。"""
    logger.info(f'快速刹停: {reason}, 停止战斗并清空角色实例')
    _gb_clear_abort_flags(task)
    try:
        task.log_info(f'重开/暂停检测({reason}): 立即停止战斗并重置启动轴')
    except Exception:
        pass
    reset = getattr(task, 'reset_auto_combat', None)
    if callable(reset):
        reset(f'fast abort: {reason}')
    else:
        try:
            task.reset_to_false(f'fast abort: {reason}')
        except Exception:
            task._in_combat = False
        task.chars = [None, None, None]
        task.freeze_durations = []
    from coco_src.task.BaseCombatTask import NotInCombatException
    raise NotInCombatException(f'fast abort: {reason}')


def _gb_fast_abort_check(task):
    """战斗线程快路径：无标记直接返回；命中后收手（抛脱战）或核对 ESC 后是否只剩暂停菜单。"""
    if getattr(task, '_gb_abort_combat', False):
        reason = getattr(task, '_gb_abort_reason', '') or 'loading screen'
        _gb_abort_and_reset(task, reason)
        return True
    if not getattr(task, '_gb_esc_check_pending', False):
        return False
    elapsed = time.time() - getattr(task, '_gb_esc_check_at', 0.0)
    if elapsed < _GB_ESC_SETTLE_SECONDS:
        return False
    if elapsed > _GB_ESC_CHECK_WINDOW:
        task._gb_esc_check_pending = False
        return False
    task._gb_esc_check_pending = False
    try:
        in_team_ok = bool(task.in_team()[0])
    except Exception:
        in_team_ok = True
    if not in_team_ok:
        _gb_abort_and_reset(task, 'pause menu')
        return True
    return False


class AutoCombatTask(_CocoAutoCombatTask):
    """coco 引擎自动战斗（宿主战斗提供者替换 src.task.AutoCombatTask）。"""

    COCO_CONFIG_NAME = 'CocoAutoCombatTask'
    LEGACY_CONFIG_NAME = 'AutoCombatTask'

    def load_config(self):
        _load_plugin_config(self, self.COCO_CONFIG_NAME, self.LEGACY_CONFIG_NAME)

    def is_dialogue_ui_visible(self):
        """屏幕上是不是剧情/对话界面（看右上角的对话按钮）。"""
        for name in DIALOG_UI_LABELS:
            try:
                if self.find_one(name, threshold=0.75):
                    return True
            except Exception:
                continue
        return False

    _gb_abort_combat = False
    _gb_abort_reason = ''
    _gb_esc_check_pending = False
    _gb_esc_check_at = 0.0
    _gb_self_esc_down = False
    _gb_self_esc_until = 0.0

    def should_start_combat_by_key(self):
        """GB 适配：剧情/对话界面里按下 F（推进对话/交互）不开战，直接作废这次按键。

        上游只按 in_realm() 判断副本，剧情副本与挑战副本画面特征一样；这里在真正判 F 之前
        先排除对话界面（按钮模板来自宿主 assets/templates，阈值 0.75 防误判）。
        """
        _gb_ensure_watcher(self)
        pressed = self.last_f_press()
        if pressed > self._f_consumed and self.is_dialogue_ui_visible():
            self._f_consumed = pressed
            self.log_info('F 开始战斗: 对话/剧情界面, 忽略')
            return False
        return super().should_start_combat_by_key()

    # ---- 重开 / 暂停菜单快速刹停（v3.0.9）----

    def enable(self):
        _gb_clear_abort_flags(self)
        _gb_ensure_watcher(self)
        return super().enable()

    def combat_end(self):
        _gb_clear_abort_flags(self)
        return super().combat_end()

    def reset_auto_combat(self, reason):
        _gb_clear_abort_flags(self)
        return super().reset_auto_combat(reason)

    def run_auto_combat(self):
        _gb_ensure_watcher(self)
        ret = super().run_auto_combat()
        if ret:
            # 离场后清空角色实例：下一局按 F 重新 load_chars，从启动轴第 1 帧开始
            self.chars = [None, None, None]
            self.freeze_durations = []
            _gb_clear_abort_flags(self)
        return ret

    def sleep(self, timeout):
        res = super().sleep(timeout)
        if getattr(self, '_gb_abort_combat', False) or getattr(self, '_gb_esc_check_pending', False):
            _gb_fast_abort_check(self)
        return res

    def next_frame(self):
        frame = super().next_frame()
        if getattr(self, '_gb_abort_combat', False) or getattr(self, '_gb_esc_check_pending', False):
            _gb_fast_abort_check(self)
        return frame

    def send_key(self, key, *args, **kwargs):
        if str(key).strip().lower() == 'esc':
            down_time = kwargs.get('down_time', args[0] if args else 0.02)
            _gb_note_self_esc(self, down_time)
        return super().send_key(key, *args, **kwargs)

    def send_key_down(self, key, *args, **kwargs):
        if str(key).strip().lower() == 'esc':
            _gb_note_self_esc(self)
        return super().send_key_down(key, *args, **kwargs)

    def send_key_up(self, key, *args, **kwargs):
        try:
            return super().send_key_up(key, *args, **kwargs)
        finally:
            if str(key).strip().lower() == 'esc':
                _gb_note_self_esc_up(self)


# 刷4C 旧的「第几个」序号项：coco-ww 已改为按 Boss 名字选（on_create 里把旧序号换算成
# 名字；外文客户端名字不可用时仍按序号兜底）。宿主设置页会列出 default_config 全部键，
# 这里只在界面隐藏，键本身保留给旧配置换算与外文兜底（v3.0.1）。
LEGACY_SERIAL_KEYS = (
    'Which Weekly Boss to Teleport',
    'Which Boss Challenge to Teleport',
    'Which Special Nightmare to Teleport',
)


def hide_legacy_serial_settings(task):
    """旧序号项只在设置页隐藏：键仍在 default_config/配置里（旧配置换算、外文兜底用）。"""
    for key in LEGACY_SERIAL_KEYS:
        task.config_type[key] = {'hidden': True}


# ---- 宿主 v4.0.3+ 能力（旧宿主缺模块时静默降级，插件仍能加载）----
CLOUD_RESTART_DEFAULT = '0'


def _host_module(name):
    """取宿主模块（如 src.task.boss_picker / src.cloud_restart）；旧宿主没有就返回 None。"""
    try:
        return importlib.import_module(name)
    except Exception:
        return None


def _cloud_auto_restart_enabled(task) -> bool:
    """云鸣潮 + 传送进本 + 用户把「Cloud Error Restarts」调大于 0 时才自动重启浏览器续刷。

    同宿主 v4.0.3 FarmEchoTask._cloud_auto_restart_enabled：本地客户端 / 没开传送 / 一条龙顺手调用
    （DailyTask 调 run 时 executor.current_task 不是自己）都不重启；重开浏览器要重新排队，默认关。
    """
    try:
        if getattr(getattr(task, 'executor', None), 'current_task', task) is not task:
            return False
        teleport = getattr(task, 'teleport_to_boss_enabled', None)
        is_browser = getattr(task, 'is_browser', None)
        if not (teleport and teleport() and is_browser and is_browser()):
            return False
        cloud = _host_module('src.cloud_restart')
        return cloud is not None and cloud.restart_limit(task) > 0
    except Exception as error:  # noqa: BLE001 设备就绪前取不到，按不启用
        logger.debug(f'farm 4c cloud restart check failed: {error}')
        return False


class FarmEchoTask(_CocoFarmEchoTask):
    """coco 引擎刷4C声骸（宿主战斗提供者替换 src.task.FarmEchoTask）。"""

    COCO_CONFIG_NAME = 'CocoFarmEchoTask'
    LEGACY_CONFIG_NAME = 'FarmEchoTask'

    CLOUD_RESTART_OPTIONS = ['0', '1', '3', '5']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # 旧「传送到第几个周常Boss/Boss挑战/特异梦魇」不在设置页出现（v3.0.1）：
        # 选 Boss 走 Boss 名字下拉 / 头像图鉴；序号只留给旧配置一次性换算与外文兜底。
        hide_legacy_serial_settings(self)
        self._add_gb_options()
        self._setup_portrait_picker()
        # 宿主原生刷4C归在 Daily Activities 分组；保持任务页分组一致
        self.group_name = 'Daily Activities'
        self.group_icon = task_icon('category-daily')
        self._direct_realm = False

    def load_config(self):
        _load_plugin_config(self, self.COCO_CONFIG_NAME, self.LEGACY_CONFIG_NAME)

    # ---- GB 选项与能力对齐宿主（v3.0.7）：云游戏出错重启 + 4C 头像图鉴选 Boss ----
    def _add_gb_options(self):
        """云游戏出错重启次数（同宿主 v4.0.3+ FarmEchoTask；默认 0 关闭）。"""
        self.default_config.setdefault('Cloud Error Restarts', CLOUD_RESTART_DEFAULT)
        self.config_description.update({
            'Cloud Error Restarts': 'Cloud game only: how many times the browser may restart after a freeze, '
                                    'a disconnect or a screen that keeps timing out, before the task stops. '
                                    '0 keeps the old behaviour (no restart). Entering the cloud game again can '
                                    'queue or use play time, so this is off by default.',
        })
        self.config_type['Cloud Error Restarts'] = {'type': "drop_down",
                                                    'options': list(self.CLOUD_RESTART_OPTIONS)}

    def _setup_portrait_picker(self):
        """宿主 v4.0.3+ 有 boss_picker：战歌重奏/讨伐强敌改用头像图鉴选（与宿主原生任务同一套模板/补录/
        自动切战斗配置）；旧宿主没有就沿用镜像的按名字下拉。特异梦魇两边都按名字选（上游图鉴不覆盖）。"""
        picker = _host_module('src.task.boss_picker')
        self._boss_picker = picker
        if picker is None:
            return
        for key in picker.IDS.values():
            self.default_config.setdefault(key, 0)
        sub = self.config_type.get('Teleport to Boss', {}).get('sub_configs')
        if isinstance(sub, dict):
            sub['Weekly Challenge'] = ['Which Weekly Boss to Teleport', 'Boss Level']
            sub['Boss Challenge'] = ['Which Boss Challenge to Teleport', 'Boss Level']
        # 两个旧序号键交给宿主 boss_picker.install_ui 装头像选择器（先清掉 hidden）
        for key in ('Which Weekly Boss to Teleport', 'Which Boss Challenge to Teleport'):
            self.config_type[key] = {}
        # GB 旧按名字选的配置键只给升级迁移：隐藏保留（旧配置不丢）
        for key in ('Weekly Boss Name', 'Boss Challenge Name'):
            self.config_type[key] = {'hidden': True}

    def post_init(self):
        try:
            super().post_init()
        except Exception:  # noqa: BLE001
            pass
        if getattr(self, '_boss_picker', None) is not None:
            self._migrate_name_selection_to_portrait()
            self._install_portrait_ui()

    def _migrate_name_selection_to_portrait(self):
        """旧配置按名字选的战歌/讨伐 Boss → 头像图鉴编号（同名表 1:1，OCR 异体字归一）。"""
        picker = self._boss_picker
        try:
            for mode, name_key in ((picker.WEEKLY, 'Weekly Boss Name'), (picker.FIELD, 'Boss Challenge Name')):
                if self.config.get(picker.IDS[mode], 0):
                    continue
                realm = BossBook.realm_of(self.config.get(name_key) or '')
                if not realm:
                    continue
                wanted = BossBook.norm(realm)
                code = next((i for i, label in enumerate(picker.NAMES[mode], start=1)
                             if BossBook.norm(label) == wanted), None)
                if code:
                    logger.info(f'migrate {name_key}={realm} -> {picker.IDS[mode]}={code}')
                    self.config[picker.IDS[mode]] = code
        except Exception as e:  # noqa: BLE001 迁移失败不挡任务
            logger.warning(f'migrate legacy boss selection failed: {e}')

    def _install_portrait_ui(self):
        picker = self._boss_picker
        try:
            locale = self.executor.locale
            language = locale.name() if hasattr(locale, 'name') else str(locale)
            if language == 'zh_CN' or self.game_lang == 'zh_CN' or any(
                    self.config.get(key) for key in picker.IDS.values()):
                picker.install_ui(self)
        except Exception as exc:  # noqa: BLE001
            logger.info(f'Boss portrait editor unavailable: {exc}')

    def click_book_target_by_name(self, category, target='', serial=0, max_pages=30):
        """选了头像图鉴目标（战歌重奏/讨伐强敌）时按头像+标题模板逐行找人（不按位置猜）；
        否则走上游镜像的按名字/序号选择（特异梦魇 / 外文客户端 / 旧宿主）。"""
        picker = getattr(self, '_boss_picker', None)
        selection = None
        if picker is not None and self.config.get('Teleport to Boss') in picker.IDS:
            selection = picker.selected(self.config)
        if selection is None:
            return super().click_book_target_by_name(category, target, serial, max_pages)
        if self.game_lang != 'zh_CN':
            raise RuntimeError('F2 portrait matching requires a Simplified Chinese game client')
        mode, code, name, sample = selection
        button = picker.BossRows.select(self, mode, name, sample)
        self.draw_boxes(boxes=button, color='red')
        self.click(button, after_sleep=.8)
        self.book_button_kind = None
        self.info_set('Teleport to Boss', f'{mode} {name}')
        logger.info(f'boss book: clicked portrait target {name}')
        return name

    def run(self, retries=3):
        """云鸣潮 + 传送进本 + 「Cloud Error Restarts」>0 时，出错重启浏览器再传送回首领续刷（同宿主 v4.0.3+）。"""
        cloud = _host_module('src.cloud_restart')
        if cloud is not None and _cloud_auto_restart_enabled(self):
            self.log_info('cloud game: on error the browser will restart and teleport back to the boss')
            return cloud.run_with_cloud_restart(self, lambda: self._farm_once(retries),
                                                name=getattr(self, 'name', None))
        return super().run(retries)

    def _farm_once(self, retries=3):
        return super().run(retries)

    # ---- 「重新挑战」点击复核（v3.0.2，群友 2026-12-26 反馈挂机 4 小时被一次空点击停掉） ----
    # 镜像 do_run 的副本内重开：send esc → wait_click_feature('claim_cancel_button_hcenter_vcenter',
    # relative_x=2, settle_time=1) 点左键「重新挑战」→ wait_in_team_and_world(120)。
    # 点击一旦被游戏吞掉（偶发丢点击/界面过渡），弹窗留在原地，120 秒盲等超时就抛异常停任务。
    # 不改镜像：拦截这次带 relative_x=2 的点按钮，点完复核弹窗是否还在，还在就重读按钮框再点。
    RECHALLENGE_MAX_CLICKS = 3
    RECHALLENGE_STILL_OPEN_AFTER = 3.0

    def wait_click_feature(self, feature, *args, **kwargs):
        clicked = super().wait_click_feature(feature, *args, **kwargs)
        if (clicked and feature == 'claim_cancel_button_hcenter_vcenter'
                and kwargs.get('relative_x') == 2):
            self.rechallenge_click_verify()
        return clicked

    def rechallenge_click_verify(self):
        """在「确认离开」弹窗点过「重新挑战」后复核：宽限期后弹窗仍在=点击没生效，重点（共最多 3 次）。"""
        for _ in range(self.RECHALLENGE_MAX_CLICKS - 1):
            clicked_at = time.time()
            result = self.wait_until(lambda: self._rechallenge_after_click(clicked_at),
                                     time_out=self.RECHALLENGE_STILL_OPEN_AFTER + 10)
            if result != 'dialog':
                return
            box = self.wait_until(lambda: self.find_one('claim_cancel_button_hcenter_vcenter'), time_out=5)
            if not box:
                return
            logger.warning('rechallenge dialog still open after click, clicking it again')
            self.click_box(box, relative_x=2, after_sleep=0.2)

    def _rechallenge_after_click(self, clicked_at):
        """'loaded' 已回队伍/大世界；'dialog' 宽限期后弹窗仍在=点击被吞要重点；'loading' 弹窗已消失。"""
        if self.in_team_and_world():
            return 'loaded'
        if time.time() - clicked_at < self.RECHALLENGE_STILL_OPEN_AFTER:
            return None
        if self.find_one('claim_cancel_button_hcenter_vcenter'):
            return 'dialog'
        return 'loading'

    # ---- 「限时提前开放」兼容（宿主 v4.0.1.11 已修，coco 镜像 v2.0.10 尚无） ----

    def _early_travel_confirm(self):
        """识别「限时提前开放」首领的剧情提示，返回「确认」按钮框；不像/读不全返回 None。

        必须同时满足：列表左「取消」按钮模板在、OCR 完整读到提示文案、左侧只有一个「取消」、
        右侧只有一个「确认」。避免把结晶波片不足等其它双按钮弹窗当成它点掉。
        """
        if not self.find_one('claim_cancel_button_hcenter_vcenter'):
            return None
        message = ''.join(b.name for b in self.ocr(0.286, 0.438, 0.714, 0.527) or [])
        if re.sub(r'[\s,，.。?？]', '', message) != EARLY_TRAVEL_TEXT:
            return None
        left = self.ocr(0.23, 0.59, 0.45, 0.67) or []
        right = self.ocr(0.55, 0.59, 0.77, 0.67) or []
        if len(left) == len(right) == 1 and left[0].name.strip() == '取消' and right[0].name.strip() == '确认':
            return right[0]
        return None

    def _book_page_open(self):
        # 素材获取列表还开着（弹窗/页面切换前）：boss_proceed 在列表页匹配度 ~0.99，而
        # default_threshold=0.8 下 fast_travel_custom/remove_custom/team_close 会在列表页/弹窗误匹配。
        return self.find_one('boss_proceed', threshold=0.9) is not None

    def wait_after_book_click(self):
        """点完「直接挑战/前往」后等目标界面；True=队伍/等级界面，False=地图传送。

        覆盖上游镜像的 10 秒干等（v2.0.10 没有「限时提前开放」处理）：
        - 「限时提前开放」首领点「直接挑战」会先弹「提前到达目标位置可能影响剧情体验，
          是否确认前往？」，不点掉就永远等不到队伍界面（群友实测：点海维夏后界面仍停在
          素材获取列表页，team_start_challenge 10 秒超时）；
        - 确认后讨伐强敌可能直接加载进副本、跳过地图和编队界面（记 _direct_realm，
          后续不再点等级/开启挑战）；
        - 列表还开着时返回 None 继续等，不让地图/队伍特征在列表页误判。
        其它传送模式（梦魇祓除等）仍走上游原逻辑。
        """
        mode = self.config.get('Teleport to Boss')
        if mode not in ('Weekly Challenge', 'Boss Challenge'):
            self._direct_realm = False
            return super().wait_after_book_click()
        direct = mode == 'Boss Challenge'
        self._direct_realm = False
        kind = getattr(self, 'book_button_kind', None)
        features = (list(TEAM_SCREEN_FEATURES) if kind == 'challenge' else
                    ['fast_travel_custom', 'gray_teleport', 'remove_custom', *TEAM_SCREEN_FEATURES])

        def destination(check_story):
            if check_story and self._early_travel_confirm():
                return 'story'
            if direct and self.in_team()[0] and self.in_realm():
                return DIRECT_REALM
            if self._book_page_open():
                return None
            feature = self.find_one(features, threshold=0.88)
            if feature:
                return feature.name

        def wait(check_story):
            return self.wait_until(lambda: destination(check_story), time_out=120 if direct else 20,
                                   settle_time=0.5, raise_if_not_found=True)

        state = wait(check_story=True)
        if state == 'story':
            self.next_frame()
            button = self._early_travel_confirm()
            if button:
                self.log_info(self.tr('early access prompt: confirmed, heading to the boss'))
                self.click(button, after_sleep=0.6)
            state = wait(check_story=False)
        if state is DIRECT_REALM:
            logger.info('boss book: loaded directly into the boss arena')
            self._direct_realm = True
            return True
        return state in TEAM_SCREEN_FEATURES

    def click_configured_boss_level(self):
        # 已直达副本：没有等级页可点
        if self._direct_realm:
            return None
        return super().click_configured_boss_level()

    def click_challenge_until_in_world(self, time_out=120, retry_interval=4):
        # 已直达副本：不用再点「单人挑战/开启挑战」，直接当成功
        if self._direct_realm:
            return True
        return super().click_challenge_until_in_world(time_out=time_out, retry_interval=retry_interval)

    # ---- 刷4C 声骸拾取（v3.0.5，2026-12-28 群友反馈「跑过去捡声骸跑一半 BOSS 又刷新」） ----
    # 梦魇声骸（梦魇·赫卡忒/凯尔匹等）击败后几秒就自动刷新下一个 BOSS（3.8 连续挑战模式下重新挑战
    # 直接刷怪不读条）；日志实测每轮从战斗退出到 BOSS 重新出现只有 ~3.5-7 秒。
    # 参考 WWA 的「边打边捡」+ 保留原版走路顺序，全部落在桥接层、不动 src_mirror：
    #  ① 战斗中顺手拾取：战斗检查时每 0.5s 看一眼屏幕有没有「吸收/Absorb」F 提示（只认文字提示，
    #     不盲按 F），有就按 F 吸走并计数；没捡的声骸留在原地，下一场战斗靠近了自然吸走；
    #  ② 按 F 后只短暂确认一次领奖弹窗（0.2s + 0.4s，原版 1s + 1.5s 轮询）；
    #  ③ 不覆写 walk_find_echo：保持镜像原版「先退 1 秒 → 再进 3 秒」，方向覆盖不退化。
    ECHO_PICK_AFTER_F_SLEEP = 0.2
    ECHO_CLAIM_CHECK_TIMEOUT = 0.4
    COMBAT_ECHO_PICK_INTERVAL = 0.5

    def on_combat_check(self):
        """战斗检查时顺手捡声骸（镜像原版只对「非副本」调 pick_f；这里统一只认「吸收」F 提示）。"""
        self._try_pick_echo_during_combat()
        self.in_realm_check(20)
        return True

    def _try_pick_echo_during_combat(self):
        """战斗中也顺手拾取：0.5s 节流，屏幕出现「吸收/Absorb」F 提示时按 F 吸走。"""
        now = time.monotonic()
        last = getattr(self, '_combat_echo_pick_at', 0.0)
        if last and now - last < self.COMBAT_ECHO_PICK_INTERVAL:
            return False
        self._combat_echo_pick_at = now
        target = self.absorb_echo_text()
        if not target or not self.find_f_with_text(target_text=target):
            return False
        picked = self._press_echo_f(handle_claim=True)
        if picked:
            self.incr_drop(True)
            logger.info('farm echo picked during combat')
        return bool(picked)

    def _press_echo_f(self, handle_claim):
        """按 F 拾取声骸：短暂确认一次领奖弹窗（不弹就立刻返回，省掉镜像的 1s+1.5s 空等）。"""
        self.send_key('f', after_sleep=self.ECHO_PICK_AFTER_F_SLEEP)
        if not handle_claim:
            return True
        if self.wait_until(self.has_claim, raise_if_not_found=False,
                           time_out=self.ECHO_CLAIM_CHECK_TIMEOUT):
            self.sleep(0.5)
            self.send_key('esc')
            self.sleep(0.5)
            return None
        logger.debug('found a echo picked')
        return True

    def pick_f(self, handle_claim=True):
        if self.find_one('pick_up_f_hcenter_vcenter', box=self.f_search_box, threshold=0.8):
            return self._press_echo_f(handle_claim)

    def pick_echo(self):
        if self.find_f_with_text(target_text=self.absorb_echo_text()):
            return self._press_echo_f(True)
