import time

from ok import BrowserInteraction, Logger, PostMessageInteraction

logger = Logger.get_logger(__name__)
FRONT_WAIT = 2.0  # 切前台以后最多等几秒看切过去没有


class WWOneTimeTask:
    # 开跑时把鸣潮切到前台: 深塔、矩阵、海墟切; 刷4C 不切(后台输入, 很多人挂在后面刷)
    game_to_front = False

    def run(self):
        # Reset interrupted rotations on the executor before startup can sleep.
        if hasattr(self, 'reset_combat_state'):
            self.reset_combat_state('onetime task start')
        # GB 适配: 鼠标复位这张卡由宿主 src.task.MouseResetTask 注册(执行器里那项的类模块是
        # src.task.MouseResetTask), 不能按 coco_src 同名类查(module 不同匹配不到), 且镜像没有
        # task/MouseResetTask.py; 这里按类名取宿主注册的那张卡, 取不到就跳过(不让 onetime 任务
        # 在启动时崩)。上游原文是 get_task_by_class(MouseResetTask), 其余逻辑与上游一致。
        find_by_name = getattr(self.executor, 'get_task_by_class_name', None)
        mouse_reset_task = find_by_name('MouseResetTask') if find_by_name is not None else None
        if mouse_reset_task is not None:
            mouse_reset_task.run()
        if isinstance(self.executor.interaction, PostMessageInteraction):
            self.executor.interaction.activate()
        if self.game_to_front:
            self.bring_game_to_front()
        self.sleep(0.5)

    def bring_game_to_front(self):
        """从 Coco 点开始时在最前面的是 Coco: 后台输入照样能编队、点按钮, 但是按住左键跨切人的队(绯洛穗)在后台会断轴
        (12-30 矩阵实机: 估 17240 的队只打了 3645)。已经在前台就不动。点完开始又点了别的窗口时 Windows 不让 Coco 抢前台,
        切不过去就写进日志让人自己点一下, 任务照跑。返回鸣潮在不在前台。"""
        window = self.hwnd
        if window is None or window.is_foreground():
            return True
        window.bring_to_front()
        deadline = time.time() + FRONT_WAIT
        while not window.is_foreground():
            if time.time() >= deadline:
                self.log_info('鸣潮没切到前台(Windows 没让切), 请点一下游戏窗口: 在后台打, 按住左键切人的队会断轴')
                return False
            self.sleep(0.1)
        logger.info('game window brought to front')
        return True
