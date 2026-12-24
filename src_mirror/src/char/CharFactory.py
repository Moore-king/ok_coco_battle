import time

from coco_src.Labels import Labels
from coco_src.char.Aemeath import Aemeath
from coco_src.char.Aalto import Aalto
from coco_src.char.Anna import Anna
from coco_src.char.Augusta import Augusta
from coco_src.char.Baizhi import Baizhi
from coco_src.char.BaseChar import BaseChar, CharType, Elements, get_default_buff_time
from coco_src.char.Brant import Brant
from coco_src.char.Calcharo import Calcharo
from coco_src.char.Camellya import Camellya
from coco_src.char.Cantarella import Cantarella
from coco_src.char.Carlotta import Carlotta
from coco_src.char.Cartethyia import Cartethyia
from coco_src.char.Changli import Changli
from coco_src.char.Chisa import Chisa
from coco_src.char.Chixia import Chixia
from coco_src.char.Ciaccona import Ciaccona
from coco_src.char.Danjin import Danjin
from coco_src.char.Denia import Denia
from coco_src.char.Douling import Douling
from coco_src.char.Encore import Encore
from coco_src.char.Galbrena import Galbrena
from coco_src.char.Rover import Rover
from coco_src.char.Hiyuki import Hiyuki
from coco_src.char.Hsin import Hsin
from coco_src.char.Iuno import Iuno
from coco_src.char.Jianxin import Jianxin
from coco_src.char.Jinhsi import Jinhsi
from coco_src.char.JingRan import JingRan
from coco_src.char.Jiyan import Jiyan
from coco_src.char.Lily import Lily
from coco_src.char.Lingyang import Lingyang
from coco_src.char.Linnai import Linnai
from coco_src.char.Lucilla import Lucilla
from coco_src.char.Lucy import Lucy
from coco_src.char.Lumi import Lumi
from coco_src.char.Luhesi import Luhesi
from coco_src.char.Lupa import Lupa
from coco_src.char.Mortefi import Mortefi
from coco_src.char.Mornye import Mornye
from coco_src.char.Phoebe import Phoebe
from coco_src.char.Phrolova import Phrolova
from coco_src.char.Qingxiao import Qingxiao
from coco_src.char.Qiuyuan import Qiuyuan
from coco_src.char.Rebecca import Rebecca
from coco_src.char.Roccia import Roccia
from coco_src.char.Sanhua import Sanhua
from coco_src.char.ShoreKeeper import ShoreKeeper
from coco_src.char.Suisui import Suisui
from coco_src.char.Suoming import Suoming
from coco_src.char.Taoqi import Taoqi
from coco_src.char.Verina import Verina
from coco_src.char.Xiangliyao import Xiangliyao
from coco_src.char.Xigelika import Xigelika
from coco_src.char.Yinlin import Yinlin
from coco_src.char.Yangyang import Yangyang
from coco_src.char.YangYangSp import YangYangSp
from coco_src.char.Youhu import Youhu
from coco_src.char.Yuanwu import Yuanwu
from coco_src.char.Zani import Zani
from coco_src.char.Zhezhi import Zhezhi
from coco_src.char.CustomCharLoader import get_team_key, load_team_char_class, normalize_team

_char_dict_raw = {
    Labels.char_aalto: {'cls': Aalto, 'char_type': CharType.SUB_DPS,
                             'ring_index': Elements.WIND},
    Labels.char_yangyang: {'cls': Yangyang, 'char_type': CharType.SUB_DPS, 'ring_index': Elements.WIND},
    Labels.yangyang_sp: {'cls': YangYangSp, 'char_type': CharType.MAIN_DPS,
                         'ring_index': Elements.HAVOC},
    Labels.char_yinlin: {'cls': Yinlin, 'char_type': CharType.SUB_DPS,
                         'ring_index': Elements.ELECTRIC},
    Labels.char_verina: {'cls': Verina, 'char_type': CharType.HEALER,
                         'ring_index': Elements.SPECTRO},
    Labels.char_shorekeeper: {'cls': ShoreKeeper, 'char_type': CharType.HEALER,
                              'ring_index': Elements.SPECTRO},
    Labels.char_suisui: {'cls': Suisui, 'char_type': CharType.HEALER},
    Labels.char_taoqi: {'cls': Taoqi, 'char_type': CharType.HEALER,
                        'ring_index': Elements.HAVOC},
    (Labels.char_rover, Labels.char_rover_male): {'cls': Rover, 'char_type': CharType.MAIN_DPS},
    Labels.char_encore: {'cls': Encore, 'char_type': CharType.MAIN_DPS,
                         'ring_index': Elements.FIRE},
    Labels.char_jianxin: {'cls': Jianxin, 'char_type': CharType.HEALER,
                          'ring_index': Elements.WIND},
    (Labels.char_sanhua, Labels.char_sanhua2): {'cls': Sanhua, 'char_type': CharType.SUB_DPS,
                                                'ring_index': Elements.ICE},
    (Labels.char_jinhsi, Labels.char_jinhsi2): {'cls': Jinhsi, 'char_type': CharType.MAIN_DPS,
                                                'ring_index': Elements.SPECTRO},
    Labels.char_yuanwu: {'cls': Yuanwu, 'char_type': CharType.SUB_DPS,
                         'ring_index': Elements.ELECTRIC},
    (Labels.chang_changli, Labels.char_changli2): {'cls': Changli, 'char_type': CharType.MAIN_DPS,
                                                   'ring_index': Elements.FIRE},
    Labels.char_chixia: {'cls': Chixia, 'char_type': CharType.MAIN_DPS,
                         'ring_index': Elements.FIRE},
    Labels.char_danjin: {'cls': Danjin, 'char_type': CharType.SUB_DPS,
                         'ring_index': Elements.HAVOC},
    Labels.char_baizhi: {'cls': Baizhi, 'char_type': CharType.HEALER,
                         'ring_index': Elements.ICE},
    Labels.char_calcharo: {'cls': Calcharo, 'char_type': CharType.MAIN_DPS,
                           'ring_index': Elements.ELECTRIC},
    Labels.char_jiyan: {'cls': Jiyan, 'char_type': CharType.MAIN_DPS,
                        'ring_index': Elements.WIND},
    Labels.char_lingyang: {'cls': Lingyang, 'char_type': CharType.MAIN_DPS,
                                'ring_index': Elements.ICE},
    Labels.char_mortefi: {'cls': Mortefi, 'char_type': CharType.SUB_DPS,
                          'ring_index': Elements.FIRE},
    Labels.char_zhezhi: {'cls': Zhezhi, 'char_type': CharType.SUB_DPS,
                         'ring_index': Elements.ICE},
    Labels.char_xiangliyao: {'cls': Xiangliyao, 'char_type': CharType.MAIN_DPS,
                             'ring_index': Elements.ELECTRIC},
    Labels.char_camellya: {'cls': Camellya, 'char_type': CharType.MAIN_DPS,
                           'ring_index': Elements.HAVOC},
    Labels.char_youhu: {'cls': Youhu, 'char_type': CharType.HEALER,
                        'ring_index': Elements.ICE},
    (Labels.char_carlotta, Labels.char_carlotta2): {'cls': Carlotta, 'char_type': CharType.MAIN_DPS,
                                                    'ring_index': Elements.ICE},
    Labels.char_roccia: {'cls': Roccia, 'char_type': CharType.SUB_DPS, 'ring_index': Elements.HAVOC},
    Labels.char_phoebe: {'cls': Phoebe, 'char_type': CharType.SUB_DPS, 'ring_index': Elements.SPECTRO},
    Labels.char_brant: {'cls': Brant, 'char_type': CharType.HEALER, 'ring_index': Elements.FIRE},
    Labels.char_cantarella: {'cls': Cantarella, 'char_type': CharType.HEALER, 'ring_index': Elements.HAVOC},
    (Labels.char_zani, Labels.char_zani2): {'cls': Zani, 'char_type': CharType.MAIN_DPS,
                                            'ring_index': Elements.SPECTRO},
    Labels.char_ciaccona: {'cls': Ciaccona, 'char_type': CharType.SUB_DPS, 'ring_index': Elements.WIND},
    Labels.char_cartethyia: {'cls': Cartethyia, 'char_type': CharType.MAIN_DPS, 'ring_index': Elements.WIND},
    Labels.char_lupa: {'cls': Lupa, 'char_type': CharType.SUB_DPS, 'ring_index': Elements.FIRE},
    Labels.char_phrolova: {'cls': Phrolova, 'char_type': CharType.MAIN_DPS, 'ring_index': Elements.HAVOC},
    Labels.Augusta: {'cls': Augusta, 'char_type': CharType.MAIN_DPS, 'ring_index': Elements.ELECTRIC},
    Labels.char_iuno: {'cls': Iuno, 'char_type': CharType.SUB_DPS,
                       'ring_index': Elements.WIND},
    Labels.char_galbrena: {'cls': Galbrena, 'char_type': CharType.MAIN_DPS, 'ring_index': Elements.FIRE},
    Labels.char_chouyuan: {'cls': Qiuyuan, 'char_type': CharType.SUB_DPS, 'ring_index': Elements.WIND},
    (Labels.char_chisa, Labels.char_chisa2): {'cls': Chisa, 'char_type': CharType.HEALER, 'buff_time': 20,
                                              'ring_index': Elements.HAVOC},
    Labels.char_denia: {'cls': Denia, 'char_type': CharType.SUB_DPS, 'buff_time': 14, 'ring_index': Elements.FIRE},
    Labels.char_douling: {'cls': Douling, 'char_type': CharType.HEALER, 'ring_index': Elements.ELECTRIC},
    (Labels.char_linnai, Labels.char_linnai2): {'cls': Linnai, 'char_type': CharType.SUB_DPS,
                                                'ring_index': Elements.SPECTRO},
    (Labels.char_moning, Labels.char_moning_new): {'cls': Mornye, 'char_type': CharType.HEALER,
                                                   'ring_index': Elements.FIRE},
    Labels.char_aemeath: {'cls': Aemeath, 'char_type': CharType.MAIN_DPS, 'ring_index': Elements.FIRE},
    Labels.char_xigelika: {'cls': Xigelika, 'char_type': CharType.MAIN_DPS, 'ring_index': Elements.WIND},
    Labels.char_luhesi: {'cls': Luhesi, 'char_type': CharType.MAIN_DPS, 'ring_index': Elements.SPECTRO},
    (Labels.char_hiyuki, Labels.char_hiyuki2): {'cls': Hiyuki, 'char_type': CharType.MAIN_DPS,
                                             'ring_index': Elements.ICE},
    Labels.char_lucilla: {'cls': Lucilla, 'char_type': CharType.SUB_DPS, 'ring_index': Elements.ICE,
                          'target_box_short_combat_check': True},
    Labels.char_lucy: {'cls': Lucy, 'char_type': CharType.MAIN_DPS, 'ring_index': Elements.SPECTRO},
    Labels.char_lumi: {'cls': Lumi, 'char_type': CharType.SUB_DPS, 'ring_index': Elements.ELECTRIC},
    Labels.char_rebecca: {'cls': Rebecca, 'char_type': CharType.SUB_DPS, 'ring_index': Elements.ELECTRIC},
    Labels.char_qingxiao: {'cls': Qingxiao, 'char_type': CharType.MAIN_DPS, 'ring_index': Elements.WIND},
    Labels.char_jingran: {'cls': JingRan, 'char_type': CharType.MAIN_DPS, 'ring_index': Elements.FIRE},
    Labels.char_hsin: {'cls': Hsin, 'char_type': CharType.MAIN_DPS, 'ring_index': Elements.ELECTRIC},
    Labels.char_suoming: {'cls': Suoming, 'char_type': CharType.SUB_DPS, 'buff_time': 8,
                         'ring_index': Elements.ELECTRIC},
    Labels.char_lily: {'cls': Lily, 'char_type': CharType.HEALER, 'buff_time': 30,
                      'ring_index': Elements.SPECTRO},
    Labels.char_anna: {'cls': Anna, 'char_type': CharType.SUB_DPS, 'ring_index': Elements.FIRE},
}

char_dict = {}
for keys, value in _char_dict_raw.items():
    value = dict(value)
    value.setdefault('buff_time', get_default_buff_time(value.get('char_type', CharType.MAIN_DPS)))
    template_names = keys if isinstance(keys, tuple) else (keys,)
    value['canonical_name'] = template_names[0]
    value['template_names'] = template_names
    for key in template_names:
        char_dict[key] = value

char_names = char_dict.keys()


def _get_char_type(task, info):
    return info.get('char_type', CharType.MAIN_DPS)


def _get_buff_time(task, info):
    char_type = _get_char_type(task, info)
    return info.get('buff_time', get_default_buff_time(char_type))


def _apply_char_config(task, char, info):
    if char and info:
        char.char_name = info['canonical_name']
        char.set_char_type(_get_char_type(task, info))
        char.set_buff_time(_get_buff_time(task, info))
        char.target_box_short_combat_check = info.get('target_box_short_combat_check', False)
    return char


def _find_registered_char(task, box, info, threshold=0.6):
    template_names = info['template_names']
    if len(template_names) == 1:
        return task.find_one(template_names[0], box=box, threshold=threshold)
    return task.find_best_match_in_box(box, template_names, threshold=threshold)


# 刚被切下场的人, 头像蒙大约 1 秒的灰、压着换人冷却的数字, 自己的模板认不出, 会被认成别人: 长离、莉莉 -> 忌炎,
# 0.60~0.74 分(12-20、12-21 实机; 59 个头像模拟灰层最高 0.754)。真换了人的头像多在 0.9 以上, 最低的坎特蕾拉 0.80。
DOUBT_SCORE = 0.78  # 新认出来的人不到这个分, 又比原来的低: 先留着原来的人
DOUBT_SECONDS = 1.5  # 一直是同一个人超过这么久才换(比灰的那 1 秒长)
DOUBT_GAP = 1.0  # 隔这么久没看, 重新算


def _keep_old_char(old_char, match):
    """这格原来是 old_char, 这一帧最像的是 match: 该不该先留着原来的人。"""
    if not old_char or old_char.char_name not in char_names:
        return False
    doubt, old_char.slot_doubt = getattr(old_char, 'slot_doubt', None), None
    if match.confidence >= DOUBT_SCORE or match.confidence >= old_char.confidence:
        return False
    name = char_dict[match.name]['canonical_name']
    if name == old_char.char_name:  # 还是他, 只是看不清: 留着原来的高分
        return True
    now = time.monotonic()
    if doubt is None or doubt[0] != name or now - doubt[2] > DOUBT_GAP:
        doubt = (name, now, now)
    if now - doubt[1] > DOUBT_SECONDS:
        return False
    old_char.slot_doubt = (name, doubt[1], now)
    return True


def get_char_by_pos(task, box, index, old_char):
    highest_confidence = 0
    info = None
    name = "unknown"
    char = None
    if old_char and old_char.confidence > 0.92 and old_char.char_name in char_names:
        info = char_dict.get(old_char.char_name)
        char = _find_registered_char(task, box, info, threshold=0.85)
        if char:
            old_char.slot_doubt = None
            cls = info.get('cls')
            if not isinstance(old_char, cls):
                return _apply_char_config(task, cls(task, index, char_name=info['canonical_name'],
                                                    confidence=char.confidence,
                                                    ring_index=info.get('ring_index', -1),
                                                    char_type=_get_char_type(task, info),
                                                    buff_time=_get_buff_time(task, info)), info)
            _apply_char_config(task, old_char, info)
            return old_char
    if not char:
        char = task.find_best_match_in_box(box, char_names, threshold=0.6)
        if char:
            if _keep_old_char(old_char, char):
                return old_char
            info = char_dict.get(char.name)
            name = char.name
            cls = info.get('cls')
            return _apply_char_config(task, cls(task, index, char_name=info['canonical_name'],
                                                confidence=char.confidence,
                                                ring_index=info.get('ring_index', -1),
                                                char_type=_get_char_type(task, info),
                                                buff_time=_get_buff_time(task, info)), info)
    task.log_info(task.tr('could not find char {index} {info} {highest_confidence}').format(index=index, info=info, highest_confidence=highest_confidence))
    if old_char:
        return old_char
    if task.debug:
        task.screenshot(f'could not find char {index}')
    return BaseChar(task, index, char_name=name)


def apply_team_char_classes(task, chars):
    """Apply custom code only after the complete three-character team is known."""
    if len(chars) != 3 or any(char is None for char in chars):
        return chars
    infos = [char_dict.get(char.char_name) for char in chars]
    if any(info is None for info in infos):
        return chars
    builtin_classes = [info['cls'] for info in infos]
    try:
        team = normalize_team(builtin_classes)
    except ValueError:
        return chars
    team_key = get_team_key(team)
    same_team_prefix = f'coco_ww_team_{team_key}_'
    # 打本任务的代码覆盖 {队伍键: 存档目录 / 'builtin'}: 临时用轮椅版或内置代码, 不动队伍目录
    overrides = getattr(task, 'team_code_overrides', None)
    folder = overrides.get(team_key) if isinstance(overrides, dict) else None
    for index, (char, builtin_cls) in enumerate(zip(chars, builtin_classes)):
        if folder:
            desired_cls = load_team_char_class(builtin_cls, team, folder)
        else:
            desired_cls = load_team_char_class(builtin_cls, team)
        if type(char) is desired_cls:
            continue
        replacement = desired_cls(
            task,
            char.index,
            char_name=char.char_name,
            confidence=char.confidence,
            ring_index=char.ring_index,
            char_type=char.char_type,
            buff_time=char.buff_time,
        )
        if type(char) is builtin_cls or type(char).__module__.startswith(same_team_prefix):
            replacement.__dict__.update(char.__dict__)
        chars[index] = replacement
    return chars


def is_float(s):
    try:
        float(s)
        return True
    except ValueError:
        return False
