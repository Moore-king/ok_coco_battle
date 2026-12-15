"""自动海墟(冥歌海墟): 按「自动打本」页的配队, 一层层进海域详情, 给上半、下半两队编队、切模态、换信物, 开打、看结算。
界面、读字和挑队见 src/endgame/wastes_run.py、wastes_tokens.py、planner.plan_wastes。

和深塔一样: 打之前把两队的队伍代码覆盖挂到任务上, 打完撤掉, configs/custom_teams 一个文件都不动; 两半都照配队表:
上半进场协奏能量满, 配队表默认给上半排内置代码(覆盖成 builtin, 别让用户自己的自定义队伍代码拿满协奏去跑启动轴),
手选了这队的轴就用那份; 下半照配队表的轴(也能选原代码)。
不从任务页启动, 从「自动打本」页的「开始自动海墟」启动。
两种打法(「自动打本」页每个本各选各的, settings.mode_style): 按配队表 = 手选的队、轴、信物照用; 全自动分析 = 不看手选的,
都交给配队自动挑。进层读到怪的抗性以后重排(手选的照旧)两种都有, 是原来就有的。

12-09 实机看过(没开打): 索拉指南 → 冥歌海墟 → 禁忌海域 / 再生海域「前往」→ 地图(禁忌海域 1~6 层往下接再生海域
7~11 层, 无尽湍渊单独一段, 右边箭头在三处跳)→ 点船身 → 海域详情;
点队伍那一行出角色列表(和深塔一样点一下进队、再点拿掉; 点另一队的人会挪过来), 信物格 → 信物一览 → 选一个点「携带」。
换队、换信物不清成绩。开打以后 12-12 实机看过: 上半打空以后两种过场都有 —— 有时原地就换了下半的队接着打,
有时人被丢在海域里、左边任务栏写「前往下半海域、上半得分 xxx」, 场上一个白波纹任务点底下带「xx米」,
得自己走到下半的「回音之钥」跟前按 F「开启挑战」(认地方和走路见 find_challenge_point / walk_to_challenge,
YOLO 模型放 assets/wastes_model/wastes.onnx 就优先用它)。认不出的画面存到 screenshots/wastes, 停在那一层。
海域详情右下「重置」清成绩, 任何时候都不点(列表开着时那个位置是「角色详情」)。
"""
import os
import re
import time
from dataclasses import replace

import cv2

from ok import Box, Logger, WaitFailedException, get_path_relative_to_exe
from coco_src.endgame.axis_catalog import MODE_WASTES, build_catalog
from coco_src.endgame.characters import DUAL_MODES, ELEMENT_ZH, ROVER, ROVER_FORM_ZH, member_zh, team_zh
from coco_src.endgame.formation import (
    LEARNED_FOLDER, REF_WIDTH, WASTES_LIST, WASTES_LIST_SCROLL_POINT, WASTES_SCROLLBAR_SPAN,
    WASTES_SCROLLBAR_THUMB_XS, WASTES_SCROLLBAR_TRACK_XS, WASTES_SCROLLBAR_X, HeadLibrary, card_click_point,
    card_element, list_cards, mode_icon_point, mode_selected_side, no_fatigue, preview_names, read_preview,
    selected_cards, unknown_cards,
)
from coco_src.endgame.last_runs import save_last_run
from coco_src.endgame.planner import WASTES_HALVES, WASTES_LABELS, WASTES_LOWER, WASTES_UPPER, plan_wastes, team_element
from coco_src.endgame.roster import load_roster
from coco_src.endgame.settings import load_settings, mode_style, plan_options, style_label
from coco_src.endgame.team_code import build_overrides, ensure_local_copy, note_program_f_press, use_team_code
from coco_src.endgame.wastes_run import (
    CARRY_POINT, CLOSE_POINT, LEVEL_RE, MAP_DOWN, MAP_UP, MODE_BUTTON, MODE_TABS, NAME_BELOW, PAGE_DETAIL, PAGE_MAP,
    PAGE_MODES, PAGE_PICKER, PICKER_TITLE_X, PICKER_TRACK, PICKER_TRACK_TOP, START_POINT, TEAM_CIRCLES,
    UNLIMITED, VIEW_FORBIDDEN, VIEW_GAP, Text, digit_box, digit_point, find_cell, gold_stale, join, level_jobs,
    map_move, map_names, parse_count, parse_detail, parse_map, parse_page, parse_picker, resist_slots, resist_text,
    parse_result, result_text, row_shift, same_level_name, save_resist, team_spots, zone_go,
)
from coco_src.endgame.wastes_tokens import GOLD, catalog, find_token, gold_element, preference, save_gold
from coco_src.task.BaseCombatTask import BaseCombatTask, CharDeadException, NotInCombatException, TeamChangedException
from coco_src.endgame.tower_run import PAGE_PERIODIC, PAGE_UNKNOWN, PAGE_WORLD, Page
from coco_src.task.TowerTask import (
    BOOK_LIST_BOX, DIALOG_BOX, LIST_MAX_PAGES, PROBE_MAX, TowerTask, _join,
)
from coco_src.task.WWOneTimeTask import WWOneTimeTask
from coco_src.task.task_icons import task_icon

logger = Logger.get_logger(__name__)

TITLE_BOX = (0.0, 0.0, 0.42, 0.10)
WASTES_BOOK_TEXT = re.compile(r'冥歌海墟')
START_TEXT = re.compile(r'开启挑战|開啟挑戰|开始挑战|開始挑戰|再次挑战|再次挑戰')
START_BOX = (0.70, 0.88, 0.95, 0.96)  # 右下「开启挑战」「再次挑战」(左边的「重置」不在框里)
RESULT_BOX = (0.05, 0.05, 0.95, 0.95)
RESULT_TEXT = re.compile(r'挑战成功|挑戰成功|挑战失败|挑戰失敗|挑战结束|挑戰結束|本次积分|本次積分|结算|結算|时间耗尽|時間耗盡')
RETURN_TEXT = re.compile(r'^\s*(返回|确认|確認|确定|確定|返回海墟|返回海域|返回地图|离开|離開)\s*$')
DESTRUCTIVE_TEXT = re.compile(r'重置|清空|清除|放弃|放棄')
MAP_WHEEL_POINT = (1280, 720)
MAP_STEPS = 24  # 找一层最多读几次地图(滚、跳箭头都算)
MAP_LOST_MAX = 3  # 一层都认不出: 跳出去再跳回这段开头, 最多这么多次
COMBAT_TIME_OUT = 420  # 一个半场最多打多久
LEVEL_TIME_OUT = 1000
CAPTURE_FOLDER = os.path.join('screenshots', 'wastes')
# 上半打完有时候不在原地开下半: 左边任务栏写「前往下半海域 / 上半得分 xxx」, 场上一个白波纹任务点底下
# 带着「xx米」, 得自己走过去, 走到下半的「回音之钥」跟前出现 F「开启挑战」才算到。12-12 截图量的。
LOWER_GO_TEXT = re.compile(
    r'前往下半|下半海域|Proceed to the (?:lower|second)|Head (?:to|for) the (?:lower|second)', re.I)
LOWER_OBJ_BOX = (0.0, 0.18, 0.36, 0.34)  # 左边任务栏(「前往下半海域」那一行)
LOWER_MARK_BOX = (0.12, 0.08, 0.88, 0.82)  # 任务点在屏幕上的位置(不读血条/技能栏那一圈)
LOWER_DISTANCE = re.compile(r'(\d{1,3})\s*(?:米|m)\b', re.I)
# 走到开打的地方(回音之钥跟前的 F「开启挑战」): 认得出目标就照它走, 认不出就边挪边找
CHALLENGE_WALK_TIME_OUT = 150
CHALLENGE_WALK_SETTLE = 0.4
CHALLENGE_CLOSE_METERS = 2  # 「xx米」到这个数就当站在任务点上了
CHALLENGE_CLOSE_WAIT = 4  # 站在跟前等 F 出来的秒数
CHALLENGE_STEER_MAX = 35  # 朝着认出的目标走这么久还没到: 八成认错了, 换成边挪边找
COMBAT_IDLE_BREAK = 4  # 场上没怪这么久就退出战斗循环: 回去走到下一轮的开战点(海墟每轮要先走过去按 F)
LOCK_RETRY_SECONDS = 2.5  # 怪在画面里但一直没锁上这么久: 补按一下中键
HUNT_TIME_OUT = 25  # 「挑战在跑但场上看不到怪」时最多走多久去找
# 结算页最下面那排按钮: 12-12 实机见过两种版式, 都把位置量下来了(换算成 2560 下)
#   · 只有一个「确认成绩」                 1920x1080 (961,944)  → 2560 (1281,1259)
#   · 「返回海墟」+「继续挑战」两个按钮        返回海墟 (613,944) → 2560 (817,1259)
# 「继续挑战」不点: 会在原地直接开下一层, 那一层没编队、没换信物。认不出字就两个位置轮着点。
RESULT_CONFIRM_TEXT = re.compile(r'确认成绩|確認成績|确认积分|確認積分|Confirm\s*Results?', re.I)
RESULT_BUTTON_BOX = (0.22, 0.80, 0.72, 0.94)
RESULT_CONFIRM_POINT = (1281, 1259)
RESULT_BACK_POINT = (817, 1259)
# 回音之钥那块白水晶: 近白(S/V 用 HSV 的 0~255 标度)、竖着、面积够大。12-12 两张实机截图量的:
# 水晶占屏 3~5 万像素(1080p), 水面高光那类杂块只有几百像素、还是横条
KEY_BLOB_SAT = 60
KEY_BLOB_VAL = 190
KEY_BLOB_MIN_AREA = 0.0035
# 认不出目标时的一轮挪动(方向, 秒): 左、前、右、前……绕一圈总能看见
SWEEP_STEPS = (('a', 0.5), ('w', 1.2), ('d', 1.0), ('w', 1.2), ('d', 1.0), ('w', 1.2), ('a', 1.0), ('w', 1.2))
# 想用 YOLO 认开战点: 训练好的模型(类别 0)丢到这儿就自动用上, 见「定制说明.txt」十六节
YOLO_POINT_MODEL = os.path.join('assets', 'wastes_model', 'wastes.onnx')


def pick_key_blob(stats, width, height):
    """从近白掩膜的连通块里挑「回音之钥」那一块: 面积够大、竖着、落在画面中间。

    stats 每行是 (x, y, w, h, area), 就是 cv2.connectedComponentsWithStats 的格式(不含背景那行)。
    返回 (x, y, w, h) 或 None。挑最大的一块: 水晶离得越近越占屏, 小杂块进不来。
    """
    best = None
    min_area = width * height * KEY_BLOB_MIN_AREA
    for row in stats:
        x, y, bw, bh, area = int(row[0]), int(row[1]), int(row[2]), int(row[3]), int(row[4])
        if area < min_area or bh < 0.75 * bw:
            continue
        center_x, center_y = x + bw / 2, y + bh / 2
        if not (0.15 * width <= center_x <= 0.85 * width and 0.02 * height <= center_y <= 0.95 * height):
            continue
        if best is None or area > best[4]:
            best = (x, y, bw, bh, area)
    return None if best is None else best[:4]


class WastesTask(WWOneTimeTask, BaseCombatTask):
    CONFIG_REHEARSAL = '只编队不开打'
    CONFIG_SKIP_MAXED = '满分的层跳过'
    CONFIG_TOKENS = '自动换信物'
    CONFIG_SHOTS = '存过程截图'

    auto_refresh_team = True  # 上半打完过图换下半的队: 框架认出换了队重新认人
    # 角色列表和预览的布局: 海域详情页的(深塔的编队方法借过来用)
    list_layout = WASTES_LIST
    preview_centers = TEAM_CIRCLES[WASTES_UPPER]  # 编哪队换成哪队的(set_team)
    scrollbar_x = WASTES_SCROLLBAR_X
    scrollbar_thumb_xs = WASTES_SCROLLBAR_THUMB_XS
    scrollbar_track_xs = WASTES_SCROLLBAR_TRACK_XS
    scrollbar_span = WASTES_SCROLLBAR_SPAN
    list_scroll_point = WASTES_LIST_SCROLL_POINT
    card_check = staticmethod(no_fatigue)

    open_book_periodic = TowerTask.open_book_periodic
    wait_page = TowerTask.wait_page
    ref_box = TowerTask.ref_box
    click_ref = TowerTask.click_ref
    set_formation = TowerTask.set_formation
    locate_card = TowerTask.locate_card
    target_element = TowerTask.target_element
    probe_card = TowerTask.probe_card
    find_card_scrolling = TowerTask.find_card_scrolling
    list_bar = TowerTask.list_bar
    scroll_list_to_top = TowerTask.scroll_list_to_top
    page_list_down = TowerTask.page_list_down
    wheel_list = TowerTask.wheel_list
    wheel_at = TowerTask.wheel_at
    read_mode = TowerTask.read_mode
    dismiss_arena_details = TowerTask.dismiss_arena_details
    find_start_marker = TowerTask.find_start_marker
    handle_overwrite_dialog = TowerTask.handle_overwrite_dialog
    handle_result_dialogs = TowerTask.handle_result_dialogs
    leave_arena = TowerTask.leave_arena

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '自动海墟'
        self.description = '按「自动打本」页的配队, 自动给冥歌海墟每层编队、换信物、开打'
        self.icon = task_icon('nightmare')
        self.visible = False  # 从「自动打本」页启动, 任务页不列
        self.default_config.update({
            self.CONFIG_REHEARSAL: False,
            self.CONFIG_SKIP_MAXED: True,
            self.CONFIG_TOKENS: True,
            self.CONFIG_SHOTS: False,
        })
        self.config_description.update({
            self.CONFIG_REHEARSAL: '只编好每层的两队、换好信物就退回地图, 不点开始挑战(先看编得对不对)',
            self.CONFIG_SKIP_MAXED: '总分到了最高那档(S)的层不打',
            self.CONFIG_TOKENS: '按配队表给每队换信物(金色、紫色次数用完了换下一个); 关掉就用游戏里现在带的',
            self.CONFIG_SHOTS: '每层的编队、结算画面存到 screenshots/wastes',
        })
        self.add_first_run_alert('自动海墟会真的一层层开打, 金色、紫色信物一期每个只能用 2 次。'
                                 '第一次建议先勾「只编队不开打」, 看编得、信物换得对不对。')
        self.heads = HeadLibrary(learned_folder=LEARNED_FOLDER)
        self.results = []
        self.tokens = catalog()
        self.catalog = None
        self.roster = None
        self.options = None
        self.other_team = ()  # 正在编的那队之外, 另一队现在的人(点认不出的卡时别把他们挪过来)
        self.row_dy = {}  # 这层两队那一行比量坐标的版式往下挪了多少(怪物特性有抗性标签时整页下移, row_shift)
        self.map_refresh = None  # 地图左下读到的离刷新还有多久(存抗性时记过期时间)
        self.map_level_names = {}  # 点进海域详情前地图上认出的各层名字(核对点进来的是不是这层)

    # ---------------- 入口 ----------------

    def run(self):
        WWOneTimeTask.run(self)
        self.results = []
        self.planned = 0  # 这次排了几层(首页记「上次 x/y 层」)
        self.info_set(self.name, '准备配队')
        try:
            jobs = self.prepare_jobs()
            if not jobs:
                self.log_info('没有要打的层', notify=True)
                return
            self.planned = len(jobs)
            for index, job in enumerate(jobs):
                try:
                    # 上一层没回到地图就在这补一下(结算页要在这里先点掉, 见 dismiss_result_page)
                    self.go_to_map(job.zone)
                except Exception as e:  # noqa: BLE001 回不到地图: 把剩下的层记下来, 别整轮白跑
                    logger.warning(f'wastes go_to_map failed before {job.label}: {e}')
                    self.capture('go_to_map_failed')
                    for rest in jobs[index:]:
                        if not any(label == rest.label for label, *_rest in self.results):
                            self.record(rest, '失败', '回不到海墟地图')
                    return
                try:
                    self.run_level(job)
                except (NotInCombatException, WaitFailedException) as e:
                    # 这层被脱战/倒人打断, 或者要点的东西一直没出来: 只记这层失败, 别把后面几层也带走
                    logger.info(f'wastes {job.label} interrupted: {e!r}')
                    self.capture(f'{job.level}_interrupted')
                    self.drop_combat(f'wastes {job.label} interrupted')
                    if not any(label == job.label for label, *_rest in self.results):
                        self.record(job, '失败', str(e) or '中断')
                    self.back_to_map(job)
        finally:
            self.report()

    def revive_action(self):
        return False  # 海墟里倒人不能传送回血

    # ---------------- 配队 ----------------

    def prepare_jobs(self):
        settings = load_settings()
        self.roster = load_roster()  # 「自动打本」用人里勾的人(三个本共用)
        self.catalog = build_catalog()
        self.options = plan_options(settings, MODE_WASTES)  # 全自动分析: 不看手选的队和信物(见 settings.for_style)
        self.log_info(f'自动海墟: {style_label(mode_style(settings, MODE_WASTES))}')
        self.tokens = catalog(self.options.wastes_gold)
        plan = plan_wastes(self.catalog, self.roster, self.options)
        jobs, notes = level_jobs(plan)
        for note in notes:
            self.log_info(note)
        for job in jobs:
            self.log_info(f'{job.label}: ' + '; '.join(self.pick_line(half, pick) for half, pick in job.picks.items()))
        return jobs

    def replan(self, job):
        """进了这层读到怪的抗性以后重排一遍(手选的照旧), 取这一层的两队。"""
        plan = plan_wastes(self.catalog, self.roster, self.options)
        picks = {pick.key[2]: pick for pick in plan.picks if pick.key[1] == job.level}
        if all(half in picks for half in WASTES_HALVES):
            job.picks = picks
        return job

    def pick_line(self, half, pick):
        entry = pick.entry
        token = pick.token.name if pick.token is not None else '不换'
        return f'{WASTES_LABELS[half]} {team_zh(pick.order, entry.rover_form)} · {entry.title} · 信物 {token}'

    # ---------------- 读页面 ----------------

    def read_texts(self, frame=None):
        """整屏的字 -> [Text](2560 下的中心点)。"""
        k = self.width / REF_WIDTH
        boxes = self.ocr(0, 0, 1, 1, frame=frame, name='wastes_screen') or []
        return [Text((box.x + box.width / 2) / k, (box.y + box.height / 2) / k, box.name) for box in boxes]

    def read_page(self):
        self.next_frame()
        if self.in_team_and_world():
            return Page(PAGE_WORLD)
        title = _join(self.ocr(*TITLE_BOX, name='wastes_title'))
        kind = parse_page(title)
        if not kind and re.search(r'周期挑战|週期挑戰', title):
            kind = PAGE_PERIODIC
        return Page(kind or PAGE_UNKNOWN)

    def wait_kind(self, kinds, time_out=8.0):
        page = self.wait_page(lambda item: item.kind in kinds, time_out=time_out)
        return page.kind if page is not None else None

    # ---------------- 进地图、找层 ----------------

    def dismiss_result_page(self):
        """还在结算页(「挑战结束」那一屏): 把它点掉, 返回收拾过没有。

        结算页上 esc 不管用, 不点掉它就去开索拉指南, ensure_main 会等 30 秒然后抛
        「请在大世界并在队伍中开始!」—— 14:52 那轮就是这么整轮停掉的(打完 5 层不往下走)。
        """
        if not RESULT_TEXT.search(_join(self.ocr(*RESULT_BOX, name='wastes_result'))):
            return False
        self.log_info('还在结算页, 先点掉')
        self.confirm_result()
        return True

    def go_to_map(self, zone=VIEW_GAP):
        """到冥歌海墟的地图: 已经在海墟里就关到地图; 不然开索拉指南 → 冥歌海墟 → 这段(禁忌海域 / 再生海域)的「前往」。"""
        for _ in range(6):
            kind = self.read_page().kind
            if kind == PAGE_MAP:
                return
            if kind in (PAGE_PICKER, PAGE_MODES):
                self.send_key('esc', after_sleep=1.2)
                continue
            if kind == PAGE_DETAIL:
                self.close_detail()
                continue
            if self.handle_result_dialogs():  # 覆盖/离开的确认框压在结算页上
                continue
            if self.dismiss_result_page():  # 结算页只能点, esc 没用
                continue
            break
        self.info_set(self.name, '进冥歌海墟')
        self.open_book_periodic()
        if entry := self.ocr(*BOOK_LIST_BOX, match=WASTES_BOOK_TEXT, name='wastes_book_list'):
            self.click_box(entry[0], after_sleep=1.5)
        go = zone_go(self.read_texts(self.next_frame()), VIEW_FORBIDDEN if zone == VIEW_FORBIDDEN else VIEW_GAP)
        if go is None:
            self.capture('book_no_go')
            raise RuntimeError('周期挑战页没找到冥歌海墟的「前往」')
        self.click_ref(go.x, go.y, after_sleep=2)
        if self.wait_kind((PAGE_MAP,), time_out=60) is None:
            self.capture('unknown_no_map')
            raise RuntimeError('点了前往, 60 秒没进冥歌海墟地图')

    def read_map(self, frame, rows):
        """地图 -> MapView; 整屏读字漏掉的层号(压在锚的图上)在每个名字上面单独放大再读一遍。"""
        extra = []
        for name in map_names(rows):
            if any(LEVEL_RE.match(row.text) and NAME_BELOW[0] <= name.y - row.y <= NAME_BELOW[1]
                   and abs(name.x - row.x) <= 90 for row in rows):
                continue
            digit = self.read_level_digit(frame, name)
            if digit is not None:
                extra.append(Text(*digit_point(name), digit))
        return parse_map(rows + extra)

    def read_level_digit(self, frame, name):
        """名字上面那块放大三倍读层号: 先原样读, 读不出再只留白字(黑字白底)读。读不出 None。"""
        k = self.width / REF_WIDTH
        x1, y1, x2, y2 = (int(round(value * k)) for value in digit_box(name))
        crop = frame[max(0, y1):max(0, y2), max(0, x1):max(0, x2)]
        if crop.size == 0:
            return None
        big = cv2.resize(crop, None, fx=3 / k, fy=3 / k, interpolation=cv2.INTER_CUBIC)
        white = 255 - cv2.threshold(cv2.cvtColor(big, cv2.COLOR_BGR2GRAY), 200, 255, cv2.THRESH_BINARY)[1]
        for image in (cv2.copyMakeBorder(big, 40, 40, 40, 40, cv2.BORDER_CONSTANT, value=(0, 0, 0)),
                      cv2.cvtColor(cv2.copyMakeBorder(white, 40, 40, 40, 40, cv2.BORDER_CONSTANT, value=255),
                                   cv2.COLOR_GRAY2BGR)):
            for box in self.ocr(frame=image, name='wastes_level_digit') or []:
                if LEVEL_RE.match(box.name):
                    return box.name.strip()
        return None

    def open_level(self, job):
        """地图上找到这一层点船身, 进海域详情。返回地图上这层的名字(进去以后核对; 无尽湍渊是 ''), 没找到 None。"""
        lost = 0
        for _ in range(MAP_STEPS):
            frame = self.next_frame()
            rows = self.read_texts(frame)
            kind = parse_page(join([row for row in rows if row.y < 150 and row.x < 1075]))
            if kind == PAGE_DETAIL:
                self.close_detail()
                continue
            if kind != PAGE_MAP:
                self.capture('unknown_not_map')
                return None
            view = self.read_map(frame, rows)
            self.map_refresh = view.refresh or self.map_refresh
            action, value = map_move(view, job.level)
            if action == 'wheel':
                self.wheel_at(MAP_WHEEL_POINT, value, settle=1.0)
                continue
            if action == 'lost':  # 这段里一层都没认出: 跳到别的段再跳回来, 就在这段开头了
                lost += 1
                if lost > MAP_LOST_MAX:
                    break
                action = 'down' if view.view == VIEW_FORBIDDEN else 'up'
            if action in ('up', 'down'):
                self.click_ref(*(MAP_UP if action == 'up' else MAP_DOWN), after_sleep=1.5)
                continue
            self.click_ref(*value, after_sleep=1.5)
            if self.wait_kind((PAGE_DETAIL,), time_out=6) == PAGE_DETAIL:
                self.map_level_names = dict(view.names)
                return view.names.get(job.level, '')
        self.capture('unknown_level_not_found')
        return None

    def close_detail(self):
        self.click_ref(*CLOSE_POINT, after_sleep=1.5)
        self.wait_kind((PAGE_MAP,), time_out=6)

    def read_detail(self):
        return parse_detail(self.read_texts(self.next_frame()))

    # ---------------- 一层 ----------------

    def enter_level(self, job):
        """进这一层的海域详情, 核对点进来的就是这层(地图上的名字 = 详情里的名字)。返回 (Detail, 没进成的原因)。"""
        reason = '地图上没找到这一层'
        for _attempt in range(2):
            name = self.open_level(job)
            if name is None:
                return None, reason
            detail = self.read_detail()
            if not detail.halves:
                self.capture(f'{job.level}_unknown_detail')
                reason = '没读出海域详情'
            elif job.endless != detail.endless or (name and not same_level_name(
                    name, detail.name, [other for level, other in self.map_level_names.items() if level != job.level])):
                self.capture(f'{job.level}_unknown_wrong_level')
                reason = f'点进去的是「{detail.name}」, 不是这层(地图上是「{name or job.label}」)'
            else:
                return detail, ''
            self.log_info(f'{job.label}: {reason}, 回地图再找一次')
            self.close_detail()
        return None, reason

    def run_level(self, job):
        self.info_set(self.name, f'{job.label} 进海域详情')
        detail, reason = self.enter_level(job)
        if detail is None:
            self.record(job, '失败', reason)
            return
        self.row_dy = row_shift(detail)
        if any(self.row_dy.values()):
            logger.info(f'wastes {job.label}: team rows shifted {self.row_dy}')
        self.log_info(f'{job.label}({detail.name}): 总分 {detail.total} / 最高档 {detail.top_target}; '
                      + '; '.join(f'{WASTES_LABELS[half]} {resist_text(info.resisted)}'
                                  for half, info in detail.halves.items()))
        if self.config.get(self.CONFIG_SKIP_MAXED) and detail.maxed:
            self.record(job, '跳过', f'总分 {detail.total} 到了最高档')
            self.close_detail()
            return
        resist = resist_slots(job.level, detail)
        try:
            save_resist(resist, self.map_refresh)
        except OSError as e:
            logger.warning(f'wastes: save resist failed: {e}')
        if any(resist.values()):
            self.options = replace(self.options, wastes_resist={**self.options.wastes_resist, **resist})
            self.replan(job)
            for half, pick in job.picks.items():
                self.log_info(f'{job.label} 按抗性重排: {self.pick_line(half, pick)}')
        ok, reason = self.setup_level(job)
        self.capture(f'{job.level}_formation' if ok else f'{job.level}_formation_failed', always=not ok)
        if not ok:
            self.record(job, '失败', reason)
            self.close_detail()
            return
        if self.config.get(self.CONFIG_REHEARSAL):
            self.record(job, '编好了', '只编队不开打')
            self.close_detail()
            return
        try:
            entries = [ensure_local_copy(job.picks[half].entry) for half in WASTES_HALVES]
            overrides = build_overrides(entries)
        except Exception as e:  # noqa: BLE001 下载失败、两半同一队选了不同代码: 只跳过这层
            self.record(job, '失败', f'队伍代码准备不了: {e}')
            self.close_detail()
            return
        with use_team_code(self, overrides):
            outcome = self.fight_level(job)
        self.capture(f'{job.level}_result')
        result = self.back_to_map(job)
        if outcome is True:
            self.record(job, '打完', result_text(result))
        else:
            self.record(job, '失败', str(outcome))

    def setup_level(self, job):
        """两队编队、切模态、换信物。返回 (成没成, 原因)。"""
        for half in WASTES_HALVES:
            pick = job.picks[half]
            self.info_set(self.name, f'{job.label} {WASTES_LABELS[half]} 编队')
            ok, reason = self.set_team(half, pick)
            if not ok:
                return False, f'{WASTES_LABELS[half]}: {reason}'
        for half in WASTES_HALVES:
            ok, reason = self.set_modes_for(half, job.picks[half])
            if not ok:
                return False, f'{WASTES_LABELS[half]}: {reason}'
        if self.config.get(self.CONFIG_TOKENS):
            for half in WASTES_HALVES:
                pick = job.picks[half]
                ok, reason = self.set_token(half, pick, job.endless)
                if not ok:
                    return False, f'{WASTES_LABELS[half]}信物: {reason}'
        return True, ''

    # ---------------- 编队 ----------------

    def spots(self, half):
        """这队的队伍行、信物格、圆头像, 照这层的版式挪好。"""
        return team_spots(half, self.row_dy.get(half, 0))

    def read_team(self, half, frame=None):
        frame = frame if frame is not None else self.next_frame()
        return preview_names(read_preview(frame, self.heads.all_names(), self.heads, self.spots(half).circles))

    def set_team(self, half, pick):
        """点这队那一行打开(换到)这队的角色列表, 编成 pick 的三个人。"""
        spots = self.spots(half)
        self.click_ref(*spots.row, after_sleep=1.2)
        self.preview_centers = spots.circles
        other = WASTES_LOWER if half == WASTES_UPPER else WASTES_UPPER
        self.other_team = tuple(name for name in self.read_team(other) if name is not None)
        ok, reason = self.check_rover_form(pick)
        if not ok:
            return False, reason
        return self.set_formation(pick.order, pick.entry.rover_form)

    def check_rover_form(self, pick):
        """队里有漂泊者: 他那张卡的元素图标就是现在的形态, 和轴要的不一样就不打这层(形态只能在共鸣者界面切)。"""
        form = pick.entry.rover_form
        if ROVER not in pick.order or form is None:
            return True, ''
        hit, frame = self.find_card_scrolling(ROVER, self.heads.all_names())
        if hit is None:
            return False, '角色列表里没找到漂泊者'
        current = card_element(frame, hit)
        if current is not None and current != form:
            now = ROVER_FORM_ZH.get(current) or ELEMENT_ZH.get(current, str(current))
            return False, f'漂泊者现在是{now}, 这队的轴要{ROVER_FORM_ZH.get(form, form)}(先在共鸣者界面切形态)'
        return True, ''

    def find_selected_by_slot(self, slot, current=None):
        """这队 slot 号位那张金框卡(穿着认不出的皮肤时拿掉他用): 海墟卡上的牌子写的是队伍「I」「II」不是号位;
        列表最前面是队伍一的人、再是队伍二的, 正在编的这队是金框、按号位排, 数前面几个号位有人就是第几张金框卡。"""
        current = tuple(current or (None, None, None))
        index = sum(1 for name in current[:slot] if name is not None)
        self.scroll_list_to_top()
        frame = self.next_frame()
        cards = sorted(selected_cards(frame, self.list_layout), key=lambda item: (round(item[1] / 40), item[0]))
        if index < len(cards):
            return card_click_point(frame, *cards[index], self.list_layout)
        return None

    def probe_unknown_cards(self, target, current, names, rover_form=None):
        """target 认不出(穿着素材里没有的皮肤): 挨个点列表里认不出的同元素卡, 看这队的圆圈里进来的是谁(同深塔)。
        海墟列表最前面是两队现在的人(另一队的是灰框, 点了会被挪过来), 这几张不点。"""
        if None not in current:
            return False
        slot = current.index(None)
        element = self.target_element(target, rover_form)
        self.log_info(f'列表里认不出{member_zh(target)}, 挨个点认不出的卡看看(可能穿了新皮肤)')
        self.scroll_list_to_top()
        frame = self.next_frame()
        grid = sorted(list_cards(frame, self.list_layout) + selected_cards(frame, self.list_layout),
                      key=lambda item: (round(item[1] / 40), item[0]))
        protected = {(column_x, round(top / 40)) for column_x, top in
                     grid[:sum(1 for name in current if name is not None) + len(self.other_team)]}
        tried = 0
        for page in range(LIST_MAX_PAGES):
            frame = self.next_frame()
            for card in unknown_cards(frame, names, self.heads, element, self.card_check, self.list_layout):
                k = self.width / REF_WIDTH
                key = (round(card.card_left / k), round(card.card_top / k / 40))
                if page == 0 and key in protected:
                    continue
                if tried >= PROBE_MAX:
                    return False
                tried += 1
                outcome = self.probe_card(frame, card, slot, current, target, names)
                if outcome == 'hit':
                    return True
                if outcome == 'mess':
                    return False
            if not self.page_list_down(self.next_frame()):
                break
        return False

    def set_modes_for(self, half, pick):
        """双模态角色切到轴要的模态: ✦ 打开「共鸣模态临时切换」, 点这队的页签, 再和深塔一样点另一个模态图标。"""
        modes = pick.entry.char_modes or {}
        wanted = [(slot, name, modes[name]) for slot, name in enumerate(pick.order) if name in modes]
        if not wanted:
            return True, ''
        self.click_ref(*MODE_BUTTON, after_sleep=1.2)
        if self.wait_kind((PAGE_MODES,), time_out=4) != PAGE_MODES:
            return False, '没打开共鸣模态切换面板'
        try:
            self.click_ref(*MODE_TABS[half], after_sleep=1.0)
            for slot, name, mode in wanted:
                for attempt in range(3):
                    current = self.read_mode(slot, DUAL_MODES.get(name, (mode,)))
                    if current == mode:
                        self.log_info(f'{WASTES_LABELS[half]} {member_zh(name)}用{mode}模态')
                        break
                    side = mode_selected_side(self.next_frame(), slot)
                    target = 1 - side if side is not None else attempt % 2
                    self.click_ref(*mode_icon_point(slot, target), after_sleep=1.0)
                else:
                    return False, f'{member_zh(name)}没切到{mode}模态'
        finally:
            self.send_key('esc', after_sleep=1.2)
            if self.read_page().kind == PAGE_MODES:
                self.send_key('esc', after_sleep=1.2)
        return True, ''

    # ---------------- 信物 ----------------

    def read_count(self, cell, frame):
        """次数那一小块放大三倍单独读(整屏读字常漏掉细的「1」)。读不出 None。"""
        k = self.width / REF_WIDTH
        x1, y1, x2, y2 = (int(round(value * k)) for value in cell.count_box)
        crop = frame[max(0, y1):y2, max(0, x1):x2]
        if crop.size == 0:
            return None
        big = cv2.resize(crop, None, fx=3 / k, fy=3 / k, interpolation=cv2.INTER_CUBIC)
        padded = cv2.copyMakeBorder(big, 30, 30, 30, 30, cv2.BORDER_CONSTANT, value=(0, 0, 0))
        return parse_count(_join(self.ocr(frame=padded, name='wastes_token_count')))

    def open_picker(self, half):
        self.click_ref(*self.spots(half).token, after_sleep=1.5)
        if self.wait_kind((PAGE_PICKER,), time_out=5) != PAGE_PICKER:
            return None
        frame = self.next_frame()
        return parse_picker(self.read_texts(frame)), frame

    def learn_gold(self, picker):
        """金色信物这期的名字、属性(和记着的对不上: 换期了 / 还没读过): 挨个点开读说明, 存起来(配队表下次也按这个排)。
        配队表里金色按位置叫「黄金信物1~3」, 这里按格子的位置存。"""
        others = [token for token in self.tokens if token.tier != GOLD]
        cells = sorted((cell for cell in picker.cells if cell.tier == GOLD), key=lambda cell: cell.column)
        gold = [('', None)] * (max((cell.column for cell in cells), default=-1) + 1)
        for cell in cells:
            self.click_ref(*cell.point, after_sleep=0.8)
            right = [row for row in self.read_texts(self.next_frame()) if row.x >= PICKER_TITLE_X]
            title = min((row for row in right if 170 <= row.y <= 260), key=lambda row: row.y, default=None)
            name = re.sub(r'\s', '', title.text) if title is not None else ''
            if name and find_token(name, others) is None and all(name != got for got, _element in gold):
                gold[cell.column] = (name, gold_element(join(right)))  # 还停在别的信物上 = 没点中, 不记
        if any(name for name, _element in gold):
            save_gold(gold, self.map_refresh)
            self.tokens = catalog(gold)
            self.options = replace(self.options, wastes_gold=tuple(gold))
            self.log_info('这期的金色信物: ' + '、'.join(
                f'{token.name} {token.title}({ELEMENT_ZH.get(token.element, "?")})'
                for token in self.tokens if token.tier == GOLD))

    def show_gold_row(self, picker):
        """金色那排被滚上去了(打开时停在现在带的那个上): 点滚动条上头, 重读。"""
        if any(cell.tier == GOLD for cell in picker.cells):
            return picker, None
        self.click_ref(*PICKER_TRACK_TOP, after_sleep=0.8)
        frame = self.next_frame()
        return parse_picker(self.read_texts(frame)), frame

    def set_token(self, half, pick, endless):
        """给这队换上配队表挑的信物: 次数用完了、没解锁的按自动的先后换下一个。返回 (成没成, 原因)。
        挑中的哪怕就是现在带的也点一次「携带」(信物格空着时, 打开默认选中的不一定是带着的; 带着的那个按钮也是「携带」)。"""
        opened = self.open_picker(half)
        if opened is None:
            return False, '没打开信物一览'
        picker, frame = opened
        current = find_token(picker.title, self.tokens)  # 打开时选中的一般是现在带的(只用来写日志)
        picker, moved = self.show_gold_row(picker)
        frame = moved if moved is not None else frame
        if gold_stale(picker, self.tokens):
            self.learn_gold(picker)
        element = team_element(pick.entry.members, pick.entry.rover_form)
        wanted = [pick.token] if pick.token is not None else []
        wanted += [token for token in preference(element, self.tokens) if token not in wanted]
        chosen = None
        for token in wanted:
            cell = find_cell(picker, token, self.tokens)
            if cell is None:  # 这排没露出来: 金、紫在上头, 蓝、绿在下头
                self.click_ref(*(PICKER_TRACK_TOP if token.tier == GOLD else PICKER_TRACK), after_sleep=0.8)
                frame = self.next_frame()
                picker = parse_picker(self.read_texts(frame))
                cell = find_cell(picker, token, self.tokens)
            if cell is None:
                continue
            count = UNLIMITED if endless else self.read_count(cell, frame)
            if count is not None and count != UNLIMITED and count <= 0:
                continue
            self.click_ref(*cell.point, after_sleep=0.8)
            after = parse_picker(self.read_texts(self.next_frame()))
            selected = find_token(after.title, self.tokens)
            if selected != token and not (token.tier == GOLD and not token.title):
                logger.info(f'wastes token: clicked {token.name} but panel shows {after.title}')
                continue
            if not after.usable:
                self.log_info(f'{WASTES_LABELS[half]} {token.name}带不了({after.button})')
                continue
            chosen = token
            break
        if chosen is None:
            self.send_key('esc', after_sleep=1.2)
            return True, ''  # 一个都换不上: 用现在带的(不算失败)
        if pick.token is not None and chosen != pick.token:
            self.log_info(f'{WASTES_LABELS[half]} {pick.token.name}用不了了, 换成{chosen.name}')
        self.log_info(f'{WASTES_LABELS[half]} 带{chosen.name}' + ('(本来就是)' if chosen == current else ''))
        self.click_ref(*CARRY_POINT, after_sleep=1.5)
        if self.wait_kind((PAGE_DETAIL,), time_out=5) != PAGE_DETAIL:
            self.send_key('esc', after_sleep=1.2)
            if self.wait_kind((PAGE_DETAIL,), time_out=4) != PAGE_DETAIL:
                return False, '换完信物没回到海域详情'
        return True, ''

    # ---------------- 开打 ----------------

    def click_start(self):
        """右下「开启挑战」(没打过的层)/「再次挑战」(先确认在海域详情; 左边的「重置」不碰)。"""
        if self.read_page().kind != PAGE_DETAIL:
            return False
        buttons = self.ocr(*START_BOX, match=START_TEXT, name='wastes_start')
        if buttons:
            self.click_box(buttons[0], after_sleep=2)
        else:
            self.click_ref(*START_POINT, after_sleep=2)
        return True

    def start_dialog(self):
        """开打前后可能弹的确认框: 写着重置/清空/放弃的点取消, 别的记下来、截图、点确认。"""
        texts = self.ocr(*DIALOG_BOX, name='wastes_dialog') or []
        text = _join(texts)
        confirm = next((item for item in texts if re.match(r'^\s*(确认|確認|确定|確定)\s*$', item.name)), None)
        cancel = next((item for item in texts if re.match(r'^\s*取消\s*$', item.name)), None)
        if confirm is None or cancel is None:
            return False
        self.capture('dialog')
        button = cancel if DESTRUCTIVE_TEXT.search(text) else confirm
        self.log_info(f'确认框: {text} -> {button.name}')
        self.click_box(button, after_sleep=1.5)
        return True

    def fight_level(self, job):
        """点开始挑战 → 上半(找开战点按 F、打)→ 过图换下半的队 / 走到下半的回音之钥接着打 → 结算。
        返回 True 或没打成的原因。"""
        self.info_set(self.name, f'{job.label} 开打')
        if not self.click_start():
            return '没点到开始挑战'
        self.reset_combat_state(f'wastes {job.label}')
        started = time.time()
        fought = 0
        while time.time() - started < LEVEL_TIME_OUT:
            state = self.wait_arena_or_result()
            if state == 'result':
                return True if fought else '没打就出结算了'
            if state is None:
                self.capture(f'{job.level}_unknown_arena')
                return '没进场或没找到开战标记' if not fought else '没认出结算'
            try:
                if state == 'hunt':
                    # 挑战在跑(倒计时在走)但场上没怪: 一轮打完下一轮的开战点在别处, 走过去找;
                    # 路上看见怪就停下开打
                    self.info_set(self.name, f'{job.label} 场上没怪, 走过去找')
                    fought += 1
                    self.walk_to_challenge(time_out=HUNT_TIME_OUT, stop_when=self.enemies_visible)
                    continue
                if state == 'lower':
                    # 上半打完不在原地开下半: 任务栏写「前往下半海域」, 得自己走到下半的回音之钥
                    self.info_set(self.name, f'{job.label} 前往下半海域')
                walked = state in ('marker', 'lower')
                fought += 1
                if walked and not self.walk_to_challenge():
                    self.capture(f'{job.level}_walk_failed')
                    return '走不到开打的地方(回音之钥)'
                if not self.load_chars():
                    return '认不出场上的队伍'
                loaded = tuple(char.__class__.__name__ for char in self.chars if char is not None)
                self.log_info(f'{job.label} 第 {fought} 段开打: ' + ', '.join(loaded))
                if walked:
                    self.send_key('f')
                    self.lock_enemy(wait=0.3)  # 开打先锁一下: 不锁的话第一轮轴常常打在空气上
                # 持宏队伍从启动轴第一格开始: 按了 F(walked)就等够「F 之后等待(秒)」再开打(跟手动一样), 没按 F 不用等
                note_program_f_press(self, pressed=walked)
                self.force_abyss_combat()
                self.combat_loop()
            except NotInCombatException as e:
                # 倒人、一时脱战、过图换队: 只当这一段打完, 回去接着等下一波/下半/结算,
                # 不要让它从这里冒到 run() 把整轮海墟掐掉(那样这层既没结算也不打后面几层)
                logger.info(f'wastes segment ended early: {e}')
                self.combat_end()
                self.drop_combat('wastes segment ended early')
        return '打太久了'

    def drop_combat(self, reason):
        """不在打的时候别挂着战斗状态: sleep_check 一判「不在战斗」就抛 NotInCombatException,
        走到交互处、等过图这种没有敌人的时候会一路冒到 run() 把整轮任务停掉。"""
        if self._in_combat or self._abyss_combat_active or self._abyss_force_combat_until:
            self.reset_to_false(reason)
        self._abyss_force_combat_until = 0
        self.skip_combat_check = False

    def enemy_state(self):
        """场上的情况: 'locked' 锁到目标了, 'visible' 只看得见血条(没锁上), 'none' 什么都没有。"""
        if self.has_target():
            return 'locked'
        return 'visible' if self.check_health_bar() else 'none'

    def enemies_visible(self):
        """场上有怪: 锁到了, 或者看得到血条(含 Boss)。纯看画面, 不看倒计时。"""
        return self.enemy_state() != 'none'

    def lock_enabled(self):
        """跟「自动战斗」页的自动锁敌开关(AutoCombatTask 的 Auto Target), 默认开。"""
        from coco_src.task.AutoCombatTask import AutoCombatTask
        task = self.get_task_by_class(AutoCombatTask)
        return bool(task is None or task.config.get('Auto Target', True))

    def lock_enemy(self, wait=None):
        """按中键锁定敌人, 按完等 HUD 出来再判(中键是开/关, 不等就是来回开关)。

        打架的时候目标被大招/切人/演出打断是常事, 没锁上就得自己补一下, 不然整轮轴打在空气上
        (日志里的「流响 0.99→0.99 没降」「协奏 only reached 0.00」就是这个)。
        """
        if not self.lock_enabled():
            return False
        self.middle_click()
        locked = self.wait_target_visible() if wait is None else self.wait_target_visible(wait)
        if locked:
            logger.info('wastes: target locked')
        else:
            self.log_info('没锁上目标, 边打边再试')
        return locked

    def walk_to_challenge(self, time_out=CHALLENGE_WALK_TIME_OUT, stop_when=None):
        """走到这半场开打的地方(回音之钥跟前的 F「开启挑战」), 返回成没成。

        认得出目标就照它走(偏左按 a、偏右按 d、正前按 w); 一个都认不出就按 SWEEP_STEPS 边挪边找。
        以前这儿是 walk_to_box 等 45 秒、两个信号都没出来就判失败 —— 「有时候连上半都走不过去」就是它。
        """
        self.drop_combat('wastes walk to challenge')
        skip = self.skip_combat_check
        self.skip_combat_check = True
        last = None
        close_since = None
        steer_since = None
        sweep = 0
        started = time.time()
        try:
            while time.time() - started < time_out:
                self.next_frame()
                if stop_when is not None and stop_when():
                    self.log_info('看见怪了, 停下开打')
                    return False
                if self.find_f_with_text():
                    self.log_info('到开打的地方了')
                    return True
                point, meters = self.find_challenge_point()
                if point is not None and steer_since is None:
                    steer_since = time.time()
                if point is not None and time.time() - steer_since > CHALLENGE_STEER_MAX:
                    # 盯着一块亮的东西走了这么久还没走到: 多半认错了, 换「边挪边找」
                    self.log_info('朝认出的目标走了很久还没到, 换成边挪边找')
                    point, meters = None, None
                    steer_since = None
                if point is None:
                    step, seconds = SWEEP_STEPS[sweep % len(SWEEP_STEPS)]
                    sweep += 1
                    if sweep == 1:
                        self.log_info('画面里没认出回音之钥/开战标记/任务点, 边挪边找')
                    last = self._walk_once(last, step, seconds)
                    continue
                sweep = 0
                if meters is not None and meters <= CHALLENGE_CLOSE_METERS:
                    # 已经站在任务点上了: 交互提示可能还在一帧帧地闪, 站一会儿等它出来
                    if close_since is None:
                        close_since = time.time()
                    elif time.time() - close_since > CHALLENGE_CLOSE_WAIT:
                        return True
                else:
                    close_since = None
                x, _y = point.center()
                center = self.width / 2
                if x < center - self.width * 0.06:
                    direction = 'a'
                elif x > center + self.width * 0.06:
                    direction = 'd'
                else:
                    direction = 'w'
                last = self._walk_direction(last, direction)
                self.sleep(CHALLENGE_WALK_SETTLE)
        finally:
            self._stop_last_direction(last)
            self.skip_combat_check = skip
        return False

    def _walk_once(self, last, direction, seconds):
        """认不出目标时挪一步: 按住方向键 seconds 秒再松开(一直按着容易顶着墙不回头)。"""
        if last:
            self.send_key_up(last)
        self.send_key_down(direction)
        try:
            self.sleep(max(0.1, seconds))
        finally:
            self.send_key_up(direction)
        return None

    def find_white_key(self):
        """水里的「回音之钥」: 近白、竖着、够大的一块白水晶, 返回 Box 或 None。

        不靠 OCR、不靠模板: 画面里就它又白又大又竖着(水面高光是横条、只有几百像素)。
        """
        frame = self.frame
        if frame is None:
            return None
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        mask = cv2.inRange(hsv, (0, 0, KEY_BLOB_VAL), (179, KEY_BLOB_SAT, 255))
        count, _labels, stats, _centroids = cv2.connectedComponentsWithStats(mask, 8)
        if count <= 1:
            return None
        height, width = frame.shape[:2]
        found = pick_key_blob(stats[1:count], width, height)
        return None if found is None else Box(*found, name='wastes_key')

    def yolo_point(self):
        """可选的开战点 YOLO: 模型在 assets/wastes_model/wastes.onnx(类别 0)就自动用, 没有就返回 None。"""
        model = self.__dict__.get('_wastes_yolo')
        if model is None and not self.__dict__.get('_wastes_yolo_checked'):
            self.__dict__['_wastes_yolo_checked'] = True
            path = get_path_relative_to_exe(YOLO_POINT_MODEL)
            if os.path.isfile(path):
                try:
                    from coco_src.OnnxYolo8Detect import OnnxYolo8Detect
                except ImportError as e:  # noqa: BLE001 没装 onnxruntime: 先用画面规则
                    logger.warning(f'wastes yolo: onnxruntime 用不了({e}), 先按画面规则认')
                else:
                    try:
                        model = OnnxYolo8Detect(weights=path)
                        model.dic_labels = {0: 'challenge_point'}
                        self.log_info('自动海墟: 用 YOLO 模型认开战点')
                    except Exception as e:  # noqa: BLE001 模型坏了也别拖累打本
                        logger.warning(f'wastes yolo model load failed: {e}')
                        model = None
                self.__dict__['_wastes_yolo'] = model
        if model is None or self.frame is None:
            return None
        boxes = model.detect(self.frame, threshold=0.5, label=0) or []
        return boxes[0] if boxes else None

    def find_challenge_point(self):
        """这一半场开打的地方在画面哪: 返回 (Box, 米数或 None), 都没认出来 (None, None)。

        依次试: YOLO 模型(有就优先) → 开战标记模板 → 白水晶 → 任务点底下那行「xx米」。
        """
        point = self.yolo_point() or self.find_start_marker() or self.find_white_key()
        if point is not None:
            return point, None
        target = self.lower_target()
        if target is None:
            return None, None
        meters, x, y = target
        return Box(x - 15, y - 15, 30, 30, name='wastes_label'), meters

    def lower_target(self):
        """任务点(白波纹图标)底下写的「xx米」: 返回 (米数, x, y), 认不出 None。"""
        best = None
        for box in self.ocr(*LOWER_MARK_BOX, name='wastes_lower_mark') or []:
            match = LOWER_DISTANCE.search(box.name)
            if match is None:
                continue
            item = (int(match[1]), box.x + box.width / 2, box.y + box.height / 2)
            if best is None or item[0] < best[0]:
                best = item
        return best

    def read_lower_go(self):
        """左边任务栏写着「前往下半海域」= 上半打完了、还没走到下半的回音之钥。"""
        texts = self.ocr(*LOWER_OBJ_BOX, name='wastes_lower_go')
        return bool(texts) and bool(LOWER_GO_TEXT.search(_join(texts)))

    def wait_arena_or_result(self, time_out=90):
        """等: 开战点 'marker'（有就走过去按 F）; 有怪在打 'running'; 挑战在跑但场上没怪 'hunt'
        (下一轮的开战点在别处, 得走过去); 往下半海域走 'lower'; 结算 'result'; 超时 None。"""
        deadline = time.time() + time_out
        while time.time() < deadline:
            self.next_frame()
            if self.find_start_marker():
                return 'marker'
            if self.in_team()[0]:
                if self.enemies_visible() or self.in_combat():
                    return 'running'
                # 场上没怪: 认得出开战点(回音之钥的白水晶 / YOLO 模型 / 距离字)或者 F 已经亮着, 就走过去
                if self.find_f_with_text() or self.find_challenge_point()[0] is not None:
                    return 'marker'
                # 连点都认不出, 但任务栏写着「前往下半海域」: 一样是走过去那件事
                if self.read_lower_go():
                    return 'lower'
                # 倒计时在走、场上却没怪: 就是「站在原地对着空气出招」那种情况, 去场上找怪/找下一轮的点
                if (self.get_abyss_remaining_time(force=True) or 0) > 0:
                    return 'hunt'
            else:
                if self.read_page().kind in (PAGE_DETAIL, PAGE_MAP):
                    return 'result'
                if RESULT_TEXT.search(_join(self.ocr(*RESULT_BOX, name='wastes_result'))):
                    return 'result'
                self.start_dialog()
            self.sleep(0.4)
        return None

    def combat_loop(self):
        started = time.time()
        idle_since = None
        no_target_since = None
        try:
            while time.time() - started < COMBAT_TIME_OUT:
                try:
                    while self.in_combat():
                        state = self.enemy_state()
                        if state == 'none':
                            if idle_since is None:
                                idle_since = time.time()
                            elif time.time() - idle_since > COMBAT_IDLE_BREAK:
                                # 场上看不到怪, 但计时还在走(海墟每轮要先走到开战点按 F 才出怪):
                                # 别站在这对着空气出招, 交回 fight_level 走 walk_to_challenge
                                self.log_info('场上没怪了, 回去找下一轮的开战点')
                                return
                        else:
                            idle_since = None
                            if state == 'locked':
                                no_target_since = None
                            elif no_target_since is None:
                                no_target_since = time.time()
                            elif time.time() - no_target_since > LOCK_RETRY_SECONDS:
                                # 怪在但没锁上(切人/大招/演出把目标丢了): 补一下中键
                                no_target_since = None
                                self.lock_enemy()
                        char = self.get_current_char()
                        if char is None:
                            break
                        char.perform()
                except TeamChangedException:
                    self.log_info('换队了(上半打完过图到下半)')
                    self.chars = [None, None, None]
                    note_program_f_press(self, pressed=False)  # 下半的持宏队伍从启动轴第一格开始(没按 F, 不用等怪)
                    # 换完队先把人认出来: 不认的话内层一进来 get_current_char 就是 None
                    try:
                        if not self.load_chars():
                            break
                    except NotInCombatException as e:
                        logger.info(f'wastes lower team not loaded: {e}')
                        break
                    continue
                except CharDeadException:
                    self.log_info('有角色倒下')
                except NotInCombatException as e:
                    logger.info(f'wastes combat out of combat: {e}')
                if self.in_team()[0] and (self.get_abyss_remaining_time(force=True) or 0) > 0 and self.in_combat():
                    self.force_abyss_combat()
                    continue
                break
        finally:
            self.combat_end()
            # 打完了把战斗状态清干净: 之后要走路、要等结算, 留着它下一句 sleep 就会抛 NotInCombat
            self.drop_combat('wastes combat ended')

    def confirm_result(self, attempt=0):
        """结算页最下面那排按钮: 认字点, 认不到按量好的位置点(两个版式轮着来)。

        不点它就一直卡在结算页(分数存不上、也回不到地图): 12-12 那轮 5 层就是这么卡了 53 秒、
        20 次全点在两个按钮中间的空处。版式和位置见上面 RESULT_CONFIRM_* 的注释。
        """
        for pattern, name in ((RESULT_CONFIRM_TEXT, 'wastes_confirm_result'), (RETURN_TEXT, 'wastes_return')):
            buttons = self.ocr(*RESULT_BUTTON_BOX, match=pattern, name=name)
            if buttons:
                self.log_info(f'结算页: 点「{buttons[0].name}」')
                self.click_box(buttons[0], after_sleep=2)
                return True
        point = RESULT_CONFIRM_POINT if attempt % 2 == 0 else RESULT_BACK_POINT
        self.log_info('结算页: 没认出按钮, 按量好的位置点')
        self.click_ref(*point, after_sleep=2)
        return False

    def back_to_map(self, job):
        """打完回地图: 结算页(「挑战结束」)记下分数 → 点「确认成绩」/「返回海墟」→ 处理覆盖/离开确认框 →
        回海域详情再关到地图。esc 在结算页没用; 不点「继续挑战」「再次挑战」(下一层按配队表从地图进,
        进去先编队、换信物)。返回读到的结算(没读到 None)。"""
        result = None
        for attempt in range(20):
            kind = self.read_page().kind
            if kind == PAGE_MAP:
                return result
            if kind == PAGE_DETAIL:
                self.close_detail()
                continue
            if kind == PAGE_WORLD:
                self.sleep(1)
                continue
            # 确认框要排在结算页前面: 覆盖/离开的框压在结算页上时, 认得出结算页也点不动它下面的按钮
            if self.handle_result_dialogs() or self.start_dialog():
                continue
            page = parse_result(self.read_texts(self.frame))
            if page is not None:
                if result is None:
                    result = page
                    self.log_info(f'{job.label} 结算: {result_text(page) or "没读到分数"}')
                self.confirm_result(attempt)
                continue
            buttons = self.ocr(*RESULT_BOX, match=RETURN_TEXT, name='wastes_return')
            if buttons:
                self.click_box(buttons[-1], after_sleep=2)
                continue
            self.capture(f'{job.level}_unknown_after_result')
            self.send_key('esc', after_sleep=1.5)
        self.capture(f'{job.level}_unknown_no_map')
        return result

    # ---------------- 记录 ----------------

    def record(self, job, status, reason=''):
        teams = ' / '.join(team_zh(pick.order, pick.entry.rover_form) for pick in job.picks.values())
        self.results.append((job.label, teams, status, reason))
        self.log_info(f'{job.label} {status}' + (f': {reason}' if reason else ''))
        self.info_set(job.label, f'{status} {reason}'.strip())

    def report(self):
        if not self.results:
            return
        done = sum(1 for _label, _team, status, _reason in self.results if status in ('打完', '编好了', '跳过'))
        # 用计划层数当分母: 中途停掉时也能看出「12 层只打了 5 层」, 不是 5/5 全打完的样子
        total = self.planned or len(self.results)
        summary = f'自动海墟结束: {done}/{total} 层'
        self.info_set(self.name, summary)
        save_last_run(MODE_WASTES, self.results, self.planned, bool(self.config.get(self.CONFIG_REHEARSAL)))
        self.log_info(summary + '\n' + '\n'.join(
            f'  {label} {team} {status} {reason}'.rstrip() for label, team, status, reason in self.results),
            notify=True)

    def capture(self, tag, always=False):
        """存一张当前画面(打开「存过程截图」才存; 认不出的画面、编队没成的总是存)。"""
        always = always or 'unknown' in tag or tag.startswith(('book_', 'dialog'))
        if not (self.config.get(self.CONFIG_SHOTS) or always):
            return None
        frame = self.frame
        if frame is None:
            return None
        try:
            os.makedirs(CAPTURE_FOLDER, exist_ok=True)
            path = os.path.join(CAPTURE_FOLDER, f'{time.strftime("%Y%m%d_%H%M%S")}_{tag}.png')
            ok, data = cv2.imencode('.png', frame)
            if ok:
                data.tofile(path)
                return path
        except Exception as e:  # noqa: BLE001 截图失败不影响打本
            logger.warning(f'wastes capture failed: {e}')
        return None
