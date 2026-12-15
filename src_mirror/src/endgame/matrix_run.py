"""自动矩阵(终焉矩阵)的纯逻辑: 认页面、读编队页 / 结算页的字、按剩余疲劳和怪的抗性当场挑队。
游戏操作在 src/task/MatrixTask.py; 这里不碰游戏, 能单测。

界面(12-09 用户截图 + 实机, 奇点扩张; 稳态协议还没看到, 按同一套页面处理):
  索拉指南 · 周期挑战「终焉矩阵」: 右边 稳态协议 / 奇点扩张 各有一个「前往」
  → 矩阵主页: 标题「终焉矩阵」+ 子模式名, 中间各队的记录(滚到最后、选中下一个空队), 右下「重置全部」(清记录, 不点)
    「开始挑战」; 打满了的模式是「重新挑战」(也清记录, 不点)
  → 编队页: 标题同上; 右边怪的名字和「热熔抗性」, 下面队号「01」、三个圆圈头像、增幅回路方块, 右下「⚡1 前往」
  → 点圆圈 → 角色编队页: 标题「角色编队」, 左边角色卡(右下「⚡1」「⚡2」是剩余疲劳, 底下「Lv. 90」是自己练到几级),
    疲劳用光的卡灰着、写红色「⚡0」, 排在列表最后; 点一下卡进队(金框 + 号码), 再点一下拿掉; 右下「确定」。
    列表上面三个页签「角色选择」「预设编队」「模板角色」: 模板角色是同一批人的 90 级模板版(继承原角色的共鸣链),
    和原角色共用疲劳; 没练的、不常用的可以从这里选(只有矩阵有)
  → 点方块 → 增幅回路页: 标题「增幅回路」, 四张卡每期不同(卡名在卡中间那条灰底上), 右下「确认」;
    每队选哪张见 matrix_buffs.py
  → 前往 → 场内打 → 结算页: 左边 队伍得分 / 当前总积分 / 挑战进度「第4轮（1/5）」, 下面「重新挑战」「返回」「下一队伍」
  → 下一队伍 → 下一队的编队页
重打(12-14 实机 + 游戏日志): 结算页「返回」回到刚打完这队的编队页(当前队伍得分不是 0), 再点前往就是重打这个位置;
重打完点「下一队伍」弹「成绩确认 是否覆盖奇点扩张队伍N的记录?」, 两边写着原记录、新记录的队伍积分(新的带「(+95)」),
确认 = 留新的、取消 = 留原来的, 都进下一队的编队页。疲劳只算留下的那次(重打时列表里的疲劳是这个位置打之前的)。
再要重打: 主页点那一行, 右下变「重新挑战」, 点了问「重新挑战并保存挑战结果后将重置当前队伍和当前队伍之后的所有记录」,
确认以后进这个位置的编队页(保存 = 在覆盖框点确认; 只对最后打的那队这么做, 后面没有记录可清)。

挑队: 和配队表同一套打分(planner.candidate_pools)。用户在配队表里指定了这一队的就用指定的; 稳态协议先在配队表排好的
3 队里挑; 其余用现在还能上的人照配队表同一套排一遍(planner.auto_teams: 尽量多出队, 凑不齐一套的凑数; 定了还打几队的
只排这么多支最强的), 按出场顺序挑排在最前的那队: 奇点扩张命座低的先上垫分、高命座的放后面(planner.matrix_order),
稳态协议强的先上(强队一队就能全通)。
怪抗某个属性时, 能避开就避开主C是这个属性的队。
奇点扩张读到了这期 5 只怪和现在的进度时(MatrixTask 每队编队前读), 自动挑的队改按出分模型排先后(matrix_model):
估每队能打到哪几只怪, 大体还是弱的先上, 在附近换位置让属性、体系对得上的队碰上对的怪; 每打完一队记下来学。
抗性不按期写死: 每队编队前读编队页右上怪名那块(12-09 实机读到「Lv.120 飞廉之猩气动抗性」), 每期每只怪都照读到的;
没写「X抗性」的(比如每轮最后的宝箱怪)当不抗, 直接按分数挑; 读不出也当不抗(日志 matrix team page 里有原文)。
自己的等级低于设定的人: 默认上场时从「模板角色」里选; 设成不上场就当列表里没有他。用户另外点名的人也从模板里选。
"""
import re
from dataclasses import dataclass, replace

from coco_src.endgame.axis_catalog import MODE_MATRIX
from coco_src.endgame.characters import ELEMENT_ZH, ROVER, match_member, team_zh
from coco_src.endgame.matrix_model import order_candidates
from coco_src.endgame.planner import (
    MATRIX_LABELS, MATRIX_SINGULARITY, MATRIX_STABLE, MISSING_PICK, NATIVE_PICK, auto_teams, fill_teams, matrix_order,
    slot_id, team_element,
)
# 大世界 / 场内(有队伍 HUD)、索拉指南 · 周期挑战、认不出: 和深塔同一套(打开索拉指南那段两个任务共用)
from coco_src.endgame.tower_run import PAGE_PERIODIC, PAGE_UNKNOWN, PAGE_WORLD  # noqa: F401

PAGE_MAIN = 'main'  # 矩阵主页(各队记录)
PAGE_TEAM = 'team'  # 某一队的编队页(圆圈头像、前往)
PAGE_LIST = 'list'  # 角色编队(选人)
PAGE_BUFF = 'buff'  # 增幅回路
PAGE_RESULT = 'result'  # 一队打完的结算
PAGE_DIALOG = 'dialog'  # 「提示」确认框
PAGE_MATRIX = 'matrix'  # 标题是终焉矩阵, 但认不出是哪一页
PAGE_HUB = 'hub'  # 险境强袭页(右边稳态协议 / 奇点扩张两块, 右下敌方图鉴、共鸣者强化); 这页点关闭、按 esc 会问回不回大世界
PAGE_BOOSTS = 'boosts'  # 共鸣者强化
PAGE_OVERWRITE = 'overwrite'  # 「成绩确认 是否覆盖奇点扩张队伍N的记录?」(重打过的位置点下一队伍时弹)

MATRIX_TITLE_RE = re.compile(r'终焉矩阵|終焉矩陣|终焉矩陣')
HUB_TITLE_RE = re.compile(r'险境|險境')  # 12-14 实机 OCR 读成「险境强垄」
BOOSTS_TITLE_RE = re.compile(r'共[鸣鳴]者[强強]化')
LIST_TITLE_RE = re.compile(r'角色编队|角色編隊')
BUFF_TITLE_RE = re.compile(r'增幅回路')
PERIODIC_RE = re.compile(r'周期挑战|週期挑戰')
SUB_RES = {MATRIX_STABLE: re.compile(r'稳态|穩態'), MATRIX_SINGULARITY: re.compile(r'奇点|奇點')}
NEXT_RE = re.compile(r'下一队伍|下一隊伍')
RESET_ALL_RE = re.compile(r'重置全部')
GO_RE = re.compile(r'前往')
RETRY_RE = re.compile(r'重新挑战|重新挑戰')
START_RE = re.compile(r'开始挑战|開始挑戰|继续挑战|繼續挑戰')  # 主页右下; 刚重置(一队都没打)时主页只有它
RETURN_RE = re.compile(r'返回')
DIALOG_CONFIRM_RE = re.compile(r'确认|確認|确定|確定')
DIALOG_CANCEL_RE = re.compile(r'取消')

RESIST_RE = re.compile(r'(热熔|冷凝|导电|气动|衍射|湮灭)抗性')
ELEMENT_BY_ZH = {zh: element for element, zh in ELEMENT_ZH.items()}
ROUND_RE = re.compile(r'第\s*(\d{1,2})\s*轮')
MULTIPLIER_RE = re.compile(r'倍率\s*[:：]?\s*(\d+(?:\.\d+)?)')
TEAM_SCORE_RE = re.compile(r'队伍得分\D{0,4}(\d+)')
TOTAL_RE = re.compile(r'总积分\D{0,4}(\d+)')
PROGRESS_RE = re.compile(r'第\s*(\d{1,2})\s*轮\D{0,3}(\d{1,2})\s*/\s*(\d{1,2})')


def _clean(text):
    return str(text or '').replace(' ', '')


@dataclass(frozen=True)
class Page:
    kind: str
    sub: str = ''  # MATRIX_STABLE / MATRIX_SINGULARITY / '' (没认出)


def parse_sub(text):
    """标题里的子模式名 -> MATRIX_STABLE / MATRIX_SINGULARITY / ''。"""
    text = _clean(text)
    for sub, pattern in SUB_RES.items():
        if pattern.search(text):
            return sub
    return ''


def parse_page(title, bottom='', center=''):
    """title: 左上角标题那块的字; bottom: 下面一排按钮的字; center: 画面中间(确认框)的字。-> Page。

    确认框盖在矩阵页上面时标题读不出来, 先看中间有没有「取消」+「确认」。主页和结算页都有「重新挑战」:
    结算页有「下一队伍」或「返回」, 主页有「重置全部」。"""
    title, bottom, center = _clean(title), _clean(bottom), _clean(center)
    if OVERWRITE_RE.search(title):  # 覆盖框左上角「成绩确认」; 取消、确认在框的最下面, 不在中间那块
        return Page(PAGE_OVERWRITE)
    if DIALOG_CANCEL_RE.search(center) and DIALOG_CONFIRM_RE.search(center):
        return Page(PAGE_DIALOG)
    if LIST_TITLE_RE.search(title):
        return Page(PAGE_LIST)
    if BUFF_TITLE_RE.search(title):
        return Page(PAGE_BUFF)
    if MATRIX_TITLE_RE.search(title):
        sub = parse_sub(title)
        if NEXT_RE.search(bottom) or (RETURN_RE.search(bottom) and RETRY_RE.search(bottom)):
            return Page(PAGE_RESULT, sub)
        if RESET_ALL_RE.search(bottom):
            return Page(PAGE_MAIN, sub)
        if GO_RE.search(bottom):
            return Page(PAGE_TEAM, sub)
        if RETRY_RE.search(bottom) or START_RE.search(bottom):
            return Page(PAGE_MAIN, sub)
        return Page(PAGE_MATRIX, sub)
    if PERIODIC_RE.search(title):
        return Page(PAGE_PERIODIC)
    if BOOSTS_TITLE_RE.search(title):
        return Page(PAGE_BOOSTS)
    if HUB_TITLE_RE.search(title):
        return Page(PAGE_HUB)
    return Page(PAGE_UNKNOWN)


CURRENT_SCORE_RE = re.compile(r'当前队伍得分\D{0,3}(\d+)')
OVERWRITE_RE = re.compile(r'覆盖.{0,12}记录|覆蓋.{0,12}記錄|成绩确认|成績確認')  # 重打以后点下一队伍问要不要覆盖原记录
RECHALLENGE_RE = re.compile(r'重新挑[战戰]并保存')  # 主页点重新挑战弹的提示(保存了才清记录)


TOTAL_SCORE_RE = re.compile(r'总积分\D{0,3}(\d+)')


def parse_total_score(text):
    """编队页左边「总积分 87902」-> 87902; 读不出 None。"""
    match = TOTAL_SCORE_RE.search(_clean(text))
    return int(match[1]) if match else None


def parse_current_score(text):
    """编队页左边「总积分 673 当前队伍得分 0」-> 这一队已有的得分; 读不出 None。
    已经有记录的队(结算页点「返回」回到的就是刚打完那队的编队页)再点前往是重打, 会问要不要覆盖原记录。"""
    match = CURRENT_SCORE_RE.search(_clean(text))
    return int(match[1]) if match else None


# ---------------- 覆盖框 ----------------
SCORE_LABEL_RE = re.compile(r'队伍积分|隊伍積分')
SCORE_VALUE_RE = re.compile(r'^\s*(\d{1,7})\s*(?:[(（]\s*([+\-－−])\s*(\d{1,7})\s*[)）]?)?\s*$')


OVERWRITE_TEAM_RE = re.compile(r'[队隊]伍\s*(\d{1,2})\s*的?\s*[记記]')  # 「是否覆盖奇点扩张队伍1的记录?」


@dataclass(frozen=True)
class Overwrite:
    """覆盖框读到的: 原记录、新记录的队伍积分, 新的比原来多几分(框里「768(+95)」的 95, 少了是负的), 问的是第几队。
    读不到的是 None。"""
    old: int | None = None
    new: int | None = None
    delta: int | None = None
    team: int | None = None

    def better(self):
        """新记录比原记录高 True; 不比它高 False; 读不出 None。"""
        if self.delta is not None:
            return self.delta > 0
        if self.old is not None and self.new is not None:
            return self.new > self.old
        return None


def _middle_y(box):
    return box.y + box.height / 2


def parse_overwrite(texts):
    """覆盖框整块的 OCR 框 -> Overwrite。两个「队伍积分」各取同一行右边最近的数字: 左边那个是原记录, 右边是新记录。"""
    labels = sorted((box for box in texts if SCORE_LABEL_RE.search(_clean(box.name))), key=lambda box: box.x)
    values = []
    for label in labels[:2]:
        inline = re.search(r'积分\D{0,2}(\d{1,7}.*)$|積分\D{0,2}(\d{1,7}.*)$', _clean(label.name))
        found = SCORE_VALUE_RE.match(inline[1] or inline[2]) if inline else None
        if found is None:
            row = [box for box in texts if box.x > label.x + label.width * 0.5
                   and abs(_middle_y(box) - _middle_y(label)) <= max(box.height, label.height)
                   and SCORE_VALUE_RE.match(_clean(box.name))]
            if row:
                found = SCORE_VALUE_RE.match(_clean(min(row, key=lambda box: box.x).name))
        values.append(found)
    old = int(values[0][1]) if len(values) > 0 and values[0] else None
    new_match = values[1] if len(values) > 1 else None
    new = int(new_match[1]) if new_match else None
    delta = None
    if new_match and new_match[3]:
        delta = int(new_match[3]) * (1 if new_match[2] == '+' else -1)
    team = next((int(found[1]) for found in (OVERWRITE_TEAM_RE.search(_clean(box.name)) for box in texts) if found),
                None)
    return Overwrite(old, new, delta, team)


# ---------------- 主页队伍列表 ----------------
ROW_LABEL_RE = re.compile(r'^\s*[\[(（]?\s*(\d{1,2})\s*[)）\]]?\s*[·.・‧•。,，-]?\s*$')
ROW_SCORE_RE = re.compile(r'^\s*[+＋]\s*(\d{1,7})\s*$')


def find_team_row(texts, number):
    """矩阵主页右边队伍列表的 OCR 框 -> 第 number 队那一行的队号框(点它选中这一行); 找不到、这一行没有得分(没打过),
    或者它下面还有打过的队(重新挑战保存后会被清掉)都返回 None。行: 左边队号「14 ·」, 右边「+1240」。"""
    labels = [(int(match[1]), box) for box in texts if (match := ROW_LABEL_RE.match(_clean(box.name)))]
    scores = [box for box in texts if ROW_SCORE_RE.match(_clean(box.name))]

    def scored(label):
        return any(abs(_middle_y(box) - _middle_y(label)) <= max(box.height, label.height) for box in scores)

    target = next((box for value, box in labels if value == number), None)
    if target is None or not scored(target):
        return None
    if any(value > number and scored(box) for value, box in labels):
        return None
    return target


# ---------------- 打差了重打 / 换队 ----------------
RETRY_SAME = 'same'  # 同一队在这个位置再打一次
RETRY_SWAP = 'swap'  # 换一队在这个位置打
RETRY_CARD = 'card'  # 同一队换一张增幅回路再打一次(两张估得差不多, 比一比; matrix_cards.close_second)
RETRY_GOOD = 0.75  # 打出估分的这么多成算打得还行
RETRY_GOOD_FALLEN = 0.9  # 有人倒了: 到估分九成才算还行
RETRY_GAP = 0.2  # 比估分(或已有最好的)少不到这一轮一只怪满血分值的这么多成, 不值得再花一局
SAME_TEAM_TRIES = 2  # 同一队在一个位置最多打几次, 再不行换队
SLOT_TEAMS = 3  # 一个位置最多试几支队


@dataclass(frozen=True)
class Attempt:
    """一个位置打的一次: 谁(frozenset)、得分、开打前模型估的分(没有模型 None)、有没有人倒、
    这一局里有人倒了重开过几次(场内 esc 菜单的「重新挑战」, 见 MatrixTask.fight_once)。"""
    members: frozenset
    score: float
    expected: float | None = None
    fallen: bool = False
    restarts: int = 0


def underperformed(attempt, unit):
    """打差了: 比估分少得多, 少的分也够多(unit = 这一轮一只怪满血的分); 没有估分时只看有没有人倒。"""
    if attempt.expected is None or attempt.expected <= 0:
        return attempt.fallen
    good = RETRY_GOOD_FALLEN if attempt.fallen else RETRY_GOOD
    return attempt.score < good * attempt.expected and attempt.expected - attempt.score >= RETRY_GAP * unit


def next_try(attempts, extra, unit):
    """一个位置按顺序打过的几次 -> RETRY_SAME / RETRY_SWAP / None(不打了, 留分最高的那次)。
    最后一次打差了: 这队打不满 SAME_TEAM_TRIES 次就再打一次, 打满了换一队(最多 SLOT_TEAMS 队; 没有估分不换);
    局里倒人重开过的也算这队打过几次(重开过还打差了就直接换队, 不再原队重打); extra = 这个位置最多再打几次。"""
    if not attempts or len(attempts) - 1 >= extra:
        return None
    last = attempts[-1]
    if not underperformed(last, unit):
        return None
    tries = sum(1 + attempt.restarts for attempt in attempts if attempt.members == last.members)
    if tries < SAME_TEAM_TRIES:
        return RETRY_SAME
    if last.expected is not None and len({attempt.members for attempt in attempts}) < SLOT_TEAMS:
        return RETRY_SWAP
    return None


def worth_trying(expected, best, unit):
    """这一局估的分比这个位置已有最好的高出够多(没有估分当值得): 才再花一局。"""
    return expected is None or expected - best >= RETRY_GAP * unit


def refund(fatigue, members):
    """这个位置换成别的队的记录: 原来那队每人退 1 点。"""
    for name in members:
        fatigue[name] = fatigue.get(name, 0) + 1


def parse_team_number(text):
    """编队页圆圈左边的队号「01」「13」(OCR 偶尔把 0 读成 O) -> int; 读不出 None。"""
    text = _clean(text).translate(str.maketrans({'O': '0', 'o': '0'}))
    match = re.search(r'\d{1,3}', text)
    if match is None:
        return None
    number = int(match[0])
    return number if number > 0 else None


def parse_resistances(text):
    """「热熔抗性」「气动抗性」 -> (Elements, …), 按出现顺序不重复。"""
    return tuple(dict.fromkeys(ELEMENT_BY_ZH[word] for word in RESIST_RE.findall(_clean(text))))


def resist_zh(resisted):
    return '、'.join(ELEMENT_ZH.get(element, str(element)) for element in resisted)


@dataclass(frozen=True)
class TeamInfo:
    """编队页上读到的: 队号、怪抗的属性、第几轮、得分倍率。"""
    number: int | None = None
    resisted: tuple = ()
    round: int | None = None
    multiplier: float | None = None


def parse_team_info(number_text, enemy_text, left_text=''):
    """number_text: 队号那一小块; enemy_text: 右边怪名字和抗性那块; left_text: 左边「第1轮 得分倍率:1.00」那块。"""
    left = _clean(left_text)
    round_match = ROUND_RE.search(left)
    multiplier = MULTIPLIER_RE.search(left)
    return TeamInfo(number=parse_team_number(number_text), resisted=parse_resistances(enemy_text),
                    round=int(round_match[1]) if round_match else None,
                    multiplier=float(multiplier[1]) if multiplier else None)


@dataclass(frozen=True)
class MatrixResult:
    """结算页左边: 这队得分、当前总积分、挑战进度(第几轮, 现在打到这轮第几只(1 起) / 一共几只)。读不到的是 None。
    「第1轮（2/5）」= 第 1 轮第 2 只还活着(12-14 挑战记录核对: 打完第 1 只、第 2 只剩 64% 时就是 2/5)。"""
    team_score: int | None = None
    total: int | None = None
    round: int | None = None
    current: int | None = None
    enemies: int | None = None

    def summary(self):
        parts = []
        if self.team_score is not None:
            parts.append(f'得分 {self.team_score}')
        if self.total is not None:
            parts.append(f'总积分 {self.total}')
        if self.round is not None:
            progress = f'第 {self.round} 轮'
            if self.current is not None and self.enemies:
                progress += f' {self.current}/{self.enemies}'
            parts.append(progress)
        return ', '.join(parts)


def parse_result(text):
    """结算页左边那块的字(「队伍得分6264当前总积分182814挑战进度第4轮（1/5）」) -> MatrixResult。"""
    text = _clean(text)
    team = TEAM_SCORE_RE.search(text)
    total = TOTAL_RE.search(text)
    progress = PROGRESS_RE.search(text)
    return MatrixResult(
        team_score=int(team[1]) if team else None,
        total=int(total[1]) if total else None,
        round=int(progress[1]) if progress else None,
        current=int(progress[2]) if progress else None,
        enemies=int(progress[3]) if progress else None,
    )


def total_settled(previous, current):
    """结算页连着读的两次: 当前总积分都读到了而且一样, 才算停下来了(它出来时有往上滚的动画, 12-15 实机读到过
    滚动中的 2441、23943、36052)。"""
    return previous is not None and current.total is not None and current.total == previous.total


def fill_result(current, previous):
    """这次没读到的项用上一次读到的补。"""
    if previous is None:
        return current
    return MatrixResult(*(now if now is not None else before for now, before in zip(
        (current.team_score, current.total, current.round, current.current, current.enemies),
        (previous.team_score, previous.total, previous.round, previous.current, previous.enemies))))


def check_team_score(result, total_before, record=0):
    """用总积分核对结算页的队伍得分: 开打前编队页的总积分 − 这个位置原来的记录(没打过是 0, 重打是原记录)
    + 这队得分 = 结算页的当前总积分(12-15 两次重打也是这么算的: 16662 − 2787 + 3741 = 17616)。
    对不上、但去掉开头的「1」就对上了: 得分左边的金色三角被认成了「1」(12-15 实机 373 → 1373、3404 → 13404),
    用去掉后的数。返回 (MatrixResult, 要记进日志的话): 对得上、缺数核对不了的说明是空的; 别的对不上只说明, 不改分。"""
    score, total = result.team_score, result.total
    if score is None or total is None or total_before is None:
        return result, ''
    base = total_before - (record or 0)
    if base + score == total:
        return result, ''
    digits = str(score)
    rest = digits[1:]
    if digits.startswith('1') and rest and not (len(rest) > 1 and rest.startswith('0')) \
            and base + int(rest) == total:
        fixed = int(rest)
        return replace(result, team_score=fixed), (
            f'队伍得分读成 {score}, 去掉开头的「1」是 {fixed}: 开打前总积分 {total_before}'
            + (f' − 原记录 {record}' if record else '') + f' + {fixed} = {total}, 和结算页总积分对上了, 按 {fixed} 算')
    return result, (f'队伍得分 {score} 和总积分对不上: 开打前总积分 {total_before}'
                    + (f' − 原记录 {record}' if record else '') + f' + {score} = {base + score}, '
                    f'结算页是 {total}(差 {total - base - score:+d}), 分照读到的记')


# ---------------- 怪头像条 ----------------
# 编队页左下 5 个怪的头像(12-14 实机 2560x1440 量的): 选中的那只变大(带「R4」和剩余血量), 别的一样大。
# 点头像只是换着看右边那只怪的名字、抗性、推荐特性, 不改什么。
PORTRAIT_LEFT = 170  # 第一个头像左边
PORTRAIT_PITCH = 148  # 没选中的头像一个占多宽(含间隔)
PORTRAIT_HALF = 64  # 没选中的头像半宽
PORTRAIT_SPAN = 296  # 选中的那个占多宽(含间隔)
PORTRAIT_Y = 1164


def portrait_x(index, selected):
    """第 index 个头像的中心 x(2560 下); selected = 现在选中的是第几个(不知道 None: 只对第 0 个准)。"""
    if selected is None or index < selected:
        return PORTRAIT_LEFT + index * PORTRAIT_PITCH + PORTRAIT_HALF
    if index == selected:
        return PORTRAIT_LEFT + index * PORTRAIT_PITCH + PORTRAIT_SPAN // 2
    return PORTRAIT_LEFT + selected * PORTRAIT_PITCH + PORTRAIT_SPAN + (index - selected - 1) * PORTRAIT_PITCH \
        + PORTRAIT_HALF


# ---------------- 挑队 ----------------

@dataclass
class MatrixJob:
    sub: str
    number: int  # 队号(编队页读到的; 读不到按这次第几队)
    candidate: object  # planner.Candidate
    manual: bool = False  # 用户在配队表里指定的
    native: bool = False  # 用户选了「原代码」, 队是程序在内置代码的队里挑的
    notes: tuple = ()
    card: str = ''  # 这次一定带这张增幅回路(重打比卡时), '' = 照平常的选法

    @property
    def entry(self):
        return self.candidate.entry

    @property
    def order(self):
        """一二三号位的类名。"""
        return tuple(self.candidate.order or self.candidate.entry.members)

    @property
    def label(self):
        return f'{MATRIX_LABELS.get(self.sub, self.sub)} 第 {self.number} 队'

    @property
    def team_label(self):
        return team_zh(self.order, self.entry.rover_form, self.entry.char_modes)


def can_field(candidate, fatigue, banned=(), rover_form=None):
    """这队现在上得了吗: 每人还有疲劳(列表里没读到的人当还有 1 点), 没被划掉(列表里找不到),
    漂泊者现在的形态(读到了的话)是轴要的。"""
    for name in candidate.members:
        if name in banned or fatigue.get(name, 1) <= 0:
            return False
    form = candidate.entry.rover_form
    return not (ROVER in candidate.members and form is not None and rover_form is not None and form != rover_form)


def field_capacity(pools, fatigue, banned=()):
    """现在还能上的人 {类名: 还能上几次}: 矩阵勾了的人里列表上找得到、疲劳没用光的(没读到的当还有 1 点)。"""
    roster = pools.roster
    names = roster.owned_classes() if roster is not None else {
        name for candidate in pools.ranked for name in candidate.members}
    return {name: fatigue.get(name, 1) for name in names if name not in banned and fatigue.get(name, 1) > 0}


def planned_now(pools, fatigue, banned=(), rover_form=None, remaining=None, low_first=True):
    """用现在还能上的人照配队表同一套排(尽量多出队; remaining = 还要打几队, 给了就只排这么多支最强的),
    按出场顺序排(low_first: 奇点扩张 matrix_order 命座低的先上; 关着 = 稳态协议, 强的先上)。
    -> (排上的队, 排剩下的能上的队(强的在前))。没有角色库时(只在单测里)排不了队, 能上的队都算排上的、强的在前。"""
    fieldable = [candidate for candidate in pools.ranked if can_field(candidate, fatigue, banned, rover_form)]
    if pools.roster is None:
        return fieldable, []
    planned = auto_teams(fieldable, field_capacity(pools, fatigue, banned), remaining, pools.roster, MODE_MATRIX,
                         pools.options, rover_form)
    if low_first:
        planned = matrix_order(planned)
    seen = {id(candidate) for candidate in planned}
    return planned, [candidate for candidate in fieldable if id(candidate) not in seen]


def teams_now(pools, fatigue, banned=(), rover_form=None, remaining=None, low_first=True):
    """planned_now 排上的队, 后面再接上排剩下的能上的队(给避抗性换着挑, 强的在前)。"""
    planned, rest = planned_now(pools, fatigue, banned, rover_form, remaining, low_first)
    return planned + rest


def fill_now(pools, fatigue, banned=(), rover_form=None):
    """剩下的人凑一队(凑数, 内置代码打); 没开按定位凑、或者凑不出三个人时空列表。"""
    options = pools.options
    if pools.roster is None or options is None or not options.allow_generic:
        return []
    return fill_teams(field_capacity(pools, fatigue, banned), pools.roster, MODE_MATRIX, options, 1, rover_form)


def _avoid(candidates, resisted):
    """按顺序挑第一支主C不是被抗属性的; 都被抗返回 None。"""
    return next((candidate for candidate in candidates
                 if team_element(candidate.members, candidate.entry.rover_form) not in resisted), None)


def choose_team(sub, number, pools, fatigue, resisted=(), banned=(), rover_form=None, preferred=(),
                avoid_resist=True, remaining=None, state=None):
    """这一队上谁。pools: planner.candidate_pools 的结果; fatigue: {类名: 剩余疲劳}; resisted: 怪抗的属性;
    banned: 列表里找不到的人; preferred: 先在这几队里挑(稳态协议配队表排好的 3 队, 按顺序);
    remaining: 算上这队还要打几队(定了队数、「最多打几队」时), 只在最强的这么多支里按出场顺序挑; None = 打到疲劳用完。
    出场顺序: 奇点扩张命座低的先上, 稳态协议强的先上。
    state: matrix_model.MatrixState(读到了这期的 5 只怪和现在的进度): 奇点扩张自动挑的队按出分模型排先后
    (看后面几只怪的抗性、推荐体系, 见 matrix_model), 不再只看眼前这只怪的抗性。
    返回 (MatrixJob 或 None, 说明)。"""
    notes = []
    slot = slot_id((MODE_MATRIX, sub, number))
    wanted = pools.manual.get(slot)
    native = isinstance(wanted, str) and wanted == NATIVE_PICK
    picked_notes = tuple(pools.notes.get(slot, ()))  # 指定的轴没了改用这队自动用的那份、挑的人用不了
    if wanted is not None and not native:
        if can_field(wanted, fatigue, banned, rover_form):
            return MatrixJob(sub, number, wanted, manual=True, notes=picked_notes), picked_notes
        notes.append('指定的队上不了(有人疲劳用光、列表里找不到或漂泊者形态不对), 改成自动挑')
    elif slot in pools.manual and wanted is None:
        notes.extend(picked_notes or (MISSING_PICK,))
    planned = []
    if native:  # 和配队表一样只在内置标准队里挑(凑不出就空着)
        groups = [[candidate for candidate in pools.natives if can_field(candidate, fatigue, banned, rover_form)]]
    else:
        planned, rest = planned_now(pools, fatigue, banned, rover_form, remaining, low_first=sub != MATRIX_STABLE)
        groups = [[candidate for candidate in preferred if can_field(candidate, fatigue, banned, rover_form)],
                  planned + rest]
    usable = next((group for group in groups if group), [])
    if not usable:
        notes.append('剩下的人凑不出内置代码的队' if native else '剩下的人凑不出队')
        return None, tuple(notes)
    if state is not None and sub == MATRIX_SINGULARITY and planned and usable is groups[-1]:
        try:
            ordered, model_notes = order_candidates(planned, state, pools.roster)
        except Exception as e:  # noqa: BLE001 模型出错不能耽误打本: 照原来的规矩挑
            notes.append(f'出分模型出错({e}), 照命座低的先上挑')
        else:
            notes.extend(model_notes)
            return MatrixJob(sub, number, ordered[0], notes=tuple(notes)), tuple(notes)
    choice = usable[0]
    if avoid_resist and resisted:
        better = _avoid(usable, resisted)
        if better is None and len(groups) > 1 and groups[0]:
            better = _avoid(groups[-1], resisted)  # 排好的几队都被抗, 别的队里有不被抗的
        if better is None:
            notes.append(f'能上的队主C都是{resist_zh(resisted)}属性, 照上')
        else:
            if better is not choice:
                notes.append(f'怪抗{resist_zh(resisted)}, 换成不被抗的队')
            choice = better
    return MatrixJob(sub, number, choice, native=native, notes=tuple(notes)), tuple(notes)


def settle_unseen(fatigue, members, unknown_elements=(), element_of=None, seen=()):
    """角色列表从头翻到尾读完以后: members 里列表上没看到能上的卡的人记 0 点(疲劳用光的卡灰着, 认不出来)。
    seen: 看到了能上的卡、只是疲劳数字没读出来的人, 不记 0(没读到的当还有 1 点)。
    有认不出的卡(多半穿着素材里没有的皮肤)时, 和它们同元素的人先不下结论(编队找不到时再挨个点卡认);
    认不出的卡连元素也看不出(None)就谁都不下结论。返回记成 0 的人。"""
    unknown = set(unknown_elements or ())
    if None in unknown:
        return []
    zero = []
    for name in members:
        if name in fatigue or name in seen:
            continue
        element = element_of(name) if element_of is not None else None
        if unknown and (element is None or element in unknown):
            continue
        fatigue[name] = 0
        zero.append(name)
    return zero


def any_team_left(pools, fatigue, banned=(), rover_form=None):
    """还有能上的队吗(现成的队, 或者剩下的人还凑得出一队)。"""
    return any(can_field(candidate, fatigue, banned, rover_form) for candidate in pools.ranked) \
        or bool(fill_now(pools, fatigue, banned, rover_form))


# ---------------- 模板角色 / 等级 ----------------

LOW_TEMPLATE = '用模板角色'
LOW_SKIP = '不上场'
LOW_CHOICES = (LOW_TEMPLATE, LOW_SKIP)
FULL_LEVEL = 90
MEMBER_SPLIT_RE = re.compile(r'[\s,，、;；/|]+')


def parse_members(text, members):
    """「秧秧, 桃祈 莫特斐」 -> (认出来的类名(按顺序不重复), 认不出的那几段)。members: 拿来认的类名。"""
    found, unknown = [], []
    for token in MEMBER_SPLIT_RE.split(str(text or '')):
        if not token:
            continue
        name = match_member(token, members)
        if name is None:
            unknown.append(token)
        elif name not in found:
            found.append(name)
    return tuple(found), tuple(unknown)


def is_low(name, levels, threshold):
    level = levels.get(name)
    return level is not None and level < threshold


def template_members(members, levels, threshold, low_policy=LOW_TEMPLATE, chosen=()):
    """这一队里从「模板角色」页签选的人: 用户点名的, 加上(低等级用模板时)自己的等级读到了、低于 threshold 的。
    漂泊者不换: 模板里他是哪个形态对不上轴。"""
    return {name for name in members if name != ROVER and (
        name in chosen or (low_policy == LOW_TEMPLATE and is_low(name, levels, threshold)))}


def skipped_low(levels, threshold, low_policy=LOW_TEMPLATE, chosen=()):
    """低等级设成不上场时, 挑队要当列表里没有的人(用户点名用模板的照样上)。"""
    if low_policy != LOW_SKIP:
        return set()
    return {name for name in levels if is_low(name, levels, threshold) and name not in chosen}


def spend(fatigue, members):
    """出战一次, 每人扣 1 点(没读到的人按 1 点算, 扣完是 0)。"""
    for name in members:
        fatigue[name] = max(0, fatigue.get(name, 1) - 1)
