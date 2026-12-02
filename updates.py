"""Read public release metadata and open a verified ClearSweep Release page."""
import ctypes
import json
from pathlib import Path
import re

from PySide6.QtCore import QObject, Property, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices

from app_meta import VERSION


REPOSITORY = "AirYang-1/ClearSweep"
LATEST_URL = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
RELEASES_URL = f"https://github.com/{REPOSITORY}/releases"
MAX_RESPONSE = 256 * 1024
VERSION_TAG = re.compile(r"v?(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})")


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
    return f"{words[2] >> 16}.{words[2] & 65535}.{words[3] >> 16}"


def verify_download(filename):
    from hashlib import file_digest
    from urllib.error import HTTPError
    from urllib.request import Request, urlopen

    version = executable_version(filename)
    url = f"{RELEASES_URL}/download/v{version}/SHA256SUMS.txt"
    request = Request(url, headers={"User-Agent": "ClearSweep"})
    try:
        with urlopen(request, timeout=15) as response:
            if not response.geturl().startswith("https://"):
                raise ValueError("校验文件地址无效。")
            manifest = response.read(4096)
    except HTTPError as error:
        if error.code == 404:
            raise ValueError(f"v{version} 暂无公开校验文件。可核对一个已经发布的版本。") from error
        raise
    match = re.fullmatch(rb"([0-9a-f]{64})  ClearSweep\.exe\s*", manifest)
    if not match:
        raise ValueError("官方校验文件格式无效。")
    with Path(filename).open("rb") as stream:
        actual = file_digest(stream, "sha256").hexdigest().encode("ascii")
    if actual != match.group(1):
        raise ValueError(f"该文件与官方 v{version} 的 SHA-256 不一致。")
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

    def __init__(self, parent=None):
        super().__init__(parent)
        self._manager = None
        self._reply = None
        self._version = self._url = ""
        self._status = ""
        self._manual = False

    @Property(str, notify=changed)
    def version(self):
        return self._version

    @Property(str, notify=changed)
    def status(self):
        return self._status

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
        request = QNetworkRequest(QUrl(LATEST_URL))
        request.setRawHeader(b"Accept", b"application/vnd.github+json")
        request.setRawHeader(b"User-Agent", b"ClearSweep")
        request.setAttribute(QNetworkRequest.RedirectPolicyAttribute, QNetworkRequest.ManualRedirectPolicy)
        self._reply = reply = self._manager.get(request)
        reply.setReadBufferSize(MAX_RESPONSE + 1)
        reply.readyRead.connect(self._limit_response)
        reply.finished.connect(self._finished)
        timeout = QTimer(reply)
        timeout.setSingleShot(True)
        timeout.timeout.connect(reply.abort)
        timeout.start(8000)
        self._status = ""
        self.changed.emit()

    @Slot()
    def _limit_response(self):
        if self._reply is not None and self._reply.bytesAvailable() > MAX_RESPONSE:
            self._reply.abort()

    @Slot()
    def _finished(self):
        from PySide6.QtNetwork import QNetworkReply, QNetworkRequest

        reply, self._reply = self._reply, None
        try:
            status = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute)
            if status != 200 or reply.error() != QNetworkReply.NoError or reply.bytesAvailable() > MAX_RESPONSE:
                raise ValueError("GitHub request did not complete")
            self._version, self._url = newest_release(json.loads(bytes(reply.readAll())))
            self._status = "已是最新版本" if self._manual and not self._version else ""
        except (ValueError, TypeError):
            self._status = "检查失败，可稍后重试" if self._manual else ""
        finally:
            reply.deleteLater()
        self.changed.emit()

    @Slot()
    def download(self):
        if self._url and not QDesktopServices.openUrl(QUrl(self._url)):
            self._status = "无法打开浏览器，请检查默认浏览器设置"
            self.changed.emit()
