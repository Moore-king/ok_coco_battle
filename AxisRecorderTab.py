# 引擎加载说明：本插件全部代码统一走私有命名空间 coco_src（见 coco_src/__init__.py），
# 不再用 coco_finder 的 meta_path 开关（宿主启动时 src.* 已缓存，开关拿不到）。

"""「跑轴复盘」页的插件入口。

页面实现留在 src/recorder/RecorderTab.py —— 它依赖 src.recorder 包里十几个
兄弟模块（recorder / AxisRecorder / live / media / runs / screenrec / rawinput /
latency / diagnostics / feedback / manual），整包搬进插件目录会破坏这些相对导入。
所以这里只做入口转发：插件目录在，页面在；插件目录删掉，页面一起消失。
"""

from coco_src.recorder.RecorderTab import AxisRecorderTab  # noqa: F401

__all__ = ['AxisRecorderTab']