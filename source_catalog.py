"""Reviewed vendor destinations. Only stable curated IDs may travel in a setup list."""
from dataclasses import dataclass
import ctypes as ct
from ctypes import wintypes as w
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit
import winreg

from desktop_account import require_account
from pinned_paths import directory, pin

REVIEWED="2026-12-27"
GROUPS={"all":"全部","office":"文档与阅读","media":"影音","creative":"图像与设计",
        "browser":"浏览器","developer":"开发工具","utilities":"实用工具"}
BAD_EXTENSION="请输入一种扩展名，例如 .pdf。"
UNAVAILABLE="部分关联无法读取。可在 Windows 默认应用中核对。"
NO_OPEN="无法打开此官网，请核对浏览器设置。"
BAD_LIST="请选择由 ClearSweep 导出的装机清单。未知软件、重复项目或附加命令均不接受。"
BAD_PATH="请选择本机的普通 JSON 文件，避开程序数据、便携配置和链接目录。"
NEW_NAME="请使用新的文件名，已有清单不会被覆盖。"
CHANGED="装机清单已变化，请重新预览。"
MAX_LIST=16384


@dataclass(frozen=True)
class Product:
    key: str
    title: str
    group: str
    summary: str
    formats: str
    icon: str
    aliases: str
    website: str

    @property
    def extensions(self):
        return ["."+x for x in self.formats.split()]

    def card(self):
        return dict(key=self.key,title=self.title,group=self.group,category=GROUPS[self.group],
                    summary=self.summary,extensions=self.extensions,icon=self.icon,aliases=self.aliases,
                    host=urlsplit(self.website).hostname,website=self.website,reviewed=REVIEWED)


CATALOG=(
    Product("zip","7-Zip","utilities","压缩与解压常见归档格式","7z zip rar tar gz bz2 xz iso cab wim tgz","file","7zip 归档 压缩包 解压",
            "https://www.7-zip.org/download.html"),
    Product("pdf","SumatraPDF","office","轻量阅读 PDF 和电子书","pdf epub mobi cbz cbr djvu xps","file","Sumatra PDF 电子书 漫画",
            "https://www.sumatrapdfreader.org/download-free-pdf-viewer"),
    Product("office","LibreOffice","office","编辑文档、表格和演示文稿","odt ods odp doc docx xls xlsx ppt pptx csv rtf","apps","Writer Calc Impress 文档 表格 幻灯片",
            "https://www.libreoffice.org/download/download-libreoffice/"),
    Product("vlc","VLC media player","media","播放本地视频和音频","mp4 mkv mov webm avi flac ogg mp3 wav m4v wmv","pulse","VideoLAN 播放器",
            "https://www.videolan.org/vlc/download-windows.html"),
    Product("audacity","Audacity","media","录音与多轨音频编辑","aup3 wav mp3 aiff flac ogg","pulse","音频 剪辑",
            "https://www.audacityteam.org/download/windows/"),
    Product("krita","Krita","creative","数字绘画与分层图像编辑","kra ora psd png jpg jpeg","sparkles","绘画 插画 画图",
            "https://krita.org/en/download/"),
    Product("inkscape","Inkscape","creative","设计和编辑 SVG 矢量图","svg svgz","layers","illustration 向量图 矢量图",
            "https://inkscape.org/release/"),
    Product("gimp","GIMP","creative","照片处理与图层合成","xcf png jpg jpeg tiff tif webp psd bmp","layers","photos 图片 修图",
            "https://www.gimp.org/downloads/"),
    Product("paintnet","paint.net","creative","Windows 位图编辑","pdn png jpg jpeg bmp gif tiff tif","sparkles","图片 画图",
            "https://www.getpaint.net/download.html"),
    Product("notepad","Notepad++","developer","编辑文本、日志和配置文件","txt log md json xml ini csv yaml yml html css","file","NPP 编辑器 记事本",
            "https://notepad-plus-plus.org/downloads/"),
    Product("vscode","Visual Studio Code","developer","编辑代码和项目文件","json md txt py ts cpp cs rs xml html css yaml yml toml","chip","VSCode 编程 代码",
            "https://code.visualstudio.com/download"),
    Product("git","Git for Windows","developer","本机版本控制与 Git 工具","","layers","git bash 版本控制",
            "https://git-scm.com/install/windows"),
    Product("windowsTerminal","Windows Terminal","developer","多标签命令行终端","","chip","微软 终端 terminal",
            "https://learn.microsoft.com/en-us/windows/terminal/install"),
    Product("firefox","Firefox","browser","网页浏览与本地网页预览","htm html xhtml svg webp pdf avif","external","Mozilla 浏览器 火狐",
            "https://www.mozilla.org/en-US/firefox/all/desktop-release/"),
    Product("powertoys","Microsoft PowerToys","utilities","Windows 桌面效率工具","","settings","微软 utilities 效率 窗口布局",
            "https://learn.microsoft.com/en-us/windows/powertoys/install"),
)
BY_ID={item.key:item for item in CATALOG}


def extension(text):
    value=text.strip().removeprefix(".") if type(text) is str else ""
    if not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_+-]{0,31}",value):
        raise ValueError(BAD_EXTENSION)
    return "."+value.lower()


def file_extension(filename):
    # The query never receives the selected document, its name, or its folder.
    return extension(Path(filename).suffix)


def suggested(value):
    ext=extension(value)
    return [item.key for item in CATALOG if ext in item.extensions]


# shlwapi.h ASSOCF_NOTRUNCATE | ASSOCF_NOFIXUPS | ASSOCF_INIT_IGNOREUNKNOWN.
# No ASSOCF_VERIFY, command or icon query. Never launch a handler.
_query=ct.WinDLL("shlwapi",use_last_error=True).AssocQueryStringW
_query.argtypes=[w.DWORD,w.DWORD,w.LPCWSTR,w.LPCWSTR,w.LPWSTR,ct.POINTER(w.DWORD)]
_query.restype=w.LONG
PROGID,EXECUTABLE,FRIENDLY=20,2,4
_enum=ct.WinDLL("advapi32",use_last_error=True).RegEnumValueW
_enum.argtypes=[w.HKEY,w.DWORD,w.LPWSTR,ct.POINTER(w.DWORD),w.LPVOID,w.LPVOID,w.LPVOID,w.LPVOID]
_enum.restype=w.LONG


def _text(value):
    return (isinstance(value,str) and 0<len(value)<=512 and value.isprintable() and value.strip()==value)


def _assoc(ext,kind):
    size=w.DWORD(4096)
    result=ct.create_unicode_buffer(size.value)
    hr=_query(0x520,kind,ext,None,result,ct.byref(size))&0xffffffff
    if hr==0x80070483:  # ERROR_NO_ASSOCIATION
        return ""
    if hr or not _text(result.value):
        raise OSError(UNAVAILABLE)
    return result.value


def _registered(ext):
    # Read association names only, not OpenWithList history, recent files or shell commands.
    names={}
    limited=False
    for hive,key in ((winreg.HKEY_CLASSES_ROOT,ext+r"\OpenWithProgids"),
                     (winreg.HKEY_CURRENT_USER,r"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts"+"\\"+ext+r"\OpenWithProgids")):
        try:
            with winreg.OpenKey(hive,key,0,winreg.KEY_QUERY_VALUE) as opened:
                count=winreg.QueryInfoKey(opened)[1]
                limited|=count>64
                for index in range(min(count,64)):
                    buffer=ct.create_unicode_buffer(513)
                    size=w.DWORD(len(buffer))
                    if _enum(int(opened),index,buffer,ct.byref(size),None,None,None,None):
                        limited=True
                        continue
                    name=buffer.value
                    if _text(name):
                        names.setdefault(name.casefold(),name)
        except FileNotFoundError:
            pass
        except OSError:
            limited=True
    return names,limited


def query(value,sid):
    ext=extension(value)
    require_account(sid)
    program=executable=identity=""
    limited=False
    try:
        identity=_assoc(ext,PROGID)
        if identity:
            executable=_assoc(ext,EXECUTABLE)
            if re.fullmatch(r"[a-zA-Z]:\\[^:*?\"<>|]+\.exe",executable,flags=re.I):
                program=_assoc(ext,FRIENDLY)
            else:
                executable=""
    except OSError:
        limited=True
    registered,partial=_registered(ext)
    registered.pop(identity.casefold(),None)
    require_account(sid)
    return dict(extension=ext,default=program,executable=Path(executable).name if executable else "",
                identifier=identity,others=sorted(registered.values(),key=str.casefold),
                partial=limited or partial)


def _checked(filename,root):
    path=Path(filename)
    if (not path.is_absolute() or len(path.drive)!=2 or len(str(path))>240 or path.suffix.lower()!=".json"
            or path.is_relative_to(root) or any(s in ("..",".") or os.path.isreserved(s)
                or s.casefold()=="clearsweep.profile" or s!=s.rstrip(" .") for s in path.parts[1:])
            or ct.windll.kernel32.GetDriveTypeW(ct.c_wchar_p(path.anchor)) not in (2,3)):
        raise ValueError(BAD_PATH)
    return path


def _items(items):
    if (type(items) is not list or not 0<len(items)<=len(CATALOG)
            or any(type(k) is not str or k not in BY_ID for k in items) or len(set(items))!=len(items)):
        raise ValueError(BAD_LIST)
    return tuple(items)


def _pairs(items):
    result=dict(items)
    if len(result)!=len(items):
        raise ValueError(BAD_LIST)
    return result


def load_plan(filename,root,sid):
    path=_checked(filename,root)
    require_account(sid)
    with directory(path.parent,invalid=BAD_PATH),pin(path,False,invalid=BAD_PATH) as stream:
        if os.fstat(stream.fileno()).st_nlink!=1:
            raise ValueError(BAD_PATH)
        data=stream.read(MAX_LIST+1)
    require_account(sid)
    if len(data)>MAX_LIST:
        raise ValueError(BAD_LIST)
    try:
        doc=json.loads(data.decode("utf-8-sig"),object_pairs_hook=_pairs)
    except (ValueError,RecursionError):
        raise ValueError(BAD_LIST) from None
    if (type(doc) is not dict or set(doc)!={"format","version","items"}
            or doc["format"]!="ClearSweep.SetupList" or type(doc["version"]) is not int or doc["version"]!=1):
        raise ValueError(BAD_LIST)
    return _items(doc["items"]),data


def export_plan(filename,root,sid,items):
    data=json.dumps(dict(format="ClearSweep.SetupList",version=1,items=_items(items)),indent=2).encode("utf-8")
    path=_checked(filename,root)
    require_account(sid)
    with directory(path.parent,invalid=BAD_PATH):
        require_account(sid)
        try:
            with path.open("xb") as stream:
                if stream.write(data)!=len(data):
                    raise OSError()
        except FileExistsError:
            raise ValueError(NEW_NAME) from None
        with pin(path,False,invalid=BAD_PATH) as stream:
            if stream.read(MAX_LIST+1)!=data:
                raise OSError()
    return path
