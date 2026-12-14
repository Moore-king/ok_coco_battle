# CHANGELOG

## 2.0.0

- 适配 OKWW-GB v3.8.30.21 宿主架构（v1.1.0 在该宿主上插件任务必然加载失败，两个根因均已修复）：
  - 修复 `EndgameTab.py` 续行符后跟空行导致的 `SyntaxError`；
  - 原 `coco_finder.py` 的 meta_path 开关先天失效——宿主启动时 `src.*` 已缓存进
    `sys.modules`，开关永远拦截不到。改为 **coco_src 私有命名空间**：
    插件代码统一走 `import coco_src.*`（自带镜像优先、宿主原版兜底），
    350 处导入机械改写，宿主文件零改动；
  - manifest 任务与页签指向同一类对象（宿主按 `(module, qualname)` 匹配，
    两者必须一致才能挂上任务）。
- 移除 1.1.0 的 `settings.json` / `coco_enabled` 开关设计；
  插件启停统一走 OKWW-GB 插件管理页的「启用/停用」按钮（即时生效，不删文件）。
- `coco_finder.py` 为 1.x 遗留存档，2.0 起不再使用，保留仅供参考。
- 数据包（角色头像 + 队伍数据）`coco_data_1.0.0.zip` 随
  [OKWW-GB v3.8.30.20 Release](https://github.com/Moore-king/OKWW-GB/releases/tag/v3.8.30.20) 分发。

## 1.1.0

- 纯插件架构：不改动宿主任何文件，删除目录即完全还原
- 战斗引擎由 coco_finder.py 运行时切换，settings.json 的 coco_enabled 控制启用
- 提供深塔 / 矩阵 / 海墟三套打本任务
- 四个页签：首页、详细面板、自动打本、跑轴复盘
