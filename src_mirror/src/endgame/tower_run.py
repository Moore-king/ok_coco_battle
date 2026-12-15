"""自动深塔的纯逻辑: 看左上角标题认在哪一页、配队 -> 要打的层、结算界面的字 -> 结果。
游戏操作在 src/task/TowerTask.py; 这里不碰游戏, 能单测。

页面标题(12-08 实机, 左上角):
  选塔页「逆境深塔」(左下「离开深境区」), 层列表「深境区 · 深境之塔」, 编队页「深境之塔 · 第3层」,
  索拉指南的周期挑战页「周期挑战」。OCR 有时吞掉中间的点, 有时读成「.」「-」, 正则都放宽。

每层的「深境干扰」(12-14 实机, 层列表点一层看右边; 深境之塔 1~2 层、3~4 层各一样): 哪些属性抗性降低、提升,
哪种伤害提升, 有的写「处于异常效应状态或谐度·偏移时移除」这种体系。开打前读一遍存起来(换期作废), 配队时
每层按它给队伍加减分(planner.plan_tower)。
"""
import datetime
import json
import re
from dataclasses import dataclass
from pathlib import Path

from ok import Logger

from coco_src.endgame.axis_catalog import MODE_TOWER
from coco_src.endgame.characters import ELEMENT_ZH, team_zh
from coco_src.endgame.planner import (
    TOWER_LABELS, TOWER_LEFT, TOWER_MIDDLE, TOWER_ORDER, TOWER_RIGHT, CopiedRow, EmptySlot, TeamPick, slot_id,
)

logger = Logger.get_logger(__name__)

PAGE_WORLD = 'world'  # 大世界(有队伍 HUD)
PAGE_PERIODIC = 'periodic'  # 索拉指南 · 周期挑战
PAGE_SELECT = 'select'  # 深境区选塔页
PAGE_FLOORS = 'floors'  # 某座塔的层列表
PAGE_FORMATION = 'formation'  # 某层的编队页
PAGE_OTHER_ZONE = 'other_zone'  # 稳定区/实验区/超载区的层列表或编队页: 不在这里打
PAGE_UNKNOWN = 'unknown'

TOWER_BY_WORD = {'残响': TOWER_LEFT, '深境': TOWER_MIDDLE, '回音': TOWER_RIGHT}
FLOOR_DIGITS = {'1': 1, '2': 2, '3': 3, '4': 4, '一': 1, '二': 2, '三': 3, '四': 4}
DEEP_ZONE = '深境区'
_SEP = r'[\s·・.\-—_:：•]*'
FORMATION_RE = re.compile(rf'(残响|深境|回音)之塔{_SEP}第{_SEP}([1-4一二三四]){_SEP}层')
FLOORS_RE = re.compile(rf'(深境区|稳定区|实验区|超载区){_SEP}(残响|深境|回音)之塔')
SELECT_RE = re.compile(r'逆境深塔')
PERIODIC_RE = re.compile(r'周期挑战')
LEAVE_ZONE_RE = re.compile(r'离开深境区')

RESULT_SUCCESS = 'success'
RESULT_FAILED = 'failed'
RESULT_SUCCESS_RE = re.compile(r'挑战成功|挑戰成功|通关|通關')
RESULT_FAILED_RE = re.compile(r'挑战失败|挑戰失敗|时间耗尽|時間耗盡|挑战结束|挑戰結束')


@dataclass(frozen=True)
class Page:
    kind: str
    tower: str = ''
    floor: int = 0
    zone: str = ''


def parse_title(text, extra=''):
    """左上角标题(OCR 出来拼成一串) -> Page。extra: 页面别处读到的字(选塔页左下「离开深境区」)。"""
    text = (text or '').replace(' ', '')
    if match := FORMATION_RE.search(text):
        # 编队页标题里没有区名; 从深境区的层列表点进来的才会到这里, 区名交给调用的人判断
        return Page(PAGE_FORMATION, TOWER_BY_WORD[match[1]], FLOOR_DIGITS[match[2]])
    if match := FLOORS_RE.search(text):
        tower = TOWER_BY_WORD[match[2]]
        if match[1] != DEEP_ZONE:
            return Page(PAGE_OTHER_ZONE, tower, zone=match[1])
        return Page(PAGE_FLOORS, tower, zone=match[1])
    if SELECT_RE.search(text) or LEAVE_ZONE_RE.search(extra or ''):
        return Page(PAGE_SELECT)
    if PERIODIC_RE.search(text):
        return Page(PAGE_PERIODIC)
    return Page(PAGE_UNKNOWN)


def read_result(text):
    """结算界面中间那块的字 -> RESULT_SUCCESS / RESULT_FAILED / None(还没出结果)。"""
    text = (text or '').replace(' ', '')
    if RESULT_FAILED_RE.search(text):
        return RESULT_FAILED
    if RESULT_SUCCESS_RE.search(text):
        return RESULT_SUCCESS
    return None


@dataclass
class FloorJob:
    tower: str
    floor: int
    pick: TeamPick

    @property
    def order(self):
        """一二三号位的类名。"""
        return tuple(self.pick.order or self.pick.entry.members)

    @property
    def label(self):
        return f'{TOWER_LABELS.get(self.tower, self.tower)} {self.floor} 层'

    @property
    def team_label(self):
        return team_zh(self.order, self.pick.entry.rover_form, self.pick.entry.char_modes)


def floor_jobs(plan, towers=TOWER_ORDER):
    """深塔配队 -> 要打的层(按 残响 1~4、回音 1~4、深境 1~4)和提示(没排上队的层)。复写的层不用打, 不出现。"""
    jobs, notes = [], []
    for row in plan.rows:
        key = getattr(row, 'key', ())
        if len(key) != 3 or key[0] != MODE_TOWER or isinstance(row, CopiedRow):
            continue
        tower, floor = key[1], key[2]
        if tower not in towers:
            continue
        if isinstance(row, EmptySlot):
            notes.append(f'{TOWER_LABELS.get(tower, tower)} {floor} 层没排上队({row.reason}), 跳过')
        elif isinstance(row, TeamPick):
            jobs.append(FloorJob(tower, floor, row))
    jobs.sort(key=lambda job: (towers.index(job.tower), job.floor))
    return jobs, notes


def towers_in(jobs):
    """要进的塔, 按打的顺序, 不重复。"""
    seen = []
    for job in jobs:
        if job.tower not in seen:
            seen.append(job.tower)
    return seen


# ---------------- 每层的深境干扰 ----------------

EFFECT_FILE = Path('cache') / 'endgame' / 'tower_floors.json'
ELEMENT_BY_ZH = {zh: element for element, zh in ELEMENT_ZH.items()}
_ELEMENTS = '|'.join(ELEMENT_BY_ZH)
RES_CHANGE_RE = re.compile(rf'((?:(?:{_ELEMENTS})抗性[和与及、,，]?)+)(降低|提升|减少|增加)')
DAMAGE_UP_RE = re.compile(rf'({_ELEMENTS})伤害(?:加成)?(?:最终)?(?:提升|增加)')
ELEMENT_WORD_RE = re.compile(_ELEMENTS)
# 说明里提到这些字就算偏向这个体系(体系名和自动矩阵一样, 见 matrix_model)
EFFECT_SYSTEMS = (
    ('异常效应', ('异常', '霜渐', '风蚀', '光噪', '虚湮', '焚灼', '电磁')),
    ('谐度破坏', ('谐度', '偏移', '震谐')),
    ('同奏', ('同奏',)),
    ('声骸技能', ('声骸',)),
)
EFFECT_END_RE = re.compile(r'挑战目标|挑戰目標|挑战对象')
RESET_RE = re.compile(r'(\d{1,2})\s*天\s*(\d{1,2})\s*小?时')
_SIMPLIFIED = str.maketrans('異諧壞聲應體擊協傷強擴張點熱導電氣動滅飛達無陣礎響輪', '异谐坏声应体击协伤强扩张点热导电气动灭飞达无阵础响轮')


@dataclass(frozen=True)
class FloorEffect:
    """一层的深境干扰: favored = 抗性降低、伤害提升的属性; disfavored = 抗性提升的属性; systems = 偏向的体系。"""
    favored: tuple = ()
    disfavored: tuple = ()
    systems: tuple = ()

    def describe(self):
        parts = []
        if self.favored:
            parts.append('利' + '、'.join(ELEMENT_ZH.get(element, str(element)) for element in self.favored))
        if self.disfavored:
            parts.append('抗' + '、'.join(ELEMENT_ZH.get(element, str(element)) for element in self.disfavored))
        if self.systems:
            parts.append('、'.join(self.systems))
        return ' '.join(parts) or '没有属性、体系偏向'


def _unique(items):
    return tuple(dict.fromkeys(items))


def parse_floor_effect(text):
    """层列表右边「深境干扰」那块的字(到「挑战目标」为止) -> FloorEffect。"""
    text = str(text or '').translate(_SIMPLIFIED).replace(' ', '')
    text = EFFECT_END_RE.split(text, 1)[0]
    favored, disfavored = [], []
    for match in RES_CHANGE_RE.finditer(text):
        elements = [ELEMENT_BY_ZH[word] for word in ELEMENT_WORD_RE.findall(match[1])]
        (favored if match[2] in ('降低', '减少') else disfavored).extend(elements)
    favored += [ELEMENT_BY_ZH[word] for word in DAMAGE_UP_RE.findall(text)]
    systems = [system for system, words in EFFECT_SYSTEMS if any(word in text for word in words)]
    favored = _unique(element for element in favored if element not in disfavored)
    return FloorEffect(favored, _unique(disfavored), tuple(systems))


def parse_reset(text):
    """选塔页左上「距周期重置 21天0小时」-> timedelta; 读不出 None。"""
    match = RESET_RE.search(str(text or '').replace(' ', ''))
    return datetime.timedelta(days=int(match[1]), hours=int(match[2])) if match else None


def effect_slot(tower, floor):
    return slot_id((MODE_TOWER, tower, floor))


def save_effects(effects, refresh=None, path=None, now=None):
    """存读到的每层深境干扰 {effect_slot: FloorEffect}; refresh = 离周期重置还有多久(到时作废)。"""
    now = now or datetime.datetime.now()
    data = {
        'slots': {slot: {'favored': [element.name for element in effect.favored],
                         'disfavored': [element.name for element in effect.disfavored],
                         'systems': list(effect.systems)}
                  for slot, effect in effects.items()},
        'expires': (now + refresh).isoformat(timespec='minutes') if refresh is not None else None,
    }
    path = Path(path or EFFECT_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
    temp.replace(path)


def load_effects(path=None, now=None):
    """{effect_slot: FloorEffect}: 读过、还没到周期重置的; 不然 {}。"""
    from coco_src.char.BaseChar import Elements
    try:
        raw = json.loads(Path(path or EFFECT_FILE).read_text(encoding='utf-8'))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        logger.warning(f'endgame: read tower effects failed: {e}')
        return {}
    if not isinstance(raw, dict):
        return {}
    expires = raw.get('expires')
    try:
        if not expires or (now or datetime.datetime.now()) >= datetime.datetime.fromisoformat(expires):
            return {}
    except (TypeError, ValueError):
        return {}

    def elements(names):
        return tuple(Elements[name] for name in names or () if isinstance(name, str) and name in Elements.__members__)

    effects = {}
    for slot, item in (raw.get('slots') or {}).items():
        if isinstance(slot, str) and isinstance(item, dict):
            effects[slot] = FloorEffect(elements(item.get('favored')), elements(item.get('disfavored')),
                                        tuple(str(system) for system in item.get('systems') or ()))
    return effects
