"""终焉矩阵奇点扩张的出分模型: 估每支队一局能打多少、会打到哪几只怪, 照后面几只怪的抗性和推荐体系排出场顺序;
每打完一队记下来, 解这期每只怪满血值多少分、学每支队的实力。纯逻辑, 不碰游戏, 能单测。

机制(12-14 在游戏里看的, 加上这期 14 队的挑战记录解出来的):
- 每轮 5 只怪, 顺序固定、每轮一样, 最后一只是宝箱怪(这期「矩阵奇藏」: 伤害按 1.1 倍算分, 打死 +1000)。
  打完 5 只进下一轮, 血量跨队继承(没打死的下一队接着打)。
- 得分 = 打掉的血 x 这轮的得分倍率: 每只怪满血值多少分(P)越往后越高(这期 boss 4680 / 9159 / 20221 / 21220,
  宝箱 5667 / 13456 / 22241, 每轮几只 boss 一样), 一支队一局打出的伤害差不多是定的, 所以越往后打掉的血越少,
  但同样的伤害因为倍率(第 4 轮 1.25)值的分更多; 每打死一只还要等下一只出来、走过去(KILL_OVERHEAD)。
  所以弱队先上、强队放后面总分高(用户说的经验也是这样: 命座低的、老角色的队先上)。
- 怪「X抗性」: 主C是这个属性的队伤害打折(RESIST_FACTOR)。怪的「推荐特性」(谐度破坏 / 异常效应 / 同奏 /
  声骸技能 / 通用体系)和队伍的体系对上了打得多(怪身上有对应的增伤词条, SYSTEM_FACTOR)。
- 每期一批角色有「共鸣者强化」(最终伤害 +20~25%、全队某属性加成、多 1 点疲劳; boost_factor): 记录先折掉当期的
  强化再学, 排先后时乘上这期的。

队伍实力 = 这队一局打出的伤害, 折成「倍率 1、不抗不克」时的分:
- 没打过的队按主C命座、角色新旧、队伍类别估(prior_strength)。单位是这期第 1 轮一只 boss 满血(4680 分):
  2~3 链主C ≈ 2 只, 6 链 ≈ 5~6 只(用户说的「2/3 链一周目一个半到两个 boss、6 链三到五个」, 扣掉打死一只
  等下一只的时间正好对得上; 这期 14 队的记录也对得上)。
- 打过的按记录学(MatrixStore): 得分按当时的进度、怪、倍率倒推实力; 新的记录权重高(HALF_LIFE_DAYS 减半)。
  没打过的队用「同一个主C的队」和「全部队整体」比先验偏强偏弱多少修正。主C、命座、新旧、属性、体系,
  怪的抗性、推荐体系, 这些每期都有的东西就是跨期通用的标识; 每期的怪、血量、倍率从游戏里读、从记录里解。

排先后(plan_order): 剩下的队先从弱到强排, 再在附近换位置(每队离从弱到强的位置不超过 WINDOW), 让体系、属性
对得上的队碰上对的怪, 模拟总分明显更高才换; 每队开打前按游戏里读到的进度重排一次, 只上排在第一的那队。
"""
import difflib
import json
import math
import os
import random
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from coco_src.char.BaseChar import CharType, Elements
from coco_src.endgame.axis_catalog import (
    KIND_ADVANCED, KIND_FILL, KIND_GENERIC, KIND_NATIVE, KIND_NORMAL, KIND_OWN, KIND_WHEELCHAIR,
)
from coco_src.endgame.characters import CHEAP_CHAINS, ELEMENT_ZH, FOUR_STARS, ROVER, team_zh
from coco_src.endgame.damage_profile import team_damage
from coco_src.endgame.matrix_cards import card_gain, parse_card, rank_cards
from coco_src.endgame.planner import counted_chain, member_profile, release_rank, team_element

# ---------------- 体系 ----------------

SYS_BREAK = '谐度破坏'
SYS_ANOMALY = '异常效应'
SYS_TUNE = '同奏'
SYS_ECHO = '声骸技能'
SYS_GENERAL = '通用'
# 「推荐特性」里的写法 -> 体系; 认不出的照原样当一个体系(以后出了新体系, 角色在 CHAR_SYSTEMS 补)
SYSTEM_WORDS = (
    (SYS_BREAK, ('谐度', '偏移', '震谐')),
    (SYS_ANOMALY, ('异常',)),
    (SYS_TUNE, ('同奏',)),
    (SYS_ECHO, ('声骸',)),
    (SYS_GENERAL, ('通用',)),
)
# 角色带的体系(没写的算通用)。谐度破坏: 谐度·偏移、震谐; 异常效应: 霜渐、风蚀、光噪这些负面效果; 同奏: 同奏响应;
# 声骸技能: 靠声骸技能打伤害的。拿不准的先不写, 实力学出来以后差不多也能补上
CHAR_SYSTEMS = {
    'Aemeath': (SYS_BREAK, SYS_ANOMALY), 'Linnai': (SYS_BREAK,), 'Mornye': (SYS_BREAK,),
    'Hiyuki': (SYS_ANOMALY,), 'Lucilla': (SYS_ANOMALY,), 'Cartethyia': (SYS_ANOMALY,), 'Ciaccona': (SYS_ANOMALY,),
    'Phoebe': (SYS_ANOMALY,), 'Zani': (SYS_ANOMALY,),
    'Hsin': (SYS_TUNE,), 'Suoming': (SYS_TUNE,),
    'Galbrena': (SYS_ECHO,), 'Qiuyuan': (SYS_ECHO,),
}
# 双模态角色: 轴写了用哪个模态就只算那一个
MODE_SYSTEMS = {('Aemeath', '震谐'): SYS_BREAK, ('Aemeath', '聚爆'): SYS_ANOMALY}
ROVER_SYSTEMS = {Elements.WIND: (SYS_ANOMALY,), Elements.SPECTRO: (SYS_ANOMALY,)}  # 风主风蚀、光主光噪
# 增幅回路卡名里认体系的字(这期: 通用强化 / 异常效应强化 / 基础伤害强化(护盾、声骸技能、同奏) / 谐度破坏强化)
CARD_WORDS = {
    SYS_BREAK: ('谐度',), SYS_ANOMALY: ('异常',), SYS_TUNE: ('同奏', '基础伤害'), SYS_ECHO: ('声骸', '基础伤害'),
    SYS_GENERAL: ('通用',),
}
SIDE_WEIGHT = 0.5  # 体系是队友带的(主C没有): 对上怪的推荐体系只算一半


# OCR 偶尔把字读成繁体(12-14 实机: 「推荐特性 異常效应体系」): 体系、卡名、怪名、抗性里会用到的字先换回简体
_SIMPLIFIED = str.maketrans('異諧壞聲應體擊協傷強擴張點熱導電氣動滅飛達婭無陣礎響輪',
                            '异谐坏声应体击协伤强扩张点热导电气动灭飞达娅无阵础响轮')


def simplify(text):
    return str(text or '').translate(_SIMPLIFIED)


def normalize_system(word):
    word = simplify(word).strip()
    for system, words in SYSTEM_WORDS:
        if any(part in word for part in words):
            return system
    return word


def leads(members, rover_form=None):
    """挑大梁的人: 队里的主C(漂泊者是主C形态也算); 没有主C的取副C。"""
    roles = {name: member_profile(name, rover_form)[0] for name in members}
    return [name for name, role in roles.items() if role == CharType.MAIN_DPS] \
        or [name for name, role in roles.items() if role == CharType.SUB_DPS]


def lead_of(members, roster=None, rover_form=None):
    """估实力看的那个主C: 几个主C取非四星/常驻的、命座高的、新的; 没有输出位 None。"""
    pool = leads(members, rover_form)
    if not pool:
        return None
    rank = release_rank()

    def key(name):
        chain = counted_chain(name, roster, rover_form) if roster is not None else 0
        return name not in CHEAP_CHAINS, chain, rank.get(name, 0.0)

    return max(pool, key=key)


def char_systems(name, rover_form=None, modes=None):
    if name == ROVER:
        return ROVER_SYSTEMS.get(rover_form, ())
    mode = (modes or {}).get(name)
    if (name, mode) in MODE_SYSTEMS:
        return MODE_SYSTEMS[(name, mode)],
    return CHAR_SYSTEMS.get(name, ())


def team_systems(members, rover_form=None, modes=None):
    """队伍的体系和分量 ((体系, 权重), …): 主C带的权重 1, 队友带的 SIDE_WEIGHT; 谁都没有 = ((通用, 1.0),)。"""
    main = set(leads(members, rover_form))
    weights = {}
    for name in members:
        weight = 1.0 if name in main else SIDE_WEIGHT
        for system in char_systems(name, rover_form, modes):
            weights[system] = max(weights.get(system, 0.0), weight)
    if not weights:
        return (SYS_GENERAL, 1.0),
    return tuple(sorted(weights.items(), key=lambda item: -item[1]))


def card_for(systems, titles, general=True):
    """这队选哪张增幅回路: systems = team_systems; titles = 增幅回路页读到的卡名。
    先找主C体系对得上的卡, 没有就找「通用」那张(general=False 不找)。-> (位置 1 起, 卡名) 或 None(都对不上)。"""
    wanted = [system for system, weight in systems if weight >= 1.0 and system != SYS_GENERAL]
    wanted += [SYS_GENERAL] if general else []
    for system in wanted:
        for word in CARD_WORDS.get(system, (system,)):
            for index, title in enumerate(titles or (), start=1):
                if title and word in simplify(title):
                    return index, title
    return None


# ---------------- 怪 ----------------

LEVEL_RE = re.compile(r'Lv\.?\s*\d+', re.IGNORECASE)
RESIST_RE = re.compile(r'(热熔|冷凝|导电|气动|衍射|湮灭)抗性')
SYSTEM_RE = re.compile(r'([一-鿿]{2,6}?)体系')
CHEST_RE = re.compile(r'奇藏')
NOT_NAME = re.compile(r'[^一-鿿·]')
ELEMENT_BY_ZH = {zh: element for element, zh in ELEMENT_ZH.items()}
STRIP_RE = re.compile(r'[Rr]\s*(\d{1,2}?)\s*(\d{1,3}(?:[.,]\d{1,2})?)\s*[%％]')  # 「R4 80.73%」「R480.73%」
HP_RE = re.compile(r'(?<![\d.,])(\d{1,4}(?:[.,]\d{1,2})?)\s*[%％]')
ROUND_TAG_RE = re.compile(r'[Rr]\s*(\d{1,2})(?!\d)')
NAME_MATCH = 0.6


def _clean(text):
    return simplify(text).replace(' ', '')


@dataclass(frozen=True)
class Enemy:
    """一只怪: 名字、抗的属性、推荐的体系、是不是每轮最后的宝箱怪。"""
    name: str
    resisted: tuple = ()
    system: str = ''
    chest: bool = False

    def describe(self):
        parts = [self.name]
        if self.resisted:
            parts.append('抗' + '、'.join(ELEMENT_ZH.get(element, str(element)) for element in self.resisted))
        if self.system and self.system != SYS_GENERAL:
            parts.append(self.system)
        return ' '.join(parts)


def parse_system(text):
    """「推荐特性 声骸技能体系」 -> '声骸技能'; 没有 ''。有「推荐特性」的只看它后面(前面是危机演进的词条)。"""
    text = _clean(text)
    match = SYSTEM_RE.search(text.split('推荐特性', 1)[-1]) or SYSTEM_RE.search(text)
    return normalize_system(match[1]) if match else ''


def parse_enemy(head_text, panel_text=''):
    """编队页右边: head_text = 名字那块(「Lv.120 辛吉勒姆衍射抗性」), panel_text = 下面危机演进 / 推荐特性那块。
    -> Enemy; 读不出名字 None。"""
    head = _clean(head_text)
    resisted = tuple(dict.fromkeys(ELEMENT_BY_ZH[word] for word in RESIST_RE.findall(head)))
    name = RESIST_RE.sub('', LEVEL_RE.sub('', head))
    name = NOT_NAME.sub('', name.replace('全属性抗性相同', '').replace('抗性', ''))
    if not name:
        return None
    chest = bool(CHEST_RE.search(name) or CHEST_RE.search(_clean(panel_text)))
    return Enemy(name, resisted, parse_system(panel_text), chest)


def _percent(raw):
    value = float(raw.replace(',', '.'))
    if value > 100 and '.' not in raw and ',' not in raw and value <= 10000:  # 「80.73」的点没读出来
        value /= 100
    return value / 100 if 0 <= value <= 100 else None


def parse_strip(text):
    """怪头像条上选中那只的「R4」「80.73%」 -> (第几轮 或 None, 剩多少血 0~1 或 None)。
    两块字连着读成「R480.73%」也认(轮数取短的、血量不超过 100%)。"""
    text = str(text or '')
    for match in STRIP_RE.finditer(text):
        hp = _percent(match[2])
        if hp is not None:
            return int(match[1]), hp
    round_match = ROUND_TAG_RE.search(text)
    hp_match = HP_RE.search(text)
    return (int(round_match[1]) if round_match else None), (_percent(hp_match[1]) if hp_match else None)


def same_name(a, b):
    return a == b or difflib.SequenceMatcher(None, a, b).ratio() >= NAME_MATCH


def find_enemy(enemies, name, start=0):
    """名字在这期怪的列表里是第几只(从 start 往后找, 找不到再从头找; OCR 差一两个字也算); 找不到 None。"""
    order = list(range(start, len(enemies))) + list(range(0, min(start, len(enemies))))
    exact = next((index for index in order if enemies[index].name == name), None)
    if exact is not None:
        return exact
    return next((index for index in order if same_name(enemies[index].name, name)), None)


# ---------------- 进度和这期的分值 ----------------

CHEST_SCORE = 1.1  # 宝箱怪伤害按 1.1 倍算分
CHEST_BONUS = 1000  # 打死宝箱怪加的分
# 每只怪满血值多少分(含倍率): 这期 14 队记录解出来的, 新的一期先拿它当底, 打了几队以后按记录解
DEFAULT_POINTS = {
    False: {1: 4680.0, 2: 9159.0, 3: 20221.0, 4: 21220.0},
    True: {1: 5667.0, 2: 13456.0, 3: 22241.0},
}
DEFAULT_MULTIPLIERS = {1: 1.0, 4: 1.25}  # 读到过的得分倍率; 中间的轮照线性算, 编队页每队都读
MULTIPLIER_STEP = 0.25 / 3
LATE_GROWTH = 1.05  # 没见过的轮: 满血分数每轮再涨这么多


@dataclass(frozen=True)
class Progress:
    """打到哪了: 第几轮(1 起)、这轮第几只(0 起)、它还剩多少血(0~1)。"""
    round: int = 1
    index: int = 0
    hp: float = 1.0

    def at(self):
        return self.round, self.index


def default_points(round_, chest=False):
    boss = DEFAULT_POINTS[False]

    def boss_at(number):
        if number in boss:
            return boss[number]
        if number < min(boss):
            return boss[min(boss)]
        last = max(boss)
        return boss[last] * LATE_GROWTH ** (number - last)

    if not chest:
        return boss_at(round_)
    table = DEFAULT_POINTS[True]
    if round_ in table:
        return table[round_]
    if round_ < min(table):
        return table[min(table)]
    last = max(table)
    return table[last] * boss_at(round_) / boss_at(last)


def season_key(enemies):
    return '|'.join(enemy.name for enemy in enemies)


# ---------------- 共鸣者强化 ----------------
# 每期(阶段)一批角色在矩阵里被强化(险境强袭页右下「共鸣者强化」, 12-14 实机这期 12 个): 多是老角色「角色最终伤害
# 提升 20%/25%」, 有的再加「施放共鸣解放时, 队伍中的角色湮灭伤害加成提升 20%」这种给全队的, 有的多 1 点疲劳。
# 记录按当期的强化折算成「不带强化」的实力(学到的才能跨期用), 排先后时再按这期的强化乘回去。

LEAD_SHARE = 0.7  # 一队的伤害大概几成是主C打的(主C最终伤害 +25% ≈ 全队 +17.5%)
SUB_SHARE = 0.2
SUPPORT_SHARE = 0.1
ELEMENT_BUFF_WEIGHT = 0.45  # 「X伤害加成」和装备、别的加成相加, 只顶这么多成最终伤害; 只算主C是这个属性的队
SKILL_BUFF_WEIGHT = 0.25  # 「共鸣技能加成」这种只加某一种伤害的, 再打个折
FINAL_RE = re.compile(r'最终伤害提升\s*(\d{1,3})\s*[%％]')
TEAM_BUFF_RE = re.compile(r'队伍中的角色\s*([一-鿿]{2,4}?)\s*(?:伤害)?加成提升\s*(\d{1,3})\s*[%％]')
FATIGUE_RE = re.compile(r'疲劳值增加\s*(\d)\s*点|[+＋]\s*(\d)\s*在本阶段')


@dataclass(frozen=True)
class Boost:
    """一个角色这期的强化: 最终伤害 +final, 放共鸣解放时全队 team_kind(属性或伤害类型)加成 +team, 多几点疲劳。"""
    final: float = 0.0
    team: float = 0.0
    team_kind: str = ''
    fatigue: int = 0

    def describe(self):
        parts = []
        if self.final:
            parts.append(f'最终伤害+{self.final * 100:.0f}%')
        if self.team:
            parts.append(f'全队{self.team_kind}+{self.team * 100:.0f}%')
        if self.fatigue:
            parts.append(f'疲劳+{self.fatigue}')
        return ' '.join(parts) or '没读出强化'


def parse_boost(text):
    """「共鸣者强化」右边说明(OCR 拼成一串) -> Boost。"""
    text = _clean(text)
    final = FINAL_RE.search(text)
    team = TEAM_BUFF_RE.search(text)
    fatigue = FATIGUE_RE.search(text)
    extra = int(fatigue[1] or fatigue[2]) if fatigue else (1 if '额外疲劳' in text else 0)
    return Boost(int(final[1]) / 100 if final else 0.0, int(team[2]) / 100 if team else 0.0,
                 team[1] if team else '', extra)


def boost_factor(members, boosts, rover_form=None, roster=None):
    """这队吃到这期的强化, 伤害大概乘多少(没有强化 1.0)。"""
    if not boosts:
        return 1.0
    lead = lead_of(members, roster, rover_form)
    element = team_element(members, rover_form)
    factor = 1.0
    for name in members:
        boost = boosts.get(name)
        if boost is None:
            continue
        role = member_profile(name, rover_form)[0]
        share = LEAD_SHARE if name == lead else SUB_SHARE if role in (CharType.MAIN_DPS, CharType.SUB_DPS) \
            else SUPPORT_SHARE
        factor *= 1 + share * boost.final
        if boost.team:
            buffed = ELEMENT_BY_ZH.get(boost.team_kind)
            if buffed is None:
                factor *= 1 + SKILL_BUFF_WEIGHT * boost.team
            elif buffed == element:
                factor *= 1 + ELEMENT_BUFF_WEIGHT * boost.team
    return factor


@dataclass
class Season:
    """一期奇点扩张: 5 只怪(顺序就是每轮打的顺序), 从记录解出来的满血分值 {(轮, 是不是宝箱): 分}, 读到的得分倍率,
    这期的共鸣者强化 {类名: Boost}(None = 还没读过)。"""
    enemies: tuple
    points: dict = field(default_factory=dict)
    multipliers: dict = field(default_factory=dict)
    seen: str = ''  # 第一次读到这期的日期
    boosts: dict | None = None
    cards: dict = field(default_factory=dict)  # 这期增幅回路 {卡名: 说明}(增幅回路页读的)

    @property
    def key(self):
        return season_key(self.enemies)

    def card_list(self, titles=None):
        """这期读到过说明的卡 -> [matrix_cards.Card]; titles 只要这几张(按给的顺序, 没存过说明的跳过)。"""
        names = [title for title in (titles if titles is not None else self.cards) if title in self.cards]
        return [parse_card(title, self.cards[title]) for title in names]

    def multiplier(self, round_):
        known = dict(DEFAULT_MULTIPLIERS)
        known.update(self.multipliers)
        if round_ in known:
            return known[round_]
        lower = sorted(number for number in known if number < round_)
        upper = sorted(number for number in known if number > round_)
        if lower and upper:
            low, high = lower[-1], upper[0]
            return known[low] + (known[high] - known[low]) * (round_ - low) / (high - low)
        if lower:
            last = lower[-1]
            slope = MULTIPLIER_STEP
            if len(lower) > 1:
                slope = min(MULTIPLIER_STEP, max(0.0, (known[last] - known[lower[-2]]) / (last - lower[-2])))
            return known[last] + slope * (round_ - last)
        first = upper[0]
        return max(1.0, known[first] - MULTIPLIER_STEP * (first - round_))

    def scale(self):
        """解出来的分值比默认的大多少(没解出来的轮照这个比例估)。"""
        ratios = [value / default_points(round_, chest) for (round_, chest), value in self.points.items() if value > 0]
        return math.exp(sum(math.log(ratio) for ratio in ratios) / len(ratios)) if ratios else 1.0

    def full_points(self, round_, chest=False):
        """第 round_ 轮一只怪满血值多少分(含倍率)。"""
        value = self.points.get((round_, bool(chest)))
        return value if value else default_points(round_, chest) * self.scale()

    def full_hp(self, round_, enemy):
        """满血折成「倍率 1、不加成」的分: 打掉它要花这么多实力。"""
        bonus = CHEST_SCORE if enemy.chest else 1.0
        return self.full_points(round_, enemy.chest) / (self.multiplier(round_) * bonus)

    def label(self, progress):
        """「第3轮 达妮娅 剩64%」"""
        name = self.enemies[progress.index].name if 0 <= progress.index < len(self.enemies) else '?'
        return f'第{progress.round}轮 {name} 剩{progress.hp:.0%}'


POSITION_TOLERANCE = 0.12  # 读到的进度和按得分推出来的差这么多只以上(再加跨过的只数 x 5%)算读错
MAX_ADVANCE = 200


def position(progress, count):
    """进度折成从第 1 轮第 1 只满血算起打掉了几只: 第 2 轮第 1 只剩 40% = count + 0.6。"""
    return (progress.round - 1) * count + progress.index + (1.0 - progress.hp)


def advance(start, points, season):
    """从 start 打掉 points 分(打死宝箱怪的奖励也在里面)以后到哪 -> (Progress, 用到的分值是不是都从记录解出来的)。
    算不出 (None, False)。"""
    count = len(season.enemies)
    if not count or start is None or points is None or points < 0:
        return None, False
    round_, index, hp = start.round, start.index, start.hp
    left, solved = float(points), True
    for _ in range(MAX_ADVANCE):
        chest = season.enemies[index].chest
        solved = solved and (round_, chest) in season.points
        full = season.full_points(round_, chest)
        if full <= 0:
            return None, False
        cost = hp * full
        if left < cost:
            return Progress(round_, index, max(0.0, hp - left / full)), solved
        left -= cost
        if chest:
            left = max(0.0, left - CHEST_BONUS)
        index, hp = index + 1, 1.0
        if index >= count:
            round_, index = round_ + 1, 0
    return None, False


def misread(read, expected, start, count):
    """读到的进度 read 和按上一队得分推出来的 expected 差太多: 读错了(12-14 实机: 61% 读成 15%、72% 读成 14%)。"""
    span = max(0.0, position(expected, count) - position(start, count))
    return abs(position(read, count) - position(expected, count)) > POSITION_TOLERANCE + 0.05 * span


def walk(start, end, count):
    """从 start 打到 end 经过的怪: [(轮, 第几只, 开打时剩的血, 打完剩的血)]; end 在 start 前面(读错了) None。"""
    if end.at() < start.at() or (end.at() == start.at() and end.hp > start.hp + 0.005):
        return None
    round_, index, hp = start.round, start.index, start.hp
    out = []
    for _ in range(200):
        if (round_, index) == end.at():
            out.append((round_, index, hp, max(0.0, min(hp, end.hp))))
            return out
        out.append((round_, index, hp, 0.0))
        index, hp = index + 1, 1.0
        if index >= count:
            round_, index = round_ + 1, 0
    return None


# ---------------- 一队怎么打 ----------------

RESIST_FACTOR = 0.7  # 主C属性被抗: 抗性 40% 对 10%, 伤害大约七成
SYSTEM_FACTOR = 1.3  # 主C的体系对上怪的推荐体系
KILL_OVERHEAD = 0.04  # 每打死一只, 等下一只出来、走过去耗掉的时间(占一局的比例)
MAX_SEGMENTS = 80


@dataclass
class TeamProfile:
    """排先后用的一支队: 主C属性、体系、估的实力(倍率 1 的分)。candidate = 挑队时对应的 planner.Candidate。"""
    key: str
    members: tuple
    rover_form: object = None
    element: object = None
    systems: tuple = ((SYS_GENERAL, 1.0),)
    strength: float = 0.0
    prior: float = 0.0
    seen: int = 0  # 学到了几条这队的记录
    candidate: object = None

    @property
    def label(self):
        return team_zh(self.members, self.rover_form)


def affinity(profile, enemy, resist=True):
    """这队打这只怪的伤害系数: 主C属性被抗打折, 体系对上怪的推荐体系加成。"""
    factor = 1.0
    if resist and profile.element is not None and profile.element in enemy.resisted:
        factor *= RESIST_FACTOR
    if enemy.system and enemy.system != SYS_GENERAL:
        weight = dict(profile.systems).get(enemy.system, 0.0)
        factor *= 1 + (SYSTEM_FACTOR - 1) * weight
    return factor


@dataclass(frozen=True)
class Fight:
    """模拟一队: 得分、打完停在哪、经过的怪 [(轮, 第几只, 开打时剩的血, 打完剩的血)]。"""
    points: float
    end: Progress
    segments: tuple

    @property
    def kills(self):
        return sum(1 for segment in self.segments if segment[3] <= 0)


def fight(strength, profile, start, season, resist=True):
    """实力 strength 的这队从 start 开打, 会打到哪、得多少分。"""
    enemies = season.enemies
    count = len(enemies)
    budget = max(0.0, float(strength))
    points = 0.0
    round_, index, hp = start.round, min(max(0, start.index), count - 1), min(1.0, max(0.0, start.hp))
    segments = []
    for _ in range(MAX_SEGMENTS):
        if budget <= 0:
            break
        enemy = enemies[index]
        rate = affinity(profile, enemy, resist)
        full = season.full_hp(round_, enemy)
        value = season.full_points(round_, enemy.chest)
        need = hp * full / rate
        if budget < need:
            dealt = budget * rate / full
            points += dealt * value
            segments.append((round_, index, hp, hp - dealt))
            hp -= dealt
            break
        budget -= need + strength * KILL_OVERHEAD
        points += hp * value + (CHEST_BONUS if enemy.chest else 0)
        segments.append((round_, index, hp, 0.0))
        index, hp = index + 1, 1.0
        if index >= count:
            round_, index = round_ + 1, 0
    return Fight(points, Progress(round_, index, hp), tuple(segments))


def infer_strength(points, profile, start, season, resist=True):
    """记下的这队得分倒推实力: 二分找模拟得分正好是它的实力。"""
    if not points or points <= 0:
        return 0.0
    low, high = 0.0, max(1.0, float(points))
    for _ in range(40):
        if fight(high, profile, start, season, resist).points >= points:
            break
        high *= 2
    for _ in range(40):
        middle = (low + high) / 2
        if fight(middle, profile, start, season, resist).points < points:
            low = middle
        else:
            high = middle
    return high


# ---------------- 排先后 ----------------

WINDOW = 3  # 每队最多比「从弱到强」的位置提前、推后几位: 大体还是弱的先上(用户的经验), 只在附近挑对得上怪的
SEARCH_KICKS = 30  # 局部搜到头以后随机挪两队再搜, 最多这么多次
SEARCH_SECONDS = 1.5  # 最多搜这么久(一般用不完)
KEEP_RULE = 0.01  # 排出来的比从弱到强高不到 1% 就照从弱到强: 模型不准, 小差别不折腾


def _run(order, start, season, resist, states=None, begin=0):
    """顺序打下去: states[k] = (第 k 队开打时的进度, 前 k 队的总分); 从第 begin 队往后算。"""
    states = list(states[:begin + 1]) if states else [(start, 0.0)]
    progress, total = states[begin]
    for profile in order[begin:]:
        result = fight(profile.strength, profile, progress, season, resist)
        progress, total = result.end, total + result.points
        states.append((progress, total))
    return states


def _local_search(order, start, season, resist, allowed, deadline):
    """两两换位置、把一队挪到别处(挪完要 allowed), 有更高的就换, 换到没得换(或到时间)。-> (顺序, states)。"""
    states = _run(order, start, season, resist)
    count = len(order)
    improved = True
    while improved and time.monotonic() < deadline:
        improved = False
        best = states[-1][1]
        for first in range(count):
            for second in range(count):
                if first == second:
                    continue
                moves = [_moved(order, first, second)]
                if first < second:
                    moves.append(_swapped(order, first, second))
                for trial in moves:
                    if not allowed(trial):
                        continue
                    trial_states = _run(trial, start, season, resist, states, min(first, second))
                    if trial_states[-1][1] > best + 1e-6:
                        order, states, improved = trial, trial_states, True
                        best = states[-1][1]
    return order, states


def plan_order(profiles, start, season, resist=True, window=WINDOW, seconds=SEARCH_SECONDS):
    """剩下的队怎么排总分最高 -> (顺序, 模拟总分, 从弱到强的模拟总分)。
    从「从弱到强」开始局部搜(两两换位置、挪位置, 每队离从弱到强的位置不超过 window), 搜到头了随机挪两队再搜
    (迭代局部搜索, 种子固定: 同样的输入排出来一样); 最好的比从弱到强高不到 KEEP_RULE 就照从弱到强。"""
    rule = sorted(profiles, key=lambda profile: profile.strength)
    rule_total = _run(rule, start, season, resist)[-1][1]
    if len(rule) < 2:
        return rule, rule_total, rule_total
    rank = {id(profile): index for index, profile in enumerate(rule)}

    def allowed(order):
        return all(abs(index - rank[id(profile)]) <= window for index, profile in enumerate(order))

    deadline = time.monotonic() + seconds
    rng = random.Random(len(rule) * 7919 + start.round * 31 + start.index)
    best, best_total = rule, rule_total
    current, current_total = None, None
    for _kick in range(SEARCH_KICKS + 1):
        if time.monotonic() >= deadline:
            break
        trial = list(rule if current is None else current)
        if current is not None:
            for _ in range(2):  # 随机挪两队(挪出窗口的不要)
                moved = _moved(trial, rng.randrange(len(trial)), rng.randrange(len(trial)))
                if allowed(moved):
                    trial = moved
        trial, states = _local_search(trial, start, season, resist, allowed, deadline)
        total = states[-1][1]
        if current is None or total >= current_total:
            current, current_total = trial, total
        if total > best_total + 1e-6:
            best, best_total = trial, total
    if best_total < rule_total * (1 + KEEP_RULE):
        return rule, rule_total, rule_total
    return best, best_total, rule_total


def _moved(order, source, target):
    trial = list(order)
    trial.insert(target, trial.pop(source))
    return trial


def _swapped(order, first, second):
    trial = list(order)
    trial[first], trial[second] = trial[second], trial[first]
    return trial


def forecast(order, start, season, resist=True):
    """按这个顺序打, 每队 (TeamProfile, Fight)。"""
    out, progress = [], start
    for profile in order:
        result = fight(profile.strength, profile, progress, season, resist)
        out.append((profile, result))
        progress = result.end
    return out


# ---------------- 先验实力 ----------------

UNIT = 4680.0  # 先验的单位: 这期第 1 轮一只 boss 满血值的分
BASE_OLD, BASE_NEW = 0.85, 1.7  # C0 主C: 最老的角色 ≈ 0.85 只第 1 轮 boss, 最新的 ≈ 1.7 只
CHAIN_FACTORS = (1.0, 1.2, 1.45, 1.75, 2.1, 2.6, 3.4)
KIND_FACTORS = {
    KIND_WHEELCHAIR: 1.0, KIND_NORMAL: 1.0, KIND_ADVANCED: 1.0, KIND_NATIVE: 0.9, KIND_OWN: 0.8,
    KIND_GENERIC: 0.55, KIND_FILL: 0.4,
}
FOUR_STAR_LEAD = 0.35  # 四星主C
STANDARD_LEAD = 0.5  # 常驻五星、漂泊者当主C
TEMPLATE_FACTOR = 0.8  # 队里有模板角色(90 级, 武器声骸是模板的)
NO_LEAD = 0.3  # 没有输出位的队


def chain_factor(chain):
    return CHAIN_FACTORS[min(len(CHAIN_FACTORS) - 1, max(0, int(chain or 0)))]


def prior_strength(members, roster=None, rover_form=None, kind=KIND_NORMAL, templates=()):
    """没打过的队估实力(倍率 1 的分)。"""
    lead = lead_of(members, roster, rover_form)
    template = TEMPLATE_FACTOR if set(templates or ()) & set(members) else 1.0
    kind_factor = KIND_FACTORS.get(kind, 0.8)
    if lead is None:
        return UNIT * NO_LEAD * kind_factor * template
    rank = release_rank().get(lead, 0.5)
    base = BASE_OLD + (BASE_NEW - BASE_OLD) * rank
    chain = counted_chain(lead, roster, rover_form) if roster is not None else 0
    rarity = FOUR_STAR_LEAD if lead in FOUR_STARS else STANDARD_LEAD if lead in CHEAP_CHAINS else 1.0
    return UNIT * base * chain_factor(chain) * rarity * kind_factor * template


def profile_key(members, rover_form=None, templates=()):
    """学实力按这个记: 队员(排好序, 模板角色带 ~)@漂泊者形态。"""
    templates = set(templates or ())
    names = '+'.join(name + ('~' if name in templates else '') for name in sorted(set(members), key=str.casefold))
    form = f'@{rover_form.name}' if rover_form is not None and ROVER in members else ''
    return names + form


# ---------------- 记录和学习 ----------------

LEARN_FILE = Path('cache') / 'endgame' / 'matrix_learn.json'
HALF_LIFE_DAYS = 35.0  # 记录过这么多天权重减半(差不多一期)
RECORD_LIMIT = 800
PRIOR_WEIGHT = 0.5  # 打过的队: 先验(按同主C、整体修正过的)算这么多条记录
GLOBAL_SHRINK = 2.0  # 整体偏强偏弱: 记录少时往「不偏」收
LEAD_SHRINK = 1.0
POINTS_PRIOR = 0.05  # 解每只怪满血分值时, 默认值算多大分量(很小: 有记录就听记录的)
SOLVE_ROUNDS = 60
# 增幅回路: 学的实力是「不带卡」的, 记录折掉带的那张卡估的收益, 估分时再乘上要带的卡。
# 不知道带的卡说明(以前的记录、没读出说明)的按这个算(一般选的卡大概 +20~30%)
DEFAULT_CARD_GAIN = 1.22
CARD_SHRINK = 1.0  # 学每队带每张卡的修正: 记录少时往「估得准」收


def _form_name(form):
    return form.name if isinstance(form, Elements) else ''


def _form_of(name):
    return Elements[name] if name in Elements.__members__ else None


@dataclass
class FightRecord:
    """打完的一队: 哪期、谁(模板角色、主C几链)、什么轴、带的增幅、从哪打到哪、得了多少分。"""
    season: str
    members: tuple
    start: Progress
    points: float
    end: Progress | None = None  # 下一队编队页读到的进度(最后一队没有)
    rover_form: object = None
    modes: dict = field(default_factory=dict)
    templates: tuple = ()
    kind: str = KIND_NORMAL
    chain: int = 0  # 当时主C几链(counted_chain)
    buff: str = ''
    total: float = 0.0
    time: float = 0.0
    fallen: bool = False  # 打完时有人倒着(不拿来比卡)

    @property
    def key(self):
        return profile_key(self.members, self.rover_form, self.templates)

    def to_dict(self):
        data = {
            'season': self.season, 'members': list(self.members), 'start': list(_progress_tuple(self.start)),
            'points': self.points, 'form': _form_name(self.rover_form), 'templates': list(self.templates),
            'kind': self.kind, 'chain': self.chain, 'buff': self.buff, 'total': self.total, 'time': self.time,
        }
        if self.fallen:
            data['fallen'] = True
        if self.modes:
            data['modes'] = dict(self.modes)
        if self.end is not None:
            data['end'] = list(_progress_tuple(self.end))
        return data

    @classmethod
    def from_dict(cls, data):
        end = data.get('end')
        return cls(season=str(data['season']), members=tuple(data['members']), start=Progress(*data['start']),
                   points=float(data['points']), end=Progress(*end) if end else None,
                   rover_form=_form_of(data.get('form', '')), modes=dict(data.get('modes') or {}),
                   templates=tuple(data.get('templates') or ()), kind=str(data.get('kind') or KIND_NORMAL),
                   chain=int(data.get('chain') or 0), buff=str(data.get('buff') or ''),
                   total=float(data.get('total') or 0), time=float(data.get('time') or 0),
                   fallen=bool(data.get('fallen')))


def _progress_tuple(progress):
    return progress.round, progress.index, round(float(progress.hp), 4)


def _enemy_dict(enemy):
    return {'name': enemy.name, 'resisted': [element.name for element in enemy.resisted], 'system': enemy.system,
            'chest': enemy.chest}


def _enemy_from(data):
    return Enemy(str(data['name']), tuple(Elements[name] for name in data.get('resisted', ())
                                          if name in Elements.__members__),
                 str(data.get('system') or ''), bool(data.get('chest')))


def _boosts_from(data):
    if not isinstance(data, dict):
        return None
    boosts = {}
    for name, value in data.items():
        try:
            final, team, kind, fatigue = value
            boosts[str(name)] = Boost(float(final), float(team), str(kind or ''), int(fatigue))
        except (TypeError, ValueError):
            continue
    return boosts


class MatrixStore:
    """这台机器上学到的: 每期的怪和分值、每队打出来的记录。存在 cache/endgame/matrix_learn.json。"""

    def __init__(self, seasons=(), records=(), path=None):
        self.path = Path(path) if path else LEARN_FILE
        self.seasons = {season.key: season for season in seasons}
        self.records = list(records)
        self._observed = None

    # ---- 存取 ----

    @classmethod
    def load(cls, path=None):
        path = Path(path) if path else LEARN_FILE
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, UnicodeDecodeError, ValueError):
            return cls(path=path)
        seasons, records = [], []
        for item in data.get('seasons', ()) if isinstance(data, dict) else ():
            try:
                season = Season(enemies=tuple(_enemy_from(enemy) for enemy in item['enemies']),
                                points={(int(round_), bool(chest)): float(value)
                                        for round_, chest, value in item.get('points', ())},
                                multipliers={int(round_): float(value)
                                             for round_, value in (item.get('multipliers') or {}).items()},
                                seen=str(item.get('seen') or ''),
                                boosts=_boosts_from(item.get('boosts')),
                                cards={str(title): str(text) for title, text in (item.get('cards') or {}).items()
                                       if title and text})
            except (KeyError, TypeError, ValueError):
                continue
            if season.enemies:
                seasons.append(season)
        for item in data.get('records', ()) if isinstance(data, dict) else ():
            try:
                records.append(FightRecord.from_dict(item))
            except (KeyError, TypeError, ValueError):
                continue
        return cls(seasons, records, path)

    def save(self, path=None):
        path = Path(path) if path else self.path
        data = {
            'version': 1,
            'seasons': [{
                'enemies': [_enemy_dict(enemy) for enemy in season.enemies],
                'points': [[round_, chest, round(value, 1)] for (round_, chest), value in sorted(season.points.items())],
                'multipliers': {str(round_): value for round_, value in sorted(season.multipliers.items())},
                'seen': season.seen,
                'boosts': None if season.boosts is None else {
                    name: [boost.final, boost.team, boost.team_kind, boost.fatigue]
                    for name, boost in sorted(season.boosts.items())},
                'cards': dict(season.cards),
            } for season in self.seasons.values()],
            'records': [record.to_dict() for record in self.records[-RECORD_LIMIT:]],
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(path.name + '.tmp')
        temp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
        os.replace(temp, path)

    # ---- 这期 ----

    def find_season(self, enemies):
        """读到的 5 只怪是存过的哪一期(名字 OCR 差一两个字也算, 5 只里对上 4 只就是); 没有 None。"""
        best, best_hits = None, 0
        for season in self.seasons.values():
            if len(season.enemies) != len(enemies):
                continue
            hits = sum(1 for old, new in zip(season.enemies, enemies) if same_name(old.name, new.name))
            if hits > best_hits:
                best, best_hits = season, hits
        return best if best is not None and best_hits >= max(1, len(enemies) - 1) else None

    def season_for(self, enemies, today=''):
        """这期(没存过就新建一期); 读到的抗性、推荐体系补进存的。"""
        enemies = tuple(enemies)
        season = self.find_season(enemies)
        if season is None:
            season = Season(enemies=enemies, seen=today or time.strftime('%Y-%m-%d'))
            self.seasons[season.key] = season
            return season
        merged = tuple(Enemy(old.name, new.resisted or old.resisted, new.system or old.system, old.chest or new.chest)
                       for old, new in zip(season.enemies, enemies))
        if merged != season.enemies:
            season.enemies = merged
            self._observed = None
        return season

    def note_multiplier(self, season, round_, multiplier):
        """记下编队页读到的这轮得分倍率。"""
        if round_ and multiplier and 0.5 <= multiplier <= 5 and season.multipliers.get(round_) != multiplier:
            season.multipliers[round_] = float(multiplier)
            self._observed = None

    def set_boosts(self, season, boosts):
        """记下这期的共鸣者强化 {类名: Boost}; 这期的记录按它重新折算。"""
        season.boosts = dict(boosts)
        self._observed = None

    def set_cards(self, season, texts):
        """记下这期增幅回路的说明 {卡名: 说明}(和存过的合并); 这期的记录按带的卡重新折算。返回有没有变。"""
        merged = dict(season.cards)
        merged.update({title: text for title, text in texts.items() if title and text})
        if merged == season.cards:
            return False
        season.cards = merged
        self._observed = None
        return True

    # ---- 记录 ----

    def add(self, record):
        """记一队; 有结束进度的话重解这期的分值。"""
        self.records.append(record)
        self.records = self.records[-RECORD_LIMIT:]
        season = self.seasons.get(record.season)
        if season is not None and record.end is not None:
            self.solve_points(season)
        self._observed = None

    def solve_points(self, season):
        """这期每只怪满血值多少分: 每条有起止进度的记录是一个方程(得分 - 打死宝箱的奖励 = Σ 打掉的血 x 满血分),
        带一点默认值当先验, 逐个变量轮流解(岭回归的坐标下降)。只写记录里打到过的轮。"""
        count = len(season.enemies)
        equations = []
        for record in self.records:
            if record.season != season.key or record.end is None:
                continue
            path = walk(record.start, record.end, count)
            if not path:
                continue
            coefficients, bonus = {}, 0.0
            for round_, index, before, after in path:
                chest = season.enemies[index].chest
                coefficients[(round_, chest)] = coefficients.get((round_, chest), 0.0) + max(0.0, before - after)
                if chest and after <= 0:
                    bonus += CHEST_BONUS
            coefficients = {key: value for key, value in coefficients.items() if value > 1e-4}
            if coefficients:
                equations.append((coefficients, record.points - bonus))
        if not equations:
            return
        unknowns = sorted({key for coefficients, _value in equations for key in coefficients})
        prior = {key: season.points.get(key) or default_points(*key) for key in unknowns}
        values = dict(prior)
        for _ in range(SOLVE_ROUNDS):
            for key in unknowns:
                top = POINTS_PRIOR * prior[key]
                bottom = POINTS_PRIOR
                for coefficients, value in equations:
                    weight = coefficients.get(key)
                    if not weight:
                        continue
                    rest = value - sum(c * values[other] for other, c in coefficients.items() if other != key)
                    top += weight * rest
                    bottom += weight * weight
                values[key] = max(prior[key] * 0.2, top / bottom)
        season.points.update(values)

    def observed(self, now=None):
        """每条记录倒推出来的实力: [(记录, 实力, 当时的先验, 权重)]; 结果缓存, 记录、分值变了重算。"""
        if self._observed is not None:
            return self._observed
        now = time.time() if now is None else now
        out = []
        for record in self.records:
            season = self.seasons.get(record.season)
            if season is None or record.points <= 0:
                continue
            profile = TeamProfile(record.key, record.members, record.rover_form,
                                  team_element(record.members, record.rover_form),
                                  team_systems(record.members, record.rover_form, record.modes))
            # 当期的共鸣者强化、带的增幅回路折掉: 学的是不带强化、不带卡的实力
            lead = _recorded_lead(record)
            strength = infer_strength(record.points, profile, record.start, season) / boost_factor(
                record.members, season.boosts, record.rover_form, _ChainRoster(lead, record.chain))
            strength /= recorded_card_gain(record, season, lead)
            age = max(0.0, (now - record.time) / 86400) if record.time else 0.0
            out.append((record, strength, _recorded_prior(record), 0.5 ** (age / HALF_LIFE_DAYS)))
        self._observed = out
        return out

    def card_corrections(self, key):
        """这队带每张卡打出来比估的强多少 {卡名: 倍数}: 同一队带不同卡打的记录(都折掉了估的卡收益)互相比,
        比这队平均强的卡往上修; 只带过一种卡的没法比(空)。有人倒着打完的、不知道卡说明的记录不算。"""
        rows = []
        for record, strength, _prior, weight in self.observed():
            season = self.seasons.get(record.season)
            if record.key != key or strength <= 0 or record.fallen or season is None or record.buff not in season.cards:
                continue
            rows.append((record.buff, math.log(strength), weight))
        titles = {title for title, _value, _weight in rows}
        if len(titles) < 2:
            return {}
        total = sum(weight for _title, _value, weight in rows)
        mean = sum(weight * value for _title, value, weight in rows) / total
        out = {}
        for title in titles:
            mine = [(value, weight) for name, value, weight in rows if name == title]
            weight_sum = sum(weight for _value, weight in mine)
            out[title] = math.exp(sum(weight * (value - mean) for value, weight in mine) / (weight_sum + CARD_SHRINK))
        return out

    def card_ranking(self, members, rover_form=None, modes=None, cards=(), roster=None, templates=()):
        """这队带这期每张卡的增伤倍数(含学到的修正) [(卡名, 倍数)], 从高到低; 没有卡的说明 []。"""
        cards = list(cards or ())
        if not cards:
            return []
        members = tuple(members)
        team = team_damage(members, rover_form, modes, lead_of(members, roster, rover_form))
        return rank_cards(cards, team, self.card_corrections(profile_key(members, rover_form, templates)))

    def card_choice(self, members, rover_form=None, modes=None, cards=(), card=None, roster=None, templates=()):
        """这队带卡的增伤倍数 -> (卡名, 倍数): card 给了(这期有这张)就算这张, 不然取最好的那张;
        没有卡的说明 ('', DEFAULT_CARD_GAIN)。"""
        ranking = self.card_ranking(members, rover_form, modes, cards, roster, templates)
        if not ranking:
            return '', DEFAULT_CARD_GAIN
        return next((pair for pair in ranking if card and pair[0] == card), ranking[0])

    def adjustment(self, lead):
        """先验要乘的修正: 全部记录整体比先验强弱多少, 再加上同一个主C的队比整体强弱多少(都往「不偏」收)。"""
        observed = [(strength / prior, weight, _recorded_lead(record))
                    for record, strength, prior, weight in self.observed() if strength > 0 and prior > 0]
        if not observed:
            return 1.0
        total = sum(weight for _ratio, weight, _lead in observed)
        shift = sum(weight * math.log(ratio) for ratio, weight, _lead in observed) / (total + GLOBAL_SHRINK)
        same = [(ratio, weight) for ratio, weight, name in observed if lead is not None and name == lead]
        if same:
            weight_sum = sum(weight for _ratio, weight in same)
            shift += sum(weight * (math.log(ratio) - shift) for ratio, weight in same) / (weight_sum + LEAD_SHRINK)
        return math.exp(shift)

    def profile(self, members, roster=None, rover_form=None, modes=None, kind=KIND_NORMAL, templates=(),
                candidate=None, boosts=None, cards=None, card=None):
        """一支队排先后用的样子: 先验(按记录修正) + 这队自己的记录(按命座变化换算), 再乘这期的共鸣者强化(boosts)
        和要带的增幅回路(cards = 这期的卡 [Card], card = 带哪张; 没给带哪张按最好的那张; 没有卡的说明按 DEFAULT_CARD_GAIN)。"""
        members = tuple(members)
        templates = tuple(name for name in templates or () if name in members)
        key = profile_key(members, rover_form, templates)
        lead = lead_of(members, roster, rover_form)
        prior = prior_strength(members, roster, rover_form, kind, templates)
        base = prior * self.adjustment(lead)
        chain_now = counted_chain(lead, roster, rover_form) if lead is not None and roster is not None else None

        def scaled(strength, record):  # 打的时候和现在命座不一样: 按命座换算(不知道现在几链就不换算)
            return strength if chain_now is None else strength * chain_factor(chain_now) / chain_factor(record.chain)

        own = [(scaled(strength, record), weight)
               for record, strength, _prior, weight in self.observed() if record.key == key and strength > 0]
        if own:
            total = PRIOR_WEIGHT + sum(weight for _strength, weight in own)
            strength = (base * PRIOR_WEIGHT + sum(value * weight for value, weight in own)) / total
        else:
            strength = base
        strength *= boost_factor(members, boosts, rover_form, roster)
        strength *= self.card_choice(members, rover_form, modes, cards, card, roster, templates)[1]
        return TeamProfile(key, members, rover_form, team_element(members, rover_form),
                           team_systems(members, rover_form, modes), strength, prior, len(own), candidate)


class _ChainRoster:
    """只知道主C几链时给 prior_strength 用的角色库。"""

    def __init__(self, lead, chain):
        self.lead, self.value = lead, chain

    def chain(self, name, _form=None):
        return self.value if name == self.lead else 0


def _recorded_lead(record):
    return lead_of(record.members, None, record.rover_form)


def recorded_card_gain(record, season, lead=None):
    """这条记录带的卡当时估的增伤倍数(不含学到的修正); 不知道卡的说明 DEFAULT_CARD_GAIN。"""
    text = season.cards.get(record.buff) if record.buff else None
    if not text:
        return DEFAULT_CARD_GAIN
    team = team_damage(record.members, record.rover_form, record.modes, lead)
    return card_gain(parse_card(record.buff, text), team)


def _recorded_prior(record):
    lead = _recorded_lead(record)
    return prior_strength(record.members, _ChainRoster(lead, record.chain), record.rover_form, record.kind,
                          record.templates)


# ---------------- 打本时用 ----------------

@dataclass
class MatrixState:
    """自动矩阵这一队开打前读到的: 这期的怪、现在打到哪; 挑队时拿来排先后。
    templates(类名们) -> 这队里从模板角色选的人(MatrixTask.templates_for); resist = 管不管怪的抗性。"""
    season: Season
    progress: Progress
    store: MatrixStore
    resist: bool = True
    templates: object = None


def order_candidates(candidates, state, roster=None):
    """按模型排这几队(planner.Candidate)的出场顺序 -> (排好的 Candidate 列表, 说明)。"""
    profiles = []
    for candidate in candidates:
        entry = candidate.entry
        members = tuple(candidate.order or entry.members)
        templates = tuple(state.templates(members)) if state.templates is not None else ()
        profiles.append(state.store.profile(members, roster, entry.rover_form, entry.char_modes, entry.kind, templates,
                                            candidate, state.season.boosts, state.season.card_list()))
    order, total, rule_total = plan_order(profiles, state.progress, state.season, state.resist)
    plan = forecast(order, state.progress, state.season, state.resist)
    first, result = plan[0]
    note = (f'现在{state.season.label(state.progress)}; 先上{first.label}'
            f'(估 +{result.points:.0f} 分, 打到{state.season.label(result.end)})')
    later = ' → '.join(profile.label for profile, _result in plan[1:4])
    if later:
        note += f'; 之后 {later}' + (' …' if len(plan) > 4 else '')
    note += f'; 剩下 {len(plan)} 队估共 {total:.0f} 分'
    if total > rule_total + 0.5:
        note += f'(按怪的抗性、体系换过顺序, 比从弱到强多 {total - rule_total:.0f})'
    return [profile.candidate for profile in order], (note,)
