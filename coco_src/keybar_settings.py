"""首页悬浮按键框卡片 → 宿主设置页「游戏」里同名控件的即时同步。

首页「自动战斗」卡片上的 悬浮按键框 / 按键框位置 与设置页「游戏」里是同一个 Basic Options 键
（同一份 Config，见 HomeTab._keybar_basic_options）。宿主设置页的 SwitchEditor / DropDownEditor
只在建页时读一次 config，控件不会感知 Config 被别处改写：所以从首页改完值后，设置页里已建好的
控件还显示旧状态（本软件里关闭后，游戏内按键框确实关了，但设置页还显示开着，重启才恢复）。
这里在首页写完后，把设置页里对应键的控件 update_value() 并补发 value_changed（「按键框位置」
这一子项的显示/隐藏由 ConfigForm 的 value_changed 触发刷新）。设置页还没建过就不用管：首次
创建时会按当前 config 渲染，天然是新的。
"""


def find_setting_widgets(page, keys):
    """在设置页（SettingsPage.sections）里找 keys 对应的配置控件，返回 {key: widget}。"""
    found = {}
    for section in getattr(page, 'sections', None) or []:
        widgets = getattr(section, 'config_widget_by_key', None) or {}
        for key in keys:
            widget = widgets.get(key)
            if widget is not None and key not in found:
                found[key] = widget
    return found


def sync_setting_widgets(keys, page=None, logger=None):
    """把宿主设置页里这些键的控件刷成 Config 当前值；返回实际同步到的键列表。

    page 可显式传入（单测用假页面）；默认从 og.main_window.setting_tab 取（LazyPage：
    还没建过就直接返回，不去强制创建）。任何异常都吞掉并记 debug——设置页结构变化
    不能影响首页开关本身和游戏内按键框。
    """
    keys = tuple(keys)
    try:
        if page is None:
            from ok import og
            win = getattr(og, 'main_window', None)
            tab = getattr(win, 'setting_tab', None) if win is not None else None
            if tab is None:
                return []
            if hasattr(tab, 'is_built') and not tab.is_built():
                return []
            page = tab.page() if hasattr(tab, 'page') else tab
        synced = []
        for key, widget in find_setting_widgets(page, keys).items():
            config = getattr(widget, 'config', None)
            value = config.get(key) if config is not None else None
            updater = getattr(widget, 'update_value', None)
            if callable(updater):
                updater()
            signal = getattr(widget, 'value_changed', None)
            if signal is not None and hasattr(signal, 'emit'):
                signal.emit(value)
            synced.append(key)
        return synced
    except Exception as error:  # noqa: BLE001
        if logger is not None:
            logger.debug(f'同步设置页控件失败: {error}')
        return []
