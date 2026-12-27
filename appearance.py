"""Validated, per-user appearance preferences and optional Windows backdrop."""
from __future__ import annotations
import ctypes
from copy import deepcopy
from functools import lru_cache
import json
import math
import os
from pathlib import Path
import re

from PySide6.QtCore import QFileSystemWatcher, QObject, Property, QTimer, QUrl, Signal, Slot, QRect
from PySide6.QtGui import QGuiApplication, QWindow, QCursor, QImageReader, QRegion


from app_meta import THEMES
from operations import settings_lock, write_atomic
from ui_strings import LANGUAGES, maintenance_text, review_text, space_text, status_text, translate

THEME_BY_ID = {theme["id"]: theme for theme in THEMES}
CUSTOM_THEME = "custom"
WALLPAPER_FIELDS = ("wallpaper", "wallpaperMode", "wallpaperStrength")
WALLPAPER_FORMATS = (".jpg", ".jpeg", ".png", ".webp")
WALLPAPER_PROFILES = set(THEME_BY_ID) | {"custom" + key.capitalize() for key in THEME_BY_ID}
LOCAL_SETTINGS = {"windowGeometry", "maximized", "language", "themeWallpapers", *WALLPAPER_FIELDS}


def _hex_color(value):
    if isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        return value.upper()
    return None


def _luminance(color):
    channels = [int(color[i:i+2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= .04045 else ((c + .055) / 1.055)**2.4 for c in channels]
    return sum(channel * weight for channel, weight in zip(linear, (.2126, .7152, .0722)))


@lru_cache(maxsize=256)
def _legible_accent(accent, background, text):
    base = _luminance(background) + .05
    color = _luminance(accent) + .05
    light_ink = _luminance(text) + .05 > base

    def readable(value):
        # The same label also appears over opaque panels beneath the wallpaper.
        # Leave a small margin for quantization of translucent Qt layers.
        return (value/base if light_ink else base/value) >= 4.6

    if readable(color):
        return accent
    source = [int(accent[i:i+2], 16) for i in (1, 3, 5)]
    target = [int(text[i:i+2], 16) for i in (1, 3, 5)]
    # Find the smallest tint toward the theme text that keeps small controls visible.
    lower, upper = 0.0, 1.0
    result = text
    for _ in range(8):
        amount = (lower + upper) / 2
        mixed = "#" + "".join(f"{round(a + (b - a) * amount):02X}" for a, b in zip(source, target))
        color = _luminance(mixed) + .05
        if readable(color):
            upper, result = amount, mixed
        else:
            lower = amount
    return result


@lru_cache(maxsize=128)
def _surface_colors(identity, glass, strength, backdrop):
    """Bound the exposed background under labels without decoding the user's image."""
    theme = THEME_BY_ID[identity]
    light = theme.get("light", False)
    # The scrim follows the image fade. Keep the slider continuous down to zero.
    shade = strength / (strength + .30)
    exposure = (1.0 - glass * (1.0 - strength)) * (1.0 - shade)
    # Include the workspace's translucent top highlight and raster rounding.
    exposure += (1.0 - exposure) * (.045 if backdrop else .006)
    base = theme["background"]
    extreme = 0 if light else 255
    surface = "#" + "".join(f"{round((1-exposure)*int(base[i:i+2],16)+exposure*extreme):02X}"
                            for i in (1,3,5))
    worst = (min if light else max)((surface, theme["panel"], theme["sidebar"]), key=_luminance)
    text = _legible_accent(theme.get("text", "#F1EDF5"), worst, "#000000" if light else "#FFFFFF")
    return worst, shade, text


@lru_cache(maxsize=1024)
def traditional(text):
    try:
        mapper = ctypes.windll.kernel32.LCMapStringEx
        length = mapper("zh-TW", 0x04000000, text, -1, None, 0, None, None, 0)
        if length:
            buffer = ctypes.create_unicode_buffer(length)
            if mapper("zh-TW", 0x04000000, text, -1, buffer, length, None, None, 0):
                return buffer.value.replace("軟件","軟體").replace("文件夾","資料夾")
    except (OSError,AttributeError):
        pass
    return text


def system_animations() -> bool:
    try:
        value = ctypes.c_int(1)
        if ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(value), 0):
            return bool(value.value)
    except (AttributeError, OSError):
        pass
    return True


def fit_window(saved, available):
    """Use one monitor's work area; never center on the virtual desktop union."""
    limit_w=max(300,available.width()-24);limit_h=max(300,available.height()-24)
    width=min(max(min(1120,limit_w),saved.get('width',1380)),limit_w)
    height=min(max(min(700,limit_h),saved.get('height',860)),limit_h)
    if saved:
        x=max(available.x()+12,min(saved['x'],available.x()+available.width()-width-12))
        y=max(available.y()+12,min(saved['y'],available.y()+available.height()-height-12))
    else:
        x=available.x()+(available.width()-width)//2
        y=available.y()+(available.height()-height)//2
    return QRect(x,y,width,height)


@lru_cache(maxsize=128)
def history_keywords(action, state):
    def local(text, lang):
        return traditional(text) if lang == "zh-TW" else translate(text, lang)
    return "\n".join(local(action, lang) + " " + local(state, lang) for lang in LANGUAGES).lower()


class Appearance(QObject):
    changed = Signal()
    backdropChanged = Signal()

    def __init__(self, path=None, picker=None, *, transient_language=None):
        super().__init__()
        self._file_picker = picker
        self.portable = None
        self.path = Path(path) if path else Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'ClearSweep' / 'appearance.json'
        self._defaults = dict(themeId='smoke', customBaseTheme='smoke', primaryColors={}, manualGlowColors={},
                              windowOpacity=1.0, glassOpacity=0.91,
                              glowStrength=0.7, glowEnabled=True, animationsEnabled=system_animations(),
                              motionStrength=1.0, backdropEnabled=True, compactRows=False,
                              pressLightSpeed=1.0, dotGridStrength=1.2,
                              windowGeometry={}, maximized=False, fontScale=1.0,
                              buttonShape="rounded", buttonCornerStrength=0.42,
                              wallpaper="", wallpaperMode=0, wallpaperStrength=0.28, themeWallpapers={}, language="zh-CN")
        self._values = deepcopy(self._defaults)
        self._dirty = False
        self._replacements = set()
        self._lock_retries = 0
        self._save_error = self._error_detail = ""
        self._message = '设置会自动保存'
        self._backdrop_available = False
        self._wallpaper_file = self._wallpaper_url = self._wallpaper_issue = ""
        self._wallpaper_scope = None
        self._wallpaper_watcher = None
        self._wallpaper_revision = 0
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(300)
        self._timer.timeout.connect(self.save)
        if transient_language is not None:
            # The account gate must not open another user's settings or wallpaper.
            self.path = None
            self._values["language"] = transient_language
            return
        try:
            self._values = self._read_preferences()
        except (OSError, ValueError, TypeError, OverflowError, RecursionError):
            self._message = '已使用默认外观；原设置文件未改动'
        self._saved = deepcopy(self._values)
        self._sync_wallpaper()

    def use_preferences(self, values):
        """Apply an explicitly chosen profile without saving over the previous one."""
        self._timer.stop()
        self._values=deepcopy(values)
        self._saved=deepcopy(values)
        self._replacements.clear()
        self._lock_retries=0
        self._dirty=False
        self._save_error=self._error_detail=""
        self._message="设置会自动保存"
        self._sync_wallpaper()
        self.changed.emit()
        self.backdropChanged.emit()

    def _read_preferences(self):
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return deepcopy(self._defaults)
        if not isinstance(raw, dict):
            raise ValueError("Invalid preferences")
        saved = {}
        for key, value in raw.items():
            valid = self._validate(key, value)
            if valid is not None:
                saved[key] = valid
        if "customBaseTheme" not in raw and saved.get("themeId") != CUSTOM_THEME:
            self._migrate_legacy_theme(saved, self._defaults)
        saved.pop("accentColor", None)
        return {**deepcopy(self._defaults), **saved}

    @staticmethod
    def _validate(key, value):
        if key == "themeId":
            return value if isinstance(value, str) and (value == CUSTOM_THEME or value in THEME_BY_ID) else None
        if key == "customBaseTheme":
            return value if isinstance(value, str) and value in THEME_BY_ID else None
        if key == "buttonShape":
            return value if value in ("square", "rounded", "bevel", "capsule") else None
        if key == "accentColor":
            return _hex_color(value)
        if key in ("primaryColors", "manualGlowColors"):
            if not isinstance(value, dict):
                return None
            colors = {}
            for identity, candidate in value.items():
                color = _hex_color(candidate)
                if identity not in THEME_BY_ID or color is None:
                    return None
                if key == "manualGlowColors" or color != THEME_BY_ID[identity]["accent"]:
                    colors[identity] = color
            return colors
        if key in ('fontScale','wallpaperStrength','windowOpacity', 'glassOpacity', 'glowStrength',
                   'motionStrength', 'buttonCornerStrength', 'pressLightSpeed', 'dotGridStrength'):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value): return None
            low, high = {'windowOpacity': (0.75, 1), 'glassOpacity': (0.65, 1), 'glowStrength': (0, 1),
                         'fontScale': (0.9, 1.15), 'wallpaperStrength': (0.0, 0.55),
                         'motionStrength': (0, 1), 'buttonCornerStrength': (0, 1),
                         'pressLightSpeed': (0.5, 2), 'dotGridStrength': (0, 1.5)}[key]
            return max(low, min(high, float(value)))
        if key == 'wallpaper':
            if value == "": return value
            if not isinstance(value,str) or len(value)>1024 or "\0" in value: return None
            path=Path(value)
            if not path.is_absolute() or len(path.drive)!=2 or path.suffix.lower() not in WALLPAPER_FORMATS:
                return None
            return str(path)
        if key == "themeWallpapers":
            if not isinstance(value, dict):
                return None
            profiles = {}
            for identity, profile in value.items():
                if (identity not in WALLPAPER_PROFILES or not isinstance(profile, dict)
                        or type(profile.get("enabled")) is not bool):
                    continue
                fields = {field: Appearance._validate(field, profile.get(field)) for field in WALLPAPER_FIELDS}
                if None not in fields.values():
                    profiles[identity] = dict(fields, enabled=profile["enabled"])
            return profiles
        if key == 'wallpaperMode':
            return value if type(value) is int and value in (0,1,2) else None
        if key == 'language':
            return value if value in LANGUAGES else None
        if key in ('animationsEnabled', 'glowEnabled', 'backdropEnabled', 'compactRows', 'maximized'):
            return value if isinstance(value, bool) else None
        if key == 'windowGeometry':
            if value == {}: return {}
            if not isinstance(value, dict) or set(value) != {'x','y','width','height'}: return None
            if not all(isinstance(v, int) and not isinstance(v, bool) for v in value.values()): return None
            if not (300<=value['width']<=12000 and 300<=value['height']<=12000 and abs(value['x'])<=100000 and abs(value['y'])<=100000): return None
            return dict(value)
        return None

    @Property('QVariantList', constant=True)
    def themes(self): return THEMES

    def _theme(self):
        return THEME_BY_ID[self.baseThemeId]

    def _migrate_legacy_theme(self, incoming, defaults=None):
        defaults = self._values if defaults is None else defaults
        had_primary_colors = "primaryColors" in incoming
        had_glow = "accentColor" in incoming
        if not (had_primary_colors or had_glow or "themeId" in incoming):
            return
        base = incoming.get("themeId", defaults["themeId"])
        if base == CUSTOM_THEME:
            base = defaults["customBaseTheme"]
        preset = THEME_BY_ID[base]["accent"]
        glow = incoming.pop("accentColor", preset)
        colors = dict(incoming.get("primaryColors", defaults["primaryColors"]))
        primary = colors.get(base, preset) if had_primary_colors else glow
        if had_glow and not had_primary_colors:
            # Before per-theme colors, the saved glow also supplied the primary color.
            if primary == preset:
                colors.pop(base, None)
            else:
                colors[base] = primary
        manual = dict(defaults["manualGlowColors"])
        independent = glow not in (preset, primary)
        if independent:
            manual[base] = glow
        elif had_glow or had_primary_colors:
            manual.pop(base, None)
        customized = primary != preset or independent
        saved_base = base if customized else next(iter(colors), next(iter(manual), base))
        incoming.update(themeId=CUSTOM_THEME if customized else base, customBaseTheme=saved_base,
                        primaryColors=colors, manualGlowColors=manual)

    @Property('QVariantMap', notify=changed)
    def palette(self):
        theme = self._theme()
        light = theme.get('light', False)
        surface, _, text = self._reading_surface()
        def ink(color):
            return _legible_accent(color, surface, text)
        return dict(background=theme['background'], sidebar=theme['sidebar'], panel=theme['panel'],
                    text=text, muted=ink(theme.get('muted', '#AAA4B5')),
                    line=theme.get('line', '#36333E'), focus=theme.get('focus', '#E1D7F3'),
                    overlay='#275353' if light else '#FFFFFF',
                    success=ink('#226747' if light else '#71D9B0'),
                    warning=ink('#814018' if light else '#F1BC8A'), light=light)

    def _reading_surface(self):
        return _surface_colors(self.baseThemeId, self.glassOpacity,
                               self.wallpaperStrength if self.wallpaperSource else 0.0, self.backdropEnabled)

    @Property(float, notify=changed)
    def wallpaperShade(self):
        return self._reading_surface()[1]

    @Property(str, notify=changed)
    def themeId(self): return self._values['themeId']
    @Property(str, notify=changed)
    def customBaseTheme(self): return self._values["customBaseTheme"]
    @Property(str, notify=changed)
    def baseThemeId(self): return self.customBaseTheme if self.themeId == CUSTOM_THEME else self.themeId
    @Property("QVariantMap", notify=changed)
    def customTheme(self):
        base = THEME_BY_ID[self.customBaseTheme]
        return dict(base, id=CUSTOM_THEME, name="自定义", baseName=base["name"],
                    description="保存独立的主题主色和光效颜色",
                    accent=self._values["primaryColors"].get(base["id"], base["accent"]))
    @Property(bool, notify=changed)
    def glowFollowsPrimary(self):
        return self.themeId != CUSTOM_THEME or self.baseThemeId not in self._values["manualGlowColors"]
    @Property(str, notify=changed)
    def accentColor(self):
        return self.primaryColor if self.glowFollowsPrimary else self._values["manualGlowColors"][self.baseThemeId]
    @Property("QVariantMap", notify=changed)
    def primaryColors(self): return dict(self._values["primaryColors"])
    @Property(str, notify=changed)
    def primaryColor(self):
        preset = self._theme()["accent"]
        return self._values["primaryColors"].get(self.baseThemeId, preset) if self.themeId == CUSTOM_THEME else preset
    @Property(bool, notify=changed)
    def primaryCustomized(self):
        return self.themeId == CUSTOM_THEME and self.baseThemeId in self._values["primaryColors"]
    @Property(str, notify=changed)
    def primaryForeground(self):
        surface, _, text = self._reading_surface()
        return _legible_accent(self.primaryColor, surface, text)
    @Property(str, notify=changed)
    def primarySelectionText(self):
        return "#000000" if _luminance(self.primaryColor) >= .17913 else "#FFFFFF"
    @Property(float, notify=changed)
    def windowOpacity(self): return self._values['windowOpacity']
    @Property(float, notify=changed)
    def glassOpacity(self): return self._values['glassOpacity']
    @Property(float, notify=changed)
    def glowStrength(self): return self._values['glowStrength']
    @Property(bool, notify=changed)
    def glowEnabled(self): return self._values['glowEnabled']
    @Property(float, notify=changed)
    def glowLevel(self): return self.glowStrength if self.glowEnabled else 0.0
    @Property(bool, notify=changed)
    def animationsEnabled(self): return self._values['animationsEnabled']
    @Property(float, notify=changed)
    def motionStrength(self): return self._values['motionStrength']
    @Property(float, notify=changed)
    def motionScale(self): return self.motionStrength if self.animationsEnabled else 0.0
    @Property(float, notify=changed)
    def pressLightSpeed(self): return self._values["pressLightSpeed"]
    @Property(float, notify=changed)
    def dotGridStrength(self): return self._values["dotGridStrength"]
    @Property(str, notify=changed)
    def buttonShape(self): return self._values["buttonShape"]
    @Property(float, notify=changed)
    def buttonCornerStrength(self): return self._values["buttonCornerStrength"]
    @Property(bool, notify=changed)
    def backdropEnabled(self): return self._values['backdropEnabled']
    @Property(bool, notify=changed)
    def compactRows(self): return self._values['compactRows']
    @Property(float, notify=changed)
    def fontScale(self): return self._values['fontScale']
    def _wallpaper_key(self):
        return "custom" + self.baseThemeId.capitalize() if self.themeId == CUSTOM_THEME else self.themeId

    def _wallpaper_values(self):
        profile = self._values["themeWallpapers"].get(self._wallpaper_key())
        return profile if profile and profile["enabled"] else self._values

    @Property(bool, notify=changed)
    def themeWallpaperEnabled(self):
        return self._wallpaper_values() is not self._values

    @Property(str, notify=changed)
    def wallpaperThemeName(self):
        return ("自定义 · " if self.themeId == CUSTOM_THEME else "") + self._theme()["name"]

    @Property(str, notify=changed)
    def wallpaperName(self): return Path(self._wallpaper_file).name if self._wallpaper_file else ""
    @Property(str, notify=changed)
    def wallpaperIssue(self): return self._wallpaper_issue
    @Property(str, notify=changed)
    def wallpaperSource(self): return self._wallpaper_url
    @Property(int, notify=changed)
    def wallpaperMode(self): return self._wallpaper_values()['wallpaperMode']
    @Property(float, notify=changed)
    def wallpaperStrength(self): return self._wallpaper_values()['wallpaperStrength']
    @Property(str, notify=changed)
    def language(self): return self._values['language']

    def ui_text(self, source):
        return self.localized(source, self.language)

    @Slot(str,str,result=str)
    def localized(self, text, language):
        if text in ("简体中文", "繁體中文", "English", "日本語"):
            return text
        return traditional(text) if language == "zh-TW" else translate(text, language)

    @Slot(str, str, result=str)
    def localizedStatus(self, message, language):
        return status_text(message, language, lambda key: self.localized(key, language))

    @Slot(str, str, result=str)
    def localizedReview(self, message, language):
        if language == "zh-CN":
            return message
        return review_text(message, lambda key: self.localized(key, language))

    @Slot(str, str, result=str)
    def historyKeywords(self, action, state):
        return history_keywords(action, state)

    @Slot(str, str, result=str)
    def localizedSpace(self, message, language):
        if language == "zh-CN":
            return message
        return space_text(message, lambda key: self.localized(key, language))

    @Slot(str, str, result=str)
    def localizedMaintenance(self, message, language):
        if language == "zh-CN":
            return message
        return maintenance_text(message, lambda key: self.localized(key, language))

    @Property(str, notify=changed)
    def saveMessage(self): return self._save_error or self._message
    @Property(bool, notify=changed)
    def saveFailed(self): return bool(self._save_error)
    @Property(str, notify=changed)
    def saveErrorDetail(self): return self._error_detail
    @Property(bool, notify=changed)
    def backdropAvailable(self): return self._backdrop_available

    @Slot(str, 'QVariant', result=bool)
    def setOption(self, key, value):
        if key == "themeWallpapers":
            return False
        valid = self._validate(key, value)
        if valid is None: return False
        if key == "accentColor":
            return self.setGlowColor(valid)
        target = self._wallpaper_values() if key in WALLPAPER_FIELDS else self._values
        if target.get(key) == valid: return True
        target[key] = valid
        self._schedule()
        if key == 'backdropEnabled': self.backdropChanged.emit()
        return True

    @Slot(str)
    def selectTheme(self, identity):
        self.setOption("themeId", identity)

    @Slot(str)
    def selectCustomBase(self, identity):
        if self.themeId == CUSTOM_THEME:
            self.setOption("customBaseTheme", identity)

    def _update_custom_theme(self, **colors):
        changes = dict(themeId=CUSTOM_THEME, customBaseTheme=self.baseThemeId, **colors)
        if any(self._values[key] != value for key, value in changes.items()):
            # Editing a preset's colors shouldn't make its wallpaper disappear.
            if self.themeId != CUSTOM_THEME and self.themeWallpaperEnabled:
                profiles = dict(self._values["themeWallpapers"])
                profiles.setdefault("custom" + self.baseThemeId.capitalize(), dict(self._wallpaper_values()))
                changes["themeWallpapers"] = profiles
            self._values.update(changes)
            self._schedule()

    @Slot(str, result=bool)
    def setPrimaryColor(self, value):
        color = _hex_color(value)
        if color is None:
            return False
        if color == self.primaryColor:
            return True
        colors = dict(self._values["primaryColors"])
        if color == self._theme()["accent"]:
            colors.pop(self.baseThemeId, None)
        else:
            colors[self.baseThemeId] = color
        self._update_custom_theme(primaryColors=colors)
        return True

    @Slot(str, result=bool)
    def setGlowColor(self, value):
        color = _hex_color(value)
        if color is None:
            return False
        if self.themeId != CUSTOM_THEME and color == self.accentColor:
            return True
        manual = dict(self._values["manualGlowColors"])
        manual[self.baseThemeId] = color
        self._update_custom_theme(manualGlowColors=manual)
        return True

    @Slot(bool)
    def setGlowFollowsPrimary(self, enabled):
        if self.themeId != CUSTOM_THEME or enabled == self.glowFollowsPrimary:
            return
        manual = dict(self._values["manualGlowColors"])
        if enabled:
            manual.pop(self.baseThemeId, None)
        else:
            manual[self.baseThemeId] = self.accentColor
        self._update_custom_theme(manualGlowColors=manual)

    @Slot()
    def resetPrimaryColor(self):
        self.setPrimaryColor(self._theme()["accent"])

    @Slot()
    def reset(self):
        preserved = {key: self._values[key] for key in ("windowGeometry", "maximized", "language", "compactRows")}
        self._values = dict(deepcopy(self._defaults), **preserved)
        self._replacements.update(self._defaults.keys() - preserved.keys())
        self._schedule()
        self.backdropChanged.emit()

    @Slot(str, result=bool)
    def exportFile(self, path):
        try:
            data=dict(format='ClearSweep.Appearance',version=2,appearance={k:v for k,v in self._values.items() if k not in LOCAL_SETTINGS})
            blob=json.dumps(data,ensure_ascii=False,indent=2).encode('utf-8')
            write_atomic(path, blob)
            self._message='主题已导出';self.changed.emit();return True
        except OSError as error:
            self._message='导出失败：'+str(error);self.changed.emit();return False

    @Slot(str, result=bool)
    def importFile(self, path):
        try:
            file=Path(path)
            if file.stat().st_size>65536: raise ValueError('文件超过 64 KB')
            data=json.loads(file.read_text(encoding='utf-8-sig'))
            if not isinstance(data,dict) or data.get('format')!='ClearSweep.Appearance' or type(data.get('version')) is not int or data['version'] not in (1, 2): raise ValueError('主题格式或版本不支持')
            raw=data.get('appearance')
            if not isinstance(raw,dict) or not raw: raise ValueError('主题内容为空')
            incoming={}
            for key,value in raw.items():
                legacy_glow = key == "accentColor" and data["version"] == 1
                if not legacy_glow and (key not in self._defaults or key in LOCAL_SETTINGS):
                    continue
                valid=self._validate(key,value)
                if valid is None: raise ValueError('无效设置：'+key)
                incoming[key]=valid
            if not incoming: raise ValueError('未找到可导入的外观设置')
            if data["version"] == 1:
                if incoming.get("themeId") == CUSTOM_THEME or "customBaseTheme" in incoming or "manualGlowColors" in incoming:
                    raise ValueError("主题版本与配色格式不一致")
                self._migrate_legacy_theme(incoming)
            self._replacements.update(incoming)
            self._values.update(incoming);self._schedule();self.backdropChanged.emit();return True
        except (OSError,ValueError,TypeError) as error:
            self._message='导入失败：'+str(error);self.changed.emit();return False

    @Slot()
    def exportTheme(self):
        if self._file_picker is not None:
            self._file_picker.request("save", "导出外观主题", self.exportFile,
                                      extension=".json", filename="ClearSweep-theme.json")

    @Slot()
    def importTheme(self):
        if self._file_picker is not None:
            self._file_picker.request("open", "导入外观主题", self.importFile, extension=".json")

    @Slot()
    def chooseWallpaper(self):
        if self._file_picker is not None:
            scope = self.wallpaperThemeName if self.themeWallpaperEnabled else "共用"
            self._file_picker.request("open", "选择壁纸 · " + scope, self._use_wallpaper,
                                      extensions=WALLPAPER_FORMATS)

    @Slot(bool)
    def setThemeWallpaperEnabled(self, enabled):
        if enabled == self.themeWallpaperEnabled:
            return
        key = self._wallpaper_key()
        profiles = dict(self._values["themeWallpapers"])
        # A disabled override stays available. An explicit empty image means no wallpaper for this theme.
        saved = profiles.get(key, self._values)
        profiles[key] = dict({field: saved[field] for field in WALLPAPER_FIELDS}, enabled=enabled)
        self._values["themeWallpapers"] = profiles
        self._schedule()

    @staticmethod
    def _check_image(filename):
        if (not Appearance._validate("wallpaper", filename)
                or Path(filename).stat().st_size > 48 * 1024**2):
            raise ValueError("请选择本机 JPG、PNG 或 WebP 图片，最大 48 MB。")
        reader = QImageReader(filename)
        reader.setAutoDetectImageFormat(False)
        reader.setFormat(Path(filename).suffix[1:].lower().encode("ascii"))
        size = reader.size()
        if not reader.canRead() or size.isEmpty() or size.width() * size.height() > 48_000_000:
            raise ValueError("图片无法读取或超过 4800 万像素。")

    def _sync_wallpaper(self, *, reload=False):
        filename = self._wallpaper_values()["wallpaper"]
        scope = (self._wallpaper_key(), self.themeWallpaperEnabled)
        if not reload and filename == self._wallpaper_file and (
                not self._wallpaper_issue or self._wallpaper_scope == scope):
            self._wallpaper_scope = scope
            return
        self._wallpaper_scope = scope
        if self._wallpaper_watcher and self._wallpaper_watcher.files():
            self._wallpaper_watcher.removePaths(self._wallpaper_watcher.files())
        self._wallpaper_file = filename
        self._wallpaper_url = self._wallpaper_issue = ""
        if not filename:
            return
        try:
            self._check_image(filename)
        except OSError:
            self._wallpaper_issue = "原图已移走或不可访问，请重新选择。"
            return
        except ValueError as error:
            self._wallpaper_issue = str(error)
            return
        if self._wallpaper_watcher is None:
            self._wallpaper_watcher = QFileSystemWatcher(self)
            self._wallpaper_watcher.fileChanged.connect(self._wallpaper_changed)
        self._wallpaper_watcher.addPath(filename)
        self._wallpaper_revision += 1
        url = QUrl.fromLocalFile(filename)
        url.setQuery("revision=" + str(self._wallpaper_revision))
        self._wallpaper_url = url.toString()

    def _wallpaper_changed(self, filename):
        if filename == self._wallpaper_file:
            self._sync_wallpaper(reload=True)
            self.changed.emit()

    @Slot(str)
    def wallpaperLoadFailed(self, source):
        if source and QUrl(source) == QUrl(self._wallpaper_url):
            self._wallpaper_issue = "壁纸解码失败，请更换图片。"
            self._wallpaper_url = ""
            self.changed.emit()

    def _use_wallpaper(self, filename):
        try:
            self._check_image(filename)
            filename = str(Path(filename))
            if filename == self._wallpaper_file:
                self._sync_wallpaper(reload=True)
                self._message = "壁纸已重新加载"
                self.changed.emit()
            else:
                self.setOption("wallpaper",filename)
            return True
        except (OSError,ValueError) as error:
            self._wallpaper_issue = "未更换壁纸。" + (str(error) if isinstance(error, ValueError) else "请检查图片是否可访问。")
            self._message = "壁纸选择失败"
            self.changed.emit()
            return False

    def remember_window(self, window):
        visible=window.visibility()
        if visible not in (QWindow.Windowed,QWindow.Maximized):return
        maximized=visible==QWindow.Maximized
        values={'maximized':maximized}
        if not maximized:
            values['windowGeometry']=dict(x=window.x(),y=window.y(),width=window.width(),height=window.height())
        if any(self._values[k]!=v for k,v in values.items()):
            self._values.update(values);self._dirty=True;self._timer.start()

    def restore_window(self, window):
        saved=self._values['windowGeometry']
        screen=QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen() or window.screen()
        if saved:
            rectangle=QRect(saved['x'],saved['y'],saved['width'],saved['height'])
            screen=next((s for s in QGuiApplication.screens() if s.availableGeometry().contains(rectangle.center())),screen)
        available=screen.availableGeometry()
        placement=fit_window(saved,available)
        window.setScreen(screen)
        window.setMinimumWidth(min(1120,placement.width()))
        window.setMinimumHeight(min(700,placement.height()))
        window.setGeometry(placement)
        if self._values['maximized']:window.showMaximized()

    def _schedule(self):
        self._sync_wallpaper()
        self._dirty = True
        self._save_error = self._error_detail = ""
        self._lock_retries = 0
        self._message = '正在保存设置…'
        self.changed.emit()
        self._timer.start()

    def _merge_preferences(self, latest):
        # Compare with this window's last successful save. Other windows' changes
        # should neither interrupt its preview nor become edits on its next save.
        for key, value in self._values.items():
            old = self._saved[key]
            if key in self._replacements:
                latest[key] = value
            elif old == value:
                continue
            elif key in ("primaryColors", "manualGlowColors"):
                for base in old.keys() - value.keys():
                    latest[key].pop(base, None)
                for base, color in value.items():
                    if old.get(base) != color:
                        latest[key][base] = color
            elif key == "themeWallpapers":
                for theme, profile in value.items():
                    if old.get(theme) == profile:
                        continue
                    if theme not in latest[key] and theme not in old:
                        latest[key][theme] = dict(profile)
                        continue
                    if theme not in latest[key]:
                        # Another window reset the profile. Keep only the local
                        # edits, without reactivating the old private image.
                        latest[key][theme] = dict({field: latest[field] for field in WALLPAPER_FIELDS},
                                                  enabled=False)
                    # Both windows can enable a new profile from the shared image.
                    # A copied default must not undo the other window's edits.
                    before = old.get(theme, self._saved)
                    for field, setting in profile.items():
                        if before.get(field) != setting:
                            latest[key][theme][field] = setting
            else:
                latest[key] = value
        if self.themeId == CUSTOM_THEME and self._saved["themeId"] != CUSTOM_THEME:
            latest["customBaseTheme"] = self.customBaseTheme
        return latest

    @Slot()
    def save(self):
        if not self._dirty or self.path is None: return
        self._timer.stop()
        try:
            # A timer save must not block the UI while another instance writes.
            timeout = 0 if self.sender() is self._timer else 250
            with settings_lock(self.path, "另一窗口正在保存设置", timeout=timeout):
                local = self._read_preferences()
                linked = self.portable and self.portable.connected
                if linked:
                    # Geometry and wallpaper paths belong to this computer. Keep the local theme intact.
                    current = self.portable.preferences(self._values)
                    merged = self._merge_preferences(deepcopy(local) | current)
                    if current != self.portable.preferences(self._saved):
                        self.portable.save_appearance(current)
                    merged.update(self.portable.preferences(local))
                else:
                    merged = self._merge_preferences(local)
                if not linked or merged != local:
                    data = json.dumps(merged, ensure_ascii=False, indent=2).encode('utf-8')
                    write_atomic(self.path, data)
            self._saved = deepcopy(self._values)
            self._replacements.clear()
            self._dirty = False
            self._lock_retries = 0
            self._save_error = self._error_detail = ""
            self._message = '设置已保存'
        except BlockingIOError:
            if self._lock_retries < 3:
                self._lock_retries += 1
                self._timer.start()
                return
            self._save_error = "保存失败：设置正在使用"
            self._error_detail = ""
        except (ValueError, TypeError, OverflowError, RecursionError):
            self._save_error = "保存失败：设置文件格式无效"
            self._error_detail = ""
        except OSError as error:
            self._save_error = "保存失败：请检查文件权限和可用空间"
            self._error_detail = str(error)
        self.changed.emit()

    def apply_window_mask(self, window):
        # Integer HRGNs cut off Qt's partially transparent antialias pixels.
        # With native backdrop/shadow disabled, the QML alpha mask is sufficient.
        if not window.mask().isEmpty():window.setMask(QRegion())

    def attach_window(self, window):
        self._chrome_timer=QTimer(self)
        self._chrome_timer.setSingleShot(True)
        self._chrome_timer.timeout.connect(lambda:self.apply_backdrop(window))
        for signal in (window.widthChanged,window.heightChanged,window.visibilityChanged,window.screenChanged,window.opacityChanged):
            signal.connect(lambda *_:self._chrome_timer.start(0))
        self.backdropChanged.connect(lambda:self._chrome_timer.start(0))
        self.apply_backdrop(window)

    def apply_backdrop(self, window):
        # Glass lighting is rendered inside the QML mask. DWM's full-window
        # backdrop ignores custom alpha corners on affected Windows 11 builds.
        # Suppress both that layer and the separate native rectangular shadow.
        self.apply_window_mask(window)
        try:
            api=ctypes.windll.dwmapi.DwmSetWindowAttribute
            api.argtypes=[ctypes.c_void_p,ctypes.c_uint,ctypes.c_void_p,ctypes.c_uint]
            handle=ctypes.c_void_p(int(window.winId()))
            for attribute,value in ((38,1),(20,1),(33,1),(2,1)):
                data=ctypes.c_int(value)
                api(handle,attribute,ctypes.byref(data),ctypes.sizeof(data))
            border=ctypes.c_uint(0xFFFFFFFE)
            api(handle,34,ctypes.byref(border),ctypes.sizeof(border))
            margins=(ctypes.c_int*4)(0,0,0,0)
            extend=ctypes.windll.dwmapi.DwmExtendFrameIntoClientArea
            extend.argtypes=[ctypes.c_void_p,ctypes.c_void_p]
            extend(handle,ctypes.byref(margins))
        except (AttributeError,OSError):pass
        if self._backdrop_available:
            self._backdrop_available=False
            self.changed.emit()
