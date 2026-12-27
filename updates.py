"""Read public release metadata and open a verified ClearSweep Release page."""
import ctypes
import json
from pathlib import Path
import re

from PySide6.QtCore import QObject, Property, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices

from app_meta import DEV_MARKER, VERSION, running_build


REPOSITORY = "AirYang-1/ClearSweep"
LATEST_URL = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
RELEASES_URL = f"https://github.com/{REPOSITORY}/releases"
MAX_RESPONSE = 256 * 1024
MAX_MANIFEST = 4096
DEVELOPMENT_FILE = "所选 EXE 标记为开发版，未进行官方校验。请选择从 GitHub Releases 下载的正式版。"
VERSION_TAG = re.compile(r"v?(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})")


def github_http_failure(status, rate_limit_remaining=""):
    if status == 429 or (status == 403 and rate_limit_remaining == "0"):
        return "GitHub 查询次数已达上限，请稍后重试。"
    if 500 <= status <= 599:
        return "GitHub 服务暂不可用，请稍后重试。"
    return f"GitHub 请求失败（HTTP {status}），请稍后重试。"


def executable_version(filename):
    library = ctypes.windll.version
    size = library.GetFileVersionInfoSizeW(str(filename), None)
    if not 52 <= size <= 1024 * 1024:
        raise ValueError("该 EXE 没有可读取的产品版本。")
    data = ctypes.create_string_buffer(size)
    if not library.GetFileVersionInfoW(str(filename), 0, size, data):
        raise ValueError("无法读取 EXE 版本。")
    value, length = ctypes.c_void_p(), ctypes.c_uint()
    if not library.VerQueryValueW(data, "\\", ctypes.byref(value), ctypes.byref(length)) or length.value < 52:
        raise ValueError("EXE 版本信息不完整。")
    words = ctypes.cast(value, ctypes.POINTER(ctypes.c_uint32 * 13)).contents
    if words[0] != 0xFEEF04BD:
        raise ValueError("EXE 版本信息无效。")
    if words[6] & words[7] & 0x08:  # VS_FF_PRIVATEBUILD. Never treat a marker as proof of a match.
        marker = ctypes.c_void_p()
        field = r"\StringFileInfo\080404B0\PrivateBuild"
        if (library.VerQueryValueW(data, field, ctypes.byref(marker), ctypes.byref(length))
                and length.value == len(DEV_MARKER) + 1
                and ctypes.wstring_at(marker, len(DEV_MARKER)) == DEV_MARKER):
            raise ValueError(DEVELOPMENT_FILE)
    return f"{words[2] >> 16}.{words[2] & 65535}.{words[3] >> 16}"


def verify_download(filename):
    from hashlib import file_digest
    from http.client import HTTPException
    from urllib.error import HTTPError, URLError
    from urllib.request import Request, urlopen

    path = Path(filename)
    if not path.is_file():
        raise ValueError("无法找到所选 EXE，请重新选择文件。")
    version = executable_version(path)
    url = f"{RELEASES_URL}/download/v{version}/SHA256SUMS.txt"
    request = Request(url, headers={"User-Agent": "ClearSweep"})
    try:
        with urlopen(request, timeout=15) as response:
            if not response.geturl().startswith("https://"):
                raise ValueError("校验文件地址无效。")
            manifest = response.read(MAX_MANIFEST + 1)
    except HTTPError as error:
        if error.code == 404:
            raise ValueError(f"v{version} 暂无公开校验文件。可核对一个已经发布的版本。") from error
        remaining = error.headers.get("X-RateLimit-Remaining", "") if error.headers is not None else ""
        raise ValueError(github_http_failure(error.code, remaining)) from error
    except TimeoutError as error:
        raise ValueError("获取官方校验文件超时，请稍后重试。") from error
    except URLError as error:
        if isinstance(error.reason, TimeoutError):
            raise ValueError("获取官方校验文件超时，请稍后重试。") from error
        raise ValueError("无法连接 GitHub，请检查网络后重新校验。") from error
    except (OSError, HTTPException) as error:
        raise ValueError("官方校验文件下载中断，请检查网络后重试。") from error
    match = re.fullmatch(rb"([0-9a-f]{64})  ClearSweep\.exe\s*", manifest)
    if len(manifest) > MAX_MANIFEST or not match:
        raise ValueError("官方校验文件格式无效，请稍后重试。")
    try:
        with path.open("rb") as stream:
            actual = file_digest(stream, "sha256").hexdigest().encode("ascii")
    except OSError as error:
        raise ValueError("无法读取所选 EXE，请检查文件位置和读取权限后重试。") from error
    if actual != match.group(1):
        raise ValueError(f"该文件与官方 v{version} 的 SHA-256 不一致。自行构建的文件可能不同。请从官方发布页重新下载后校验。")
    return f"SHA-256 与官方 v{version} 发布文件一致。"


def newest_release(payload, installed=VERSION):
    if not isinstance(payload, dict):
        raise ValueError("Invalid release response")
    if payload.get("draft") is not False or payload.get("prerelease") is not False:
        raise ValueError("Expected a published stable release")
    tag = payload.get("tag_name")
    match = VERSION_TAG.fullmatch(tag) if isinstance(tag, str) else None
    if not match:
        raise ValueError("Invalid version tag")
    if tuple(map(int, match.groups())) <= tuple(map(int, installed.split("."))):
        return "", ""
    assets = payload.get("assets")
    if not isinstance(assets, list) or not any(
        isinstance(asset, dict) and asset.get("name") == "ClearSweep.exe"
        and asset.get("state") == "uploaded" and type(asset.get("size")) is int
        and asset["size"] > 0 for asset in assets
    ):
        raise ValueError("Release has no downloadable ClearSweep.exe")
    # Construct the URL from our fixed repository and the validated tag.
    return ".".join(match.groups()), f"{RELEASES_URL}/tag/{tag}"


class Updates(QObject):
    changed = Signal()

    def __init__(self, parent=None, *, channel=None):
        super().__init__(parent)
        self._channel = channel or running_build()["channel"]
        self._manager = None
        self._reply = None
        self._timeout = None
        self._version = self._url = ""
        self._status = ""
        self._manual = False
        self._request_issue = ""

    @Property(str, notify=changed)
    def version(self):
        return self._version

    @Property(str, notify=changed)
    def status(self):
        return self._status

    @Property(str, notify=changed)
    def sidebarStatus(self):
        return self._status if self._manual else ""

    @Property(bool, notify=changed)
    def checking(self):
        return self._reply is not None

    @Slot()
    def check(self):
        self._start(manual=True)

    @Slot()
    def checkOnStartup(self):
        self._start(manual=False)

    def _start(self, *, manual):
        if self.checking:
            return
        from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest

        if self._manager is None:
            self._manager = QNetworkAccessManager(self)
        self._manual = manual
        self._request_issue = ""
        request = QNetworkRequest(QUrl(LATEST_URL))
        request.setRawHeader(b"Accept", b"application/vnd.github+json")
        request.setRawHeader(b"User-Agent", b"ClearSweep")
        request.setAttribute(QNetworkRequest.RedirectPolicyAttribute, QNetworkRequest.ManualRedirectPolicy)
        self._reply = reply = self._manager.get(request)
        reply.setReadBufferSize(MAX_RESPONSE + 1)
        reply.readyRead.connect(self._limit_response)
        reply.finished.connect(self._finished)
        # Use a bound slot. A closure keeping the reply and its owner alive can
        # release the network manager from inside deferred reply destruction.
        self._timeout = timeout = QTimer(reply)
        timeout.setSingleShot(True)
        timeout.timeout.connect(self._timed_out)
        timeout.start(8000)
        self._status = ""
        self.changed.emit()

    @Slot()
    def _timed_out(self):
        if self._reply is not None and self.sender() is self._timeout:
            self._abort(self._reply, "检查更新超时，请稍后重试。")

    @Slot()
    def _limit_response(self):
        if self._reply is not None and self._reply.bytesAvailable() > MAX_RESPONSE:
            self._abort(self._reply, "GitHub 返回的版本信息过大，请稍后重试。")

    def _abort(self, reply, issue):
        if self._reply is reply:
            self._request_issue = issue
            reply.abort()

    @Slot()
    def _finished(self):
        from PySide6.QtNetwork import QNetworkReply, QNetworkRequest

        if self._timeout is not None:
            self._timeout.stop()
            self._timeout = None
        reply, self._reply = self._reply, None
        try:
            status = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute)
            error = reply.error()
            if self._request_issue:
                self._status = self._request_issue
            elif error == QNetworkReply.NetworkError.TimeoutError:
                self._status = "检查更新超时，请稍后重试。"
            elif error == QNetworkReply.NetworkError.SslHandshakeFailedError:
                self._status = "无法建立 GitHub 安全连接，请检查系统时间和网络后重试。"
            elif status is None:
                self._status = "无法连接 GitHub，请检查网络后重试。"
            elif status == 404:
                self._status = "GitHub 暂无可用的正式版本，请稍后重试。"
            elif status != 200:
                remaining = ""
                if status == 403:
                    header = bytes(reply.rawHeader("X-RateLimit-Remaining"))
                    remaining = header.decode("ascii", errors="replace").strip()
                self._status = github_http_failure(status, remaining)
            elif error != QNetworkReply.NetworkError.NoError:
                self._status = "GitHub 连接中断，请检查网络后重试。"
            elif reply.bytesAvailable() > MAX_RESPONSE:
                self._status = "GitHub 返回的版本信息过大，请稍后重试。"
            else:
                self._version, self._url = newest_release(json.loads(bytes(reply.readAll())))
                self._status = "" if self._version else (
                    "已是最新版本" if self._channel == "release" else "没有更高版本的正式发行包")
        except (ValueError, TypeError, RecursionError):
            self._status = "GitHub 返回的版本信息无效，请稍后重试。"
        finally:
            reply.deleteLater()
        self.changed.emit()

    @Slot()
    def download(self):
        if self._url and not QDesktopServices.openUrl(QUrl(self._url)):
            self._manual = True
            self._status = "无法打开浏览器，请检查默认浏览器设置"
            self.changed.emit()
