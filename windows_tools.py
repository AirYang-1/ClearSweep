"""Built-in Windows pages. The preference file contains ordered IDs only."""
import ctypes
import json
import os
from pathlib import Path
import subprocess
from typing import NamedTuple

from PySide6.QtCore import QObject, Property, Signal, Slot
import desktop_account
from operations import settings_lock, write_atomic


class Tool(NamedTuple):
    key: str
    group: int
    name: str
    hint: str
    icon: str
    destination: str


# The first four positions are also addressed by existing controls, including Startup.
TOOLS = (
    Tool("features", 0, "可选功能", "打开 Windows 设置，检查可选组件", "layers", "ms-settings:optionalfeatures"),
    Tool("storage", 1, "存储设置", "查看更新缓存等由 Windows 管理的临时文件", "disk", "ms-settings:storagesense"),
    Tool("index", 1, "搜索索引", "核对数据库占用、搜索服务和重建影响", "search", "Microsoft.IndexingOptions"),
    Tool("startup", 0, "Windows 启动应用", "在 Windows 中管理登录时自动运行的应用", "power", "ms-settings:startupapps"),
    Tool("apps", 0, "已安装的应用", "在系统设置中查看、修复或移除应用", "apps", "ms-settings:appsfeatures"),
    Tool("programs", 0, "程序和功能", "打开控制面板，查看传统桌面程序", "layers", "Microsoft.ProgramsAndFeatures"),
    Tool("defaults", 0, "默认应用", "选择打开文件和链接时使用的应用", "file", "ms-settings:defaultapps"),
    Tool("sense", 1, "存储感知", "检查 Windows 自动释放空间的条件和周期", "clock", "ms-settings:storagepolicies"),
    Tool("power", 2, "电源和睡眠", "查看屏幕关闭时间和睡眠设置", "power", "ms-settings:powersleep"),
    Tool("notifications", 2, "通知设置", "选择允许发送通知的应用", "info", "ms-settings:notifications"),
    Tool("about", 2, "关于电脑", "查看设备规格和 Windows 版本", "chip", "ms-settings:about"),
    Tool("update", 3, "Windows 更新", "在系统设置中查看补丁和更新历史", "refresh", "ms-settings:windowsupdate"),
    Tool("troubleshoot", 3, "疑难解答", "查找 Windows 提供的诊断工具", "settings", "ms-settings:troubleshoot"),
    Tool("recovery", 3, "系统恢复", "查看高级启动和系统恢复选项", "restore", "ms-settings:recovery"),
)
KEYS = tuple(t.key for t in TOOLS)
INVALID = "无法读取工具收藏。原文件已保留，请检查文件后按 F5。"
STALE = "其他窗口已更改工具收藏。按 F5 重新加载后再试。"


def _system_directory():
    system = ctypes.create_unicode_buffer(32768)
    if not 0 < ctypes.windll.kernel32.GetSystemDirectoryW(system, len(system)) < len(system):
        raise OSError("GetSystemDirectoryW")
    return Path(system.value)


def launch_console(kind):
    console = {"service":"services.msc","task":"taskschd.msc"}.get(kind)
    if console:
        folder = _system_directory()
        subprocess.Popen([str(folder/"mmc.exe"),str(folder/console)],creationflags=subprocess.CREATE_NO_WINDOW)


def open_system_protection():
    # Use the registered Windows dialog. Never start a restore or change drive settings here.
    os.startfile(str(_system_directory()/"SystemPropertiesProtection.exe"))


def open_storage_tool(key):
    if key == "cleanup":
        subprocess.Popen([str(_system_directory()/"cleanmgr.exe")],creationflags=subprocess.CREATE_NO_WINDOW)
    elif key == "delivery":
        os.startfile("ms-settings:delivery-optimization-activity")
    elif key == "fonts":
        os.startfile("ms-settings:fonts")
    elif key in ("storage","troubleshoot","recovery","update"):
        launch(KEYS.index(key))


def launch(index):
    if type(index) is not int or not 0 <= index < len(TOOLS):
        return
    target = TOOLS[index].destination
    if target.startswith("ms-settings:"):
        os.startfile(target)
    else:
        subprocess.Popen([str(_system_directory() / "control.exe"), "/name", target],
                         creationflags=subprocess.CREATE_NO_WINDOW)


class WindowsTools(QObject):
    changed = Signal()
    locate = Signal(int)

    def __init__(self, parent, path):
        super().__init__(parent)
        self.path = path
        self.portable = None
        self._pins = ()
        self._problem = ""
        self._loaded = False

    @Property("QVariantList", constant=True)
    def catalog(self):
        return [dict(index=n, key=t.key, group=t.group, title=t.name, hint=t.hint, icon=t.icon,
                     keywords="Windows.db Windows.edb WSearch rebuild 索引选项 重建索引 インデックス" if t.key=="index" else "",
                     destination=t.destination) for n, t in enumerate(TOOLS)]

    @Property("QStringList", notify=changed)
    def pins(self):
        return list(self._pins)

    @Property(str, notify=changed)
    def problem(self):
        return self._problem

    @Property(bool, notify=changed)
    def canEdit(self):
        return self._loaded

    def _read(self):
        try:
            with self.path.open("rb") as stream:
                data = stream.read(4097)
        except FileNotFoundError:
            return ()
        if len(data) > 4096:
            raise ValueError()
        value = json.loads(data.decode("utf-8"))
        if (not isinstance(value, dict) or set(value) != {"schema", "pins"}
                or type(value["schema"]) is not int or value["schema"] != 1):
            raise ValueError()
        pins = value["pins"]
        if (not isinstance(pins, list) or any(key not in KEYS for key in pins)
                or len(set(pins)) != len(pins)):
            raise ValueError()
        return tuple(pins)

    @Slot()
    def reload(self):
        self._problem = ""
        self._loaded = False
        try:
            desktop_account.require_account(self.parent()._session.process)
            self._pins = self.portable.pins() if self.portable and self.portable.connected else self._read()
            self._loaded = True
        except (ValueError, OSError, RecursionError):
            self._pins = ()
            self._problem = INVALID
        self.changed.emit()

    @Slot(int, int)
    def edit(self, index, step):
        """Zero toggles a pin. +/-1 moves it within the unfiltered pin list."""
        if (not self._loaded or not 0 <= index < len(TOOLS) or step not in (-1, 0, 1)
                or not self.parent()._account_ok("windows-tools", {})):
            return
        key = KEYS[index]
        pins = list(self._pins)
        if step:
            if key not in pins:
                return
            at = pins.index(key)
            if not 0 <= at + step < len(pins):
                return
            pins.insert(at + step, pins.pop(at))
        elif key in pins:
            pins.remove(key)
        else:
            pins.append(key)
        try:
            if self.portable and self.portable.connected:
                self.portable.save_pins(pins)
                self._pins = tuple(pins)
                self._problem = ""
                self.changed.emit()
                return
            with settings_lock(self.path, "WindowsTools", timeout=50):
                if self._read() != self._pins:
                    self._loaded = False
                    self._problem = STALE
                else:
                    data = json.dumps(dict(schema=1, pins=pins), indent=2).encode("utf-8")
                    write_atomic(self.path, data)
                    self._pins = tuple(pins)
                    self._problem = ""
        except (ValueError, RecursionError):
            self._loaded = False
            self._problem = INVALID
        except OSError:
            self._problem = "工具收藏未保存。请检查文件占用和权限后重试。"
        self.changed.emit()
