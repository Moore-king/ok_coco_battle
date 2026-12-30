"""上游 coco-ww v4.0.15 同步回归（不进插件包）：
- 刷4C 选无铭探索者/芬莱克/无归的谬误时，副本里打完按 esc 点「重新挑战」，不再走大世界流程；
- 自动矩阵 S3：`card_boost` 读「已获得强化」说明、`parse_affix` 读 S3 新词条（条件层/合成条件）、
  `buff_tab` 认「通常回路/特殊回路」页签。
"""
import unittest

import numpy as np

from coco_src.task.FarmEchoTask import FarmEchoTask

WORLD_FLOW_BOSSES = ('Fallacy of No Return', 'Fenrico', 'Nameless Explorer')


class FakeFarmTask(FarmEchoTask):
    """不走 __init__ (那要执行器和截图); 刷两只, 记下中间按了什么、走了哪条路。"""

    def in_realm(self):
        return self.realm

    def in_world(self):
        return not self.realm

    def in_combat(self, target=False):
        return False

    def find_treasure_icon(self):
        return True

    def find_f_with_text(self, target_text=None):
        return None

    def pick_echo(self):
        return True

    def tr(self, message):
        return message

    def send_key(self, key, *args, **kwargs):
        self.calls.append(f'key {key}')

    def wait_click_feature(self, feature, *args, **kwargs):
        self.calls.append(f'click {feature}')
        return True

    def combat_once(self, *args, **kwargs):
        self.calls.append('fight')

    def teleport_to_nearest_boss(self):
        self.calls.append('map')

    def go_to_boss_minimap(self, *args, **kwargs):
        self.calls.append('minimap')

    def walk_to_treasure_and_restart(self):
        self.calls.append('treasure')
        return True

    def scroll_and_click_buttons(self):
        self.calls.append('press f')

    def run_until(self, *args, **kwargs):
        self.calls.append('run')

    def walk_until_f(self, *args, **kwargs):
        self.calls.append('walk to f')
        return True


def _nothing(self, *args, **kwargs):
    return None


for _name in ('log_info', 'log_debug', 'sleep', 'wait_until', 'wait_in_team_and_world', 'incr_drop',
              'check_boss_name', 'middle_click'):
    setattr(FakeFarmTask, _name, _nothing)


def farm_two(boss, realm):
    task = object.__new__(FakeFarmTask)
    task.__dict__.update(
        config={'Boss': boss, 'Teleport to Boss': 'No', 'Repeat Farm Count': 2, 'Combat Wait Time': 0},
        realm=realm, calls=[], last_night_change=0, _just_entered_boss_realm=True,
        boss_list=('Other',) + WORLD_FLOW_BOSSES)
    task.do_run()
    first, second = (i for i, call in enumerate(task.calls) if call == 'fight')
    return task.calls[first + 1:second]


class RealmRestartFlowTest(unittest.TestCase):

    def test_world_restart_bosses_constant(self):
        self.assertEqual(FarmEchoTask.WORLD_RESTART_BOSSES, WORLD_FLOW_BOSSES)

    def test_realm_restarts_by_esc(self):
        for boss in ('Other',) + WORLD_FLOW_BOSSES:
            with self.subTest(boss=boss):
                self.assertEqual(farm_two(boss, realm=True),
                                 ['key esc', 'click claim_cancel_button_hcenter_vcenter'])

    def test_world_keeps_own_flow(self):
        expected = {
            'Fallacy of No Return': ['map', 'key d', 'key w', 'walk to f', 'press f'],
            'Fenrico': ['map', 'run', 'treasure', 'press f'],
            'Nameless Explorer': ['treasure', 'press f', 'run', 'minimap', 'treasure', 'press f'],
        }
        for boss in WORLD_FLOW_BOSSES:
            with self.subTest(boss=boss):
                calls = farm_two(boss, realm=False)
                self.assertEqual(calls[:len(expected[boss])], expected[boss])
                self.assertNotIn('key esc', calls)


class S3MatrixTest(unittest.TestCase):

    def test_card_boost_reads_only_detail_lines(self):
        from types import SimpleNamespace
        from coco_src.endgame import matrix_model as mm

        def box(name, y):
            return SimpleNamespace(name=name, x=1200, y=y, width=300, height=30)

        boxes = [box('霰弹射击', 512), box('洛可可已獲得强化', 582), box('角色最终伤害提升20%。施放共鸣解放时，队伍', 640),
                 box('中的角色湮灭伤害加成提升20%，持续30秒。', 690), box('常态攻击伤害提升25%', 795)]
        self.assertEqual(mm.card_boost(boxes, 1), ('洛可可已獲得强化', mm.Boost(0.2, 0.2, '湮灭')))
        self.assertIsNone(mm.card_boost(boxes[2:], 1))

    def test_parse_affix_s3_wording(self):
        from coco_src.endgame.matrix_affixes import parse_affix

        haiwei = parse_affix(['海维夏受到的震谐伤害最终提高100%，其处于震谐·偏移状态下，被谐度破坏命中时，受到的伤害最终提升15%，'
                              '持续15秒。'])
        self.assertEqual((haiwei.unknown, len(haiwei.effects)), ((), 2))
        tianyan = parse_affix(['附近角色响应同奏时，天演溯心获得一层【悖谬】，最多可叠加2层：每层【悖谬】使得天演溯心受到的最终伤害'
                               '提升15%，最多提升30%。【悖谬】达到2层时，天演溯心全属性抗性为0。'])
        self.assertEqual((tianyan.taken, tianyan.stacked, len(tianyan.effects)), (1.0, 0.0, 1))

    def test_buff_tab_detects_normal_special_and_none(self):
        from coco_src.endgame import formation as fm
        height, width = 1440, 2560

        def frame(spot):
            image = np.zeros((height, width, 3), np.uint8)
            if spot is not None:
                x1, y1, x2, y2 = fm.BUFF_TAB_SPOTS[spot]
                image[y1:y2, x1:x2] = 240
            return image

        self.assertIsNone(fm.buff_tab(frame(None)))
        self.assertEqual(fm.buff_tab(frame(fm.BUFF_TAB_NORMAL)), fm.BUFF_TAB_NORMAL)
        self.assertEqual(fm.buff_tab(frame(fm.BUFF_TAB_SPECIAL)), fm.BUFF_TAB_SPECIAL)


if __name__ == '__main__':
    unittest.main()
