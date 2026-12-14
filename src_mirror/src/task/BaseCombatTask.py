import re
import time
import unicodedata
from decimal import Decimal, ROUND_UP, ROUND_DOWN

import cv2
import numpy as np

from ok import Logger, Config
from ok import color_range_to_bound
from ok import safe_get
from src import text_white_color
from coco_src.char import BaseChar
from coco_src.char.BaseChar import SwitchPriority, dot_color, CharPerformTimeout  # noqa
from coco_src.char.CharFactory import (
    _find_registered_char,
    apply_team_char_classes,
    char_dict,
    char_names,
    get_char_by_pos,
)
from coco_src.combat.CombatCheck import CombatCheck
from coco_src.task import con_ring
from coco_src.task.BaseWWTask import isolate_white_text_to_black, binarize_for_matching
from coco_src.task.BaseCombatTaskOk import (
    BaseCombatTaskOk,
    CharDeadException,
    CharRevivedException,
    NotInCombatException,
    TeamChangedException,
)
from coco_src.task.con_ring import con_colors, con_hud_visible  # noqa: con_colors 老队伍代码从这里 import

logger = Logger.get_logger(__name__)
cd_regex = re.compile(r'\d{1,2}\.\d')


mismatched_names = {
    "Douling": "Buling",
    "Xigelika": "Sigrika",
    "Linnai": "Lynae",
    "Luhesi": "Luuk Herssen",
    "Xiangliyao": "Xiangli Yao",
    "ShoreKeeper": "Shorekeeper",
    "Rover": "Rover",
    "YangYangSp": "Yangyang: Xuanling",
}


class BaseCombatTask(BaseCombatTaskOk):
    owns_switch_healer_config = False
    auto_refresh_team = False
    TEAM_CHECK_INTERVAL = 1.5
    TEAM_OLD_KEEP_THRESHOLD = 0.72
    TEAM_NEW_CONFIRM_THRESHOLD = 0.80
    TEAM_SINGLE_SWAP_THRESHOLD = 0.85
    """基础战斗任务类，封装了游戏"鸣潮"中角色自动化操作的通用逻辑。"""
    CD_OCR_REFERENCE_ASPECT_RATIO = 16 / 9
    hot_key_verified = False  # 热键是否已验证
    # 旧协奏算法记的满环面积。现在的读数不用它, 也不再更新; 留着给直接读它的老队伍代码 (见 count_rings)
    con_full_size = None
    freeze_durations = []  # 记录冻结/卡肉的持续时间
    if con_full_size is None:
        con_full_size = Config("_con_full_size", {
            "0": 0,
            "1": 0,
            "2": 0,
            "3": 0,
            "4": 0,
            "5": 0,
        })

    def __init__(self, *args, **kwargs):
        """初始化战斗任务。

        Args:
            *args: 传递给父类的参数。
            **kwargs: 传递给父类的关键字参数。
        """
        super().__init__(*args, **kwargs)
        self.chars = [None, None, None]  # 角色列表
        self.char_texts = ['char_1_text', 'char_2_text', 'char_3_text']  # 角色文本标识符列表
        self.mouse_pos = None  # 当前鼠标位置
        self.combat_start = 0  # 战斗开始时间戳
        self._abyss_force_combat_until = 0
        self._abyss_combat_active = False
        self._abyss_timer_checked_at = 0
        self._abyss_timer_value = None

        self.char_texts = ['char_1_text', 'char_2_text', 'char_3_text']
        self.add_text_fix({'Ｅ': 'e'})
        self.use_liberation = True
        # 由副本恢复循环维护: 本轮从信标直接进本时, 退本即回到信标并自动回血
        self.realm_entry_at_heal_point = False
        # (char, 上场时刻, 上限秒) 原生角色单次上场的硬超时, 见 BaseChar.PERFORM_HARD_TIMEOUT
        self.perform_watch = None
        self._team_check_at = 0.0
        self._team_change_streak = 0
        self._team_change_sig = None
        self._team_check_in_progress = False

    def refresh_cd(self):
        if self.scene.cd_refreshed:
            return
        index = self.get_current_char().index
        cds = self.cds.get(index)
        if cds is None:
            cds = {}
            self.cds[index] = cds
        cds['time'] = time.time()
        cds['resonance'] = 0
        cds['liberation'] = 0
        cds['echo'] = 0
        cd_x = self._cd_ocr_relative_x
        texts = self.ocr(cd_x(0.82), 0.86, cd_x(0.97), 0.93,
                         frame_processor=isolate_white_text_to_black, match=cd_regex)
        for text in texts:
            cd = convert_cd(text)
            if text.x < self.width_of_screen(cd_x(0.86)):
                cds['resonance'] = cd
            elif text.x > self.width_of_screen(cd_x(0.91)):
                cds['liberation'] = cd
            else:
                cds['echo'] = cd
        self.scene.cd_refreshed = True
        self.log_debug(f'cd refreshed: {cds} {time.time() - cds["time"]}')

    def _travel_to_nearest_waypoint(self):
        """在已打开的地图界面上, 按距离从近到远尝试传送点, 等回到大世界。

        同上游 ok-ww #1849: 传送点和别的图标叠在一起时, 点下去游戏先弹图标选择列表, 等不到「传送」按钮。
        原来这里 wait_feature 是 raise_if_not_found=True, 等不到直接抛异常, 后面弹窗那段兜底根本走不到。
        """
        self.sleep(2)
        area = self.box_of_screen(0.1, 0.1, 0.9, 0.9)
        teleports = []
        for name in ('map_way_point', 'map_way_point_big'):
            for box in self.find_feature(name, box=area, threshold=0.6):
                if all(abs(box.x - other.x) > 30 or abs(box.y - other.y) > 30
                       for other in teleports):
                    teleports.append(box)
        if not teleports:
            raise RuntimeError(self.tr('Can not find a teleport to heal'))
        center_x, center_y = self.width / 2, self.height / 2
        teleports.sort(key=lambda box: (box.x + box.width / 2 - center_x) ** 2
                       + (box.y + box.height / 2 - center_y) ** 2)
        travel = None
        for teleport in teleports:
            self.click(teleport, after_sleep=1)
            travel = self.wait_feature('gray_teleport', raise_if_not_found=False, time_out=3)
            if travel:
                break
            # 传送点与其它图标重叠时, 游戏会先弹出图标选择列表, 点地图空白关闭后换下一个传送点
            self.click(0.06, 0.5, after_sleep=1)
        if not travel:
            raise RuntimeError(self.tr('Can not find the travel button'))
        self.click_box(travel, relative_x=1.5)
        # 传送慢的机器 20 秒不够, 会在读图途中报超时 (搬自 ok-ww 9ebac70 / #1868)
        self.wait_in_team_and_world(time_out=120)
        self.sleep(2)

    def raise_not_in_combat(self, message):
        """抛出未在战斗状态的异常。

        Args:
            message (str): 异常信息。
            exception_type (Exception, optional): 要抛出的异常类型。默认为 NotInCombatException。
        """
        exception_type = None
        logger.error(message)
        if self.wait_feature('revive_confirm_hcenter_vcenter', threshold=0.8, time_out=2):
            self.log_info(self.tr('raise_not_in_combat char dead'))
            if self.reset_to_false(reason=message):
                logger.error(f'reset to false failed: {message}')
            from coco_src.task.AutoCombatTask import AutoCombatTask
            if not isinstance(self, AutoCombatTask) and self.revive_action():
                exception_type = CharRevivedException
                self.info_set('Revive', 'Success')
            else:
                exception_type = CharDeadException
                self.info_set('Revive', 'Failed')
        elif self.reset_to_false(reason=message):
            logger.error(f'reset to false failed: {message}')
        if exception_type is None:
            exception_type = NotInCombatException
        raise exception_type(message)

    def do_reset_to_false(self):
        self.scene.reset_abyss_start()
        self._abyss_force_combat_until = 0
        self._abyss_combat_active = False
        self._abyss_timer_checked_at = 0
        self._abyss_timer_value = None
        self._team_check_at = 0.0
        self._team_change_streak = 0
        self._team_change_sig = None
        self._team_check_in_progress = False
        return super().do_reset_to_false()

    def combat_once(self, wait_combat_time=200, raise_if_not_found=True, target=False):
        """执行一次完整的战斗流程。

        Args:
            wait_combat_time (int, optional): 等待进入战斗状态的超时时间 (秒)。默认为 200。
            raise_if_not_found (bool, optional): 如果未找到战斗状态是否抛出异常。默认为 True。
        """
        if wait_combat_time > 0:
            result = self.wait_combat(target=target, time_out=wait_combat_time, raise_if_not_found=raise_if_not_found)
        if self.switch_healer_enabled():
            self.load_chars()
            self.switch_healer()
        self.info['Combat Count'] = self.info.get('Combat Count', 0) + 1
        try:
            while self.in_combat():
                logger.debug(f'combat_once loop {self.chars}')
                self.get_current_char().perform()
        except TeamChangedException as e:
            logger.info(f'combat_once team changed break {e}')
            self.chars = [None, None, None]
        except CharDeadException as e:
            raise e
        except NotInCombatException as e:
            logger.info(f'combat_once out of combat break {e}')
        self.combat_end()
        if self.switch_healer_enabled():
            self.switch_healer()
        self.wait_in_team_and_world(time_out=10, raise_if_not_found=False)
        return result

    def _choose_switch_target_by_buff_time(self, current_char, candidates):
        if not candidates:
            return current_char

        if current_char.is_main_dps:
            lowest_buff_remaining = self._lowest_buff_remaining_target(candidates)
            if lowest_buff_remaining:
                return lowest_buff_remaining
        elif self._starvation_guard_enabled():
            # 两个辅助都没挂上 buff(协奏判满失灵、或者大世界小怪死得快)时会互相切个没完, 主C一直上不了场
            waiting_main = self._main_dps_waiting_too_long(candidates)
            if waiting_main:
                return waiting_main

        unbuffed_non_main = self._unbuffed_non_main_target(current_char, candidates)
        if unbuffed_non_main:
            return unbuffed_non_main

        if current_char.is_sub_dps or current_char.is_healer:
            main_dps = [char for char in candidates if char.is_main_dps]
            if main_dps:
                return self._oldest_switch_target(main_dps)

        return self._switch_rule_3_target(candidates)

    def switchable(self, char):
        """切人时能不能选他。默认都能; 自动矩阵里切不上的人(多半倒了)那一局不再选。"""
        return True

    def _choose_switch_target(self, current_char, has_intro, target_low_con=False):
        candidates = [
            char for char in self.chars
            if char is not None and char != current_char and self.switchable(char)
        ]
        if not candidates:
            return current_char

        prioritized_candidates = []
        locked_healers = []
        guard_starving = self._starvation_guard_enabled()
        for char in candidates:
            switch_priority = char.get_switch_priority(current_char=current_char, has_intro=has_intro,
                                                       target_low_con=target_low_con)
            if char.healer_full_con_switch_locked():
                if switch_priority > SwitchPriority.NO:
                    locked_healers.append(char)
                switch_priority = SwitchPriority.NO
            if guard_starving:
                switch_priority = self._starving_priority(char, switch_priority)
                if (char.is_main_dps and not current_char.is_main_dps
                        and self._off_field_seconds(char) > self.MAIN_DPS_MAX_WAIT
                        and switch_priority < self.STARVE_PRIORITY):
                    # 辅助报 MUST(比如穗穗太久没满协奏退场)也不能让主C一直等
                    logger.info(f'switch starvation guard: main dps {char} off field '
                                f'{self._off_field_seconds(char):.0f}s, priority {switch_priority} -> starve')
                    switch_priority = self.STARVE_PRIORITY
            self._log_switch_candidate(char, switch_priority)
            if switch_priority > SwitchPriority.NO:
                prioritized_candidates.append((switch_priority, char))

        if not prioritized_candidates:
            if locked_healers and (not current_char.is_healer or has_intro):
                target = min(locked_healers, key=lambda char: (
                    char.HEALER_FULL_CON_SWITCH_LOCKOUT
                    - char.time_elapsed_accounting_for_freeze(char.last_full_con_switch_time),
                    char.last_switch_in_time, char.index))
                return self._log_switch_choice(current_char, target, has_intro, 'healer_lockout_fallback')
            return self._log_switch_choice(
                current_char, current_char, has_intro, 'no_candidate_above_no_priority')

        highest_priority = max(priority for priority, _ in prioritized_candidates)
        candidates = [char for priority, char in prioritized_candidates if priority == highest_priority]

        if has_intro:
            if highest_priority >= SwitchPriority.MUST:
                target = self._oldest_switch_target(candidates) or current_char
                return self._log_switch_choice(
                    current_char, target, has_intro, f'priority_{highest_priority}')
            target = None
            if not current_char.is_main_dps and self._starvation_guard_enabled():
                target = self._main_dps_waiting_too_long(candidates)
            target = target or self._choose_intro_switch_target(candidates) or current_char
            if target != current_char and not target.is_main_dps and not target.has_buff():
                reason = f'intro_unbuffed_{target.char_type.value.lower()}'
            else:
                reason = 'intro_role_order_main_sub_healer'
            return self._log_switch_choice(current_char, target, has_intro, reason)

        candidates_without_switch_cd = [char for char in candidates if not self._target_has_switch_cd(char)]
        if candidates_without_switch_cd:
            candidates = candidates_without_switch_cd

        target = self._choose_switch_target_by_buff_time(current_char, candidates)
        if target != current_char and not target.is_main_dps and not target.has_buff():
            reason = f'unbuffed_{target.char_type.value.lower()}'
        elif current_char.is_main_dps and not target.is_main_dps:
            reason = 'lowest_support_buff_remaining'
        elif not current_char.is_main_dps and target.is_main_dps:
            reason = 'support_buffs_active_return_to_main_dps'
        else:
            reason = 'fallback_role_order'
        return self._log_switch_choice(current_char, target, has_intro, reason)

    # 某个角色太久没上场(各家的 NO/MUST 互相顶住了), 逐级抬高他的优先级, 保证三个人都能轮到
    STARVE_NORMAL_SECONDS = 40.0
    STARVE_MUST_SECONDS = 70.0
    # 饿到这个份上要压过别人自己报的 MUST
    STARVE_PRIORITY = SwitchPriority.MUST + 50
    # 辅助之间互切时, 主C离场超过这么久就先回主C
    MAIN_DPS_MAX_WAIT = 25.0

    def _off_field_seconds(self, char):
        since = max(char.last_switch_time, self.combat_start)
        if since <= 0:
            return 0
        return char.time_elapsed_accounting_for_freeze(since)

    def _main_dps_waiting_too_long(self, candidates):
        mains = [c for c in candidates if c.is_main_dps and self._off_field_seconds(c) > self.MAIN_DPS_MAX_WAIT]
        if not mains:
            return None
        return max(mains, key=lambda c: self._off_field_seconds(c))

    def _starvation_guard_enabled(self):
        # 队里有自定义代码(宏自己管切人, 比如二人转轴)就不插手
        for char in self.chars:
            if char is None:
                continue
            if not char.native_perform():
                return False
            module = getattr(type(char).get_switch_priority, '__module__', '') or ''
            if not module.startswith('src.char.'):
                return False
        return len([c for c in self.chars if c is not None]) >= 2

    def _starving_priority(self, char, priority):
        starved = self._off_field_seconds(char)
        if starved > self.STARVE_MUST_SECONDS and priority < self.STARVE_PRIORITY:
            logger.info(f'switch starvation guard: {char} off field {starved:.0f}s, priority {priority} -> starve')
            return self.STARVE_PRIORITY
        if starved > self.STARVE_NORMAL_SECONDS and priority < SwitchPriority.NORMAL:
            logger.info(f'switch starvation guard: {char} off field {starved:.0f}s, priority {priority} -> NORMAL')
            return SwitchPriority.NORMAL
        return priority

    def switch_next_char(self, current_char, post_action=None, free_intro=False, target_low_con=False):
        """切换到下一个最优角色。

        Args:
            current_char (BaseChar): 当前角色对象。
            post_action (callable, optional): 切换后执行的动作 (回调函数)。默认为 None。
            free_intro (bool, optional): 是否强制认为拥有入场技 (通常在协奏值满时)。默认为 False。
            target_low_con (bool, optional): 是否优先切换到协奏值较低的角色。默认为 False。
        """
        has_intro = free_intro
        current_con = 0
        self.update_lib_portrait_icon()
        if not has_intro:
            current_con = current_char.get_current_con()
            if current_con > 0.8 and current_con != 1:
                logger.info(f'switch_next_char current_con {current_con:.2f} almost full, sleep and check again')
                self.sleep(0.05)
                self.next_frame()
                current_con = current_char.get_current_con()
            if current_con == 1:
                has_intro = True

        switch_to = self._choose_switch_target(current_char, has_intro, target_low_con=target_low_con)
        if not switch_to or switch_to == current_char:
            logger.warning(f"{current_char} can't find next char to switch to, performing too fast add a normal attack")
            current_char.continues_normal_attack(0.2)
            return
        self._apply_intro_flags(current_char, switch_to, has_intro)
        logger.info(
            f'switch_next_char {current_char}({current_char.char_type}) -> {switch_to}({switch_to.char_type}) '
            f'has_intro {switch_to.has_intro} has_sub_dps_intro {switch_to.has_sub_dps_intro} '
            f'current_con {current_con}')
        # if self.debug:
        #     self.screenshot(f'switch_next_char_{current_con}')
        from coco_src.char.ShoreKeeper import ShoreKeeper
        last_click = 0
        start = time.time()
        while True:
            if not (isinstance(switch_to, ShoreKeeper) and has_intro):
                self.check_combat()
            self.check_team_changed()
            now = time.time()
            _, current_index, _ = self.in_team()
            if current_index == current_char.index:
                self.update_lib_portrait_icon()
                refreshed_has_intro = has_intro or current_char.is_con_full()
                if refreshed_has_intro != has_intro:
                    has_intro = refreshed_has_intro
                    switch_to = self._choose_switch_target(current_char, has_intro,
                                                           target_low_con=target_low_con)
                    if not switch_to or switch_to == current_char:
                        logger.warning(
                            f"{current_char} can't find next char to switch to after intro refresh, "
                            f"performing too fast add a normal attack")
                        current_char.continues_normal_attack(0.2)
                        return
                    logger.info(f'switch_next_char refreshed target after intro became available: {switch_to}')
                self._apply_intro_flags(current_char, switch_to, has_intro)
                if has_intro:
                    current_char.f_break(check_f_on_switch=True)
            if switch_to.wait_switch():
                self.click()
                self.sleep(0.1)
                continue
            if now - last_click > 0.1:
                self.send_key(switch_to.index + 1)
                self.sleep(0.001)
                last_click = now
                self.log_debug('switch not detected, send click')
                self.click()
                self.sleep(0.001)
            in_team, current_index, size = self.in_team()
            if not in_team:
                logger.info(f'not in team while switching chars_{current_char}_to_{switch_to} {now - start}')
                # if self.debug:
                #     self.screenshot(f'not in team while switching chars_{current_char}_to_{switch_to} {now - start}')
                # Intro animations can briefly hide the whole party HUD.
                # Wait for it to return before deciding that combat ended.
                if now - start > self.switch_char_time_out:
                    self.raise_not_in_combat(
                        f'switch too long failed chars_{current_char}_to_{switch_to}, {now - start}')
                self.next_frame()
                continue
            if current_index != switch_to.index:
                if now - start > 10:
                    if self.debug:
                        self.screenshot(f'switch_not_detected_{current_char}_to_{switch_to}')
                    self.raise_not_in_combat('failed switch chars')
            else:
                self.in_liberation = False
                if not has_intro:
                    current_char.f_break(check_f_on_switch=True)
                current_char.switch_out(con_full=has_intro)
                switch_to.is_current_char = True
                switch_to.last_switch_in_time = time.time()
                if has_intro:
                    current_time = time.time()
                    self.add_freeze_duration(current_time, switch_to.intro_motion_freeze_duration, -100)
                    current_char.last_outro_time = current_time
                break
            self.next_frame()

        if post_action:
            logger.debug(f'post_action {post_action}')
            post_action(switch_to, has_intro)
        logger.info(f'switch_next_char end {(current_char.last_switch_time - start):.3f}s')

    def switch_healer(self):
        if self.switch_healer_enabled():
            current_char = self.get_current_char()
            has_healer = any(char and char.is_healer for char in self.chars)
            if current_char and not current_char.is_healer and has_healer:
                current_char.switch_other_char(allow_auto_combat=True)

    def sleep_check(self):
        """休眠指定时间, 并在休眠前后检查战斗状态。

        Args:
            timeout (float): 休眠的秒数。
            check_combat (bool, optional): 是否在休眠前检查战斗状态。默认为 True。
        """
        self.check_perform_watch()
        self.check_team_changed()
        if self.skip_combat_check:
            return
        # self.log_debug(f'sleep_check {self._in_combat}')
        if self._in_combat:
            self.next_frame()
            if not self.in_combat():
                self.raise_not_in_combat('sleep check not in combat')

    # ---- 记住自己按住了什么, 角色上场异常退出时只松这些(不去碰玩家自己按着的键) ----

    def check_perform_watch(self):
        """原生角色单次上场超过硬上限就抛 CharPerformTimeout, 由 BaseChar.perform 松键并切人。

        大招/变奏演出里不抛(演出本身会结束, 时停也已从计时里扣掉)。
        """
        watch = self.perform_watch
        if not watch or self.in_liberation or not self._in_combat:
            return
        char, start, limit = watch
        elapsed = self.time_elapsed_accounting_for_freeze(start)
        if elapsed > limit:
            self.perform_watch = None
            raise CharPerformTimeout(f'{char} on field {elapsed:.1f}s > {limit:.0f}s')

    def detect_team_changed(self, force=False):
        """低频检测战斗中队伍栏角色是否已更换(如海墟上下半过图换队)。"""
        if getattr(self, '_team_check_in_progress', False):
            return False
        if not getattr(self, '_in_combat', False) or getattr(self, 'in_liberation', False):
            return False
        try:
            if self.frame is None:
                return False
        except Exception:
            return False
        chars = getattr(self, 'chars', None) or ()
        valid_chars = [c for c in chars if c is not None and getattr(c, 'char_name', None) in char_names]
        unknown_slots = [c for c in chars if c is not None and getattr(c, 'char_name', None) not in char_names]
        if len(chars) < 2 or (not valid_chars and not unknown_slots):
            return False
        now = time.monotonic()
        last_check = getattr(self, '_team_check_at', 0.0)
        if not force and now - last_check < self.TEAM_CHECK_INTERVAL:
            return False
        in_team, _, count = self.in_team()
        if not in_team:
            return False
        self._team_check_at = now
        self._team_check_in_progress = True
        try:
            mismatches = []
            resolved_unknown = []
            for i in range(min(count, len(chars))):
                old_char = chars[i]
                if old_char is None:
                    continue
                old_name = getattr(old_char, 'char_name', None)
                box = self.get_box_by_name(f'box_char_{i + 1}')
                if old_name not in char_names:
                    best = self.find_best_match_in_box(box, char_names, threshold=self.TEAM_NEW_CONFIRM_THRESHOLD)
                    if best is not None:
                        new_name = char_dict[best.name]['canonical_name']
                        resolved_unknown.append((i, new_name, float(best.confidence)))
                    continue
                if _find_registered_char(self, box, char_dict[old_name], threshold=self.TEAM_OLD_KEEP_THRESHOLD):
                    continue
                best = self.find_best_match_in_box(box, char_names, threshold=self.TEAM_NEW_CONFIRM_THRESHOLD)
                if best is not None:
                    new_name = char_dict[best.name]['canonical_name']
                    if new_name != old_name:
                        mismatches.append((i, old_name, new_name, float(best.confidence)))

            if resolved_unknown:
                max_conf = max(conf for _, _, conf in resolved_unknown)
                if max_conf >= self.TEAM_SINGLE_SWAP_THRESHOLD:
                    self._team_change_streak = 0
                    self._team_change_sig = None
                    desc = ', '.join(f'{i + 1}:unknown->{new}({conf:.2f})' for i, new, conf in resolved_unknown)
                    logger.info(f'detect_team_changed resolved unknown slot: {desc}')
                    return True
                sig = tuple(('u', i, new) for i, new, _ in resolved_unknown)
                if getattr(self, '_team_change_sig', None) == sig:
                    self._team_change_streak = getattr(self, '_team_change_streak', 0) + 1
                else:
                    self._team_change_sig = sig
                    self._team_change_streak = 1
                if self._team_change_streak >= 2:
                    self._team_change_streak = 0
                    self._team_change_sig = None
                    desc = ', '.join(f'{i + 1}:unknown->{new}({conf:.2f})' for i, new, conf in resolved_unknown)
                    logger.info(f'detect_team_changed resolved unknown slot (2x): {desc}')
                    return True
                self._team_check_at = now - self.TEAM_CHECK_INTERVAL + 0.25
                return False

            if not mismatches:
                self._team_change_streak = 0
                self._team_change_sig = None
                return False
            if len(mismatches) >= 2:
                self._team_change_streak = 0
                self._team_change_sig = None
                desc = ', '.join(f'{i + 1}:{old}->{new}({conf:.2f})' for i, old, new, conf in mismatches)
                logger.info(f'detect_team_changed confirmed multi-slot swap: {desc}')
                return True
            idx, old_name, new_name, conf = mismatches[0]
            if conf >= self.TEAM_SINGLE_SWAP_THRESHOLD:
                sig = ((idx, new_name),)
                if getattr(self, '_team_change_sig', None) == sig:
                    self._team_change_streak = getattr(self, '_team_change_streak', 0) + 1
                else:
                    self._team_change_sig = sig
                    self._team_change_streak = 1
                if self._team_change_streak >= 2:
                    self._team_change_streak = 0
                    self._team_change_sig = None
                    logger.info(f'detect_team_changed confirmed single-slot swap: {idx + 1}:{old_name}->{new_name}({conf:.2f})')
                    return True
                # 0.25s 后再次复核单格换人
                self._team_check_at = now - self.TEAM_CHECK_INTERVAL + 0.25
                return False
            self._team_change_streak = 0
            self._team_change_sig = None
            return False
        finally:
            self._team_check_in_progress = False

    def check_team_changed(self, force=False):
        if not getattr(self, 'auto_refresh_team', False):
            return False
        if self.detect_team_changed(force=force):
            self.release_held_inputs()
            raise TeamChangedException('team changed')
        return False

    def next_frame(self):
        # in_combat() 里会吞掉所有异常, 判战斗状态的过程中不抛, 交给下一次 sleep_check/check_combat
        if not getattr(self, 'in_sleep_check', False):
            self.check_perform_watch()
            self.check_team_changed()
        return super().next_frame()

    def check_combat(self):
        """检查当前是否处于战斗状态, 如果不是则抛出异常。"""
        self.check_perform_watch()
        self.check_team_changed()
        if self.skip_combat_check:
            return
        if self._in_combat and not self.in_combat():
            # if self.debug:
            #     self.screenshot('not_in_combat_calling_check_combat')
            self.raise_not_in_combat('combat check not in combat')

    def set_key(self, key, box):
        current_key = self.key_config.get(key)
        # 用户自己设成鼠标侧键的, 别拿技能图标上认出来的键盖掉 (搬自 ok-ww 072b30c / #1742)
        if current_key and current_key.lower() in ['mouse4', 'mouse5', 'xbutton1', 'xbutton2']:
            return
        best = self.find_best_match_in_box(box, ['t', 'e', 'r', 'q'], threshold=0.7)
        logger.debug(f'set_key best match {key}: {best}')
        if best and best.name != self.key_config[key]:
            self.key_config[key] = best.name
            self.log_info(self.tr('set_key {key} to {name}').format(key=key, name=best.name))

    def load_chars(self):
        """加载队伍中的角色信息。"""
        self.load_hotkey()
        in_team, current_index, count = self.in_team()
        if not in_team:
            return
        previous_char_identity = self._char_identity(self.chars)
        # self.log_info('load chars')
        self.chars[0] = get_char_by_pos(self, self.get_box_by_name('box_char_1'), 0, safe_get(self.chars, 0))
        self.chars[1] = get_char_by_pos(self, self.get_box_by_name('box_char_2'), 1, safe_get(self.chars, 1))

        if count == 3:
            new_char = get_char_by_pos(self, self.get_box_by_name('box_char_3'), 2, safe_get(self.chars, 2))
            if len(self.chars) == 2:
                self.chars.append(new_char)
            else:
                self.chars[2] = new_char
        else:
            if len(self.chars) == 3:
                self.chars = self.chars[:2]
                logger.info(f'team size changed to 2')

        apply_team_char_classes(self, self.chars)

        for char in self.chars:
            if char is not None:
                char.reset_state()
                if char.index == current_index:
                    char.is_current_char = True
                else:
                    char.is_current_char = False
        self.combat_start = time.time()
        if len(self.chars) >= 2:
            if self._char_identity(self.chars) != previous_char_identity:
                translated_names = []
                for c in self.chars:
                    if c is not None:
                        if hasattr(c, 'ensure_display_form'):
                            c.ensure_display_form()
                        official_name = getattr(c, 'display_name', None) or mismatched_names.get(
                            c.name, c.name
                        )
                        # 单元测试时 self._app 为 None，此时不进行翻译，直接回传原名
                        translated_name = self.tr(official_name) if self._app is not None else official_name
                        translated_names.append(translated_name)
                self.info_set('Chars', ', '.join(translated_names))
                for c in self.chars:
                    self.log_info(self.tr('loaded chars success {c} {confidence}').format(c=c, confidence=c.confidence))
            return True

    def _ensure_ring_index(self):
        """确保当前角色协奏值环的颜色索引已识别。

        Returns:
            int: 协奏值环的颜色索引。
        """
        if self.get_current_char().ring_index < 0:
            box = self.get_con_box()

            best_index = 0
            best_percentage = 0
            for i in range(len(con_colors)):
                percent = self.calculate_color_percentage(con_colors[i], box)
                if percent > best_percentage:
                    best_percentage = percent
                    best_index = i
            if not con_hud_visible(box.crop_frame(self.frame)):
                # 这帧没 HUD (大招过场、整屏特效): 按颜色认的属性不可信, 先不记, 下回再认。
                # 记错了这个角色整场按错的颜色读协奏, 一直读不满
                return best_index
            self.get_current_char().ring_index = best_index
            self.log_debug(
                f'_ensure_ring_index {self.get_current_char()} to {self.get_current_char().ring_index} {con_templates[best_index]}')
        return self.get_current_char().ring_index

    def get_current_con(self):
        """获取当前角色的协奏值百分比。

        按环上被属性色覆盖的角度算, 不用按分辨率标定; 看不到 HUD (大招过场、整屏特效) 读 0。
        算法和防误判见 src/task/con_ring.py。

        Returns:
            float: 协奏值百分比 (0.0 到 1.0)。只有整圈都覆盖时才返回 1。
        """
        box = self.get_con_box()
        target_index = self._ensure_ring_index()
        percent = self.measure_con_arc(box.crop_frame(self.frame), target_index)
        box.confidence = percent
        self.draw_boxes(f'is_con_full_{self}', box)
        return percent

    def measure_con_arc(self, image, ring_index):
        """协奏框截图 -> 协奏 (0~1)。同上游 v3.8.15 的同名方法, 另加了防误判, 见 src/task/con_ring.py。

        Args:
            image (numpy.ndarray): 协奏框的 BGR 截图 (``get_con_box``)。
            ring_index (int): 属性下标, 同 ``con_colors`` / ``Elements``。
        """
        return con_ring.measure_con_arc(image, ring_index)

    def count_rings(self, image, color_range, min_area):
        """旧协奏算法: 在指定图像区域内计算特定颜色范围的能量环数量和状态。

        get_current_con 已经不用它了。留着给直接调它的老队伍代码 (配合 con_full_size 算面积比)。

        Args:
            image (numpy.ndarray): 要分析的图像 (通常是协奏值UI区域的截图)。
            color_range (dict): 目标颜色范围。
            min_area (float): 认为是有效能量环的最小面积。

        Returns:
            tuple: (检测到的区域面积 (int), 是否为完整环 (bool))。
        """
        # Define the color range
        lower_bound, upper_bound = color_range_to_bound(color_range)
        masked_image = image.copy()
        h, w = image.shape[:2]
        center = (w // 2, h // 2)

        # draw mask
        r1, r2 = h * 0.35119, h * 0.42261
        r1 = Decimal(str(r1)).quantize(Decimal('0'), rounding=ROUND_DOWN)
        r2 = Decimal(str(r2)).quantize(Decimal('0'), rounding=ROUND_UP)

        ring_mask = np.zeros((h, w), dtype=np.uint8)
        cv2.circle(ring_mask, center, int(r2), 255, -1)
        cv2.circle(ring_mask, center, int(r1), 0, -1)
        masked_image = cv2.bitwise_and(masked_image, masked_image, mask=ring_mask)

        # Perform closing operation (Dilation followed by Erosion)
        raw_mask = cv2.inRange(masked_image, lower_bound, upper_bound)
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
        closed_mask = cv2.morphologyEx(raw_mask, cv2.MORPH_CLOSE, kernel)
        closed_mask[center[1] - 1:center[1] + 2, center[0] + 1:] = \
            raw_mask[center[1] - 1:center[1] + 2, center[0] + 1:]

        # Find connected components
        num_labels, labels, stats, centroids = cv2.connectedComponentsWithStats(closed_mask, connectivity=8)

        # Function to check if a component forms a ring
        def is_full_ring(component_mask):
            # Find contours
            contours, _ = cv2.findContours(component_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            if len(contours) != 1:
                return False
            contour = contours[0]

            # Check if the contour is closed by checking if the start and end points are the same
            # if cv2.arcLength(contour, True) > 0:
            #     return True
            # Approximate the contour with polygons.
            epsilon = 0.05 * cv2.arcLength(contour, True)
            approx = cv2.approxPolyDP(contour, epsilon, True)

            # Check if the polygon is closed (has no gaps) and has a reasonable number of vertices for a ring.
            if not cv2.isContourConvex(approx) or len(approx) < 4:
                return False

            # All conditions met, likely a close ring.
            return True

        # output_image = image.copy()
        # Iterate over each component
        ring_count = 0
        is_full = False
        the_area = 0
        for label in range(1, num_labels):
            x, y, width, height, area = stats[label, :5]
            bounding_box_area = width * height
            component_mask = (labels == label).astype(np.uint8) * 255
            # color = colors[label % len(colors)]
            # mask = labels == label
            # output_image[mask] = color
            if bounding_box_area >= min_area:
                # Select a color from the list based on the label index
                if is_full_ring(component_mask):
                    is_full = True
                the_area = area
                ring_count += 1

        # Save or display the image with contours
        # cv2.imwrite(fr'test\count_rings_{is_full}_{self.screen_width}_mask.png', output_image)
        # cv2.imwrite(fr'test\count_rings_{is_full}_{self.screen_width}.png', masked_image)
        if ring_count > 1:
            is_full = False
            the_area = 0
            self.logger.warning(f'is_con_full found multiple rings {ring_count}')

        return the_area, is_full
                    # self.screenshot('liberation_available_{}_{}_{}'.format(char, match.name, match.confidence))


white_color = {  # 用于检测UI元素可用状态的白色颜色范围。
    'r': (253, 255),  # Red range
    'g': (253, 255),  # Green range
    'b': (253, 255)  # Blue range
}

con_templates = [  # 协奏值能量环的模板名称列表 (对应 `con_colors`)。
    'con_spectro',
    'con_electric',
    'con_fire',
    'con_ice',
    'con_wind',
    'con_havoc',
]

lib_ready_templates = [  # 头像右边大招可用对号
    'lib_ready_spectro',  # 3
    'lib_ready_electric',  # 3
    'lib_ready_fire',  # 2
    'lib_ready_ice',  # 2
    'lib_ready_wind',  # 1
    'lib_ready_havoc',  # 3
]

con_full_templates = [  # 头像右边表示当前角色 协奏满
    'con_full_spectro',  # 3
    'con_full_electric',  # 3
    'con_full_fire',  # 2
    'con_full_ice',  # 2
    'con_full_wind',  # 1
    'con_full_havoc',  # 3
]


def convert_cd(text):
    """
    Strips a string to only keep the first part that matches the regex pattern.
    Args:
      text: The input string.
      pattern: The regex pattern to match.
    Returns:
      The first matching substring, or None if no match is found.
    """
    try:
        return float(text.name)
    except ValueError:
        match = re.search(cd_regex, text.name)
        if match:
            return float(match.group(0))
        else:
            return 1
