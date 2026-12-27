"""State and validation for the shared in-window Qt Quick file picker."""
import ctypes
import os
from pathlib import Path

from PySide6.QtCore import QObject, Property, QStandardPaths, QUrl, Signal, Slot


class FilePicker(QObject):
    changed = Signal()
    requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._callback = None
        self._mode = ""
        self._title = ""
        self._extension = ""
        self._extensions = ()
        self._filename = ""
        self._folder = Path.home()
        self._shortcuts = []
        self._notice = ""
        self._overwrite = None

    @Property(bool, notify=changed)
    def active(self):
        return self._callback is not None

    @Property(str, notify=changed)
    def mode(self):
        return self._mode

    @Property(str, notify=changed)
    def title(self):
        return self._title

    @Property(str, notify=changed)
    def filename(self):
        return self._filename

    @Property(str, notify=changed)
    def extension(self):
        return self._extension

    @Property("QStringList", notify=changed)
    def nameFilters(self):
        return ["*" + suffix for suffix in self._extensions] or ["*"]

    @Property(str, notify=changed)
    def folder(self):
        return str(self._folder)

    @Property(QUrl, notify=changed)
    def folderUrl(self):
        return QUrl.fromLocalFile(str(self._folder))

    @Property(bool, notify=changed)
    def canGoUp(self):
        return self._folder.parent != self._folder

    @Property("QVariantList", notify=changed)
    def shortcuts(self):
        return self._shortcuts

    @Property(str, notify=changed)
    def notice(self):
        return self._notice

    @Property(bool, notify=changed)
    def overwriting(self):
        return self._overwrite is not None

    def request(self, mode, title, callback, *, extension="", extensions=(), filename="", folder="", exists_notice=""):
        if self.active:
            return
        desktop = QStandardPaths.writableLocation(QStandardPaths.DesktopLocation)
        documents = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
        downloads = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
        locations = [("主文件夹", str(Path.home())), ("桌面", desktop), ("文档", documents), ("下载", downloads)]
        if os.name == "nt":
            locations.extend((drive[:2], drive) for drive in os.listdrives()
                             if ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(drive)) in (2, 3, 5, 6))
        self._shortcuts = [dict(label=label, path=path) for label, path in locations if path]
        self._mode, self._title = mode, title
        self._exists_notice = exists_notice
        self._extension, self._filename = extension, filename
        self._extensions = tuple(extensions) if mode == "open" and extensions else ((extension,) if extension else ())
        self._notice = ""
        self._overwrite = None
        start = Path(folder) if folder else self._folder
        if start.is_absolute() and start.is_dir():
            self._folder = start
        else:
            self._folder = Path.home()
        self._callback = callback
        self.changed.emit()
        self.requested.emit()

    @Slot(str)
    def browse(self, address):
        try:
            submitted = Path(address.strip().strip('"'))
            if not submitted.is_absolute() or not submitted.is_dir():
                raise ValueError("请选择可访问的目录。")
            self._folder = submitted
            self._notice = ""
            self._overwrite = None
            if self._mode == "open":
                self._filename = ""
        except (OSError, ValueError) as error:
            self._notice = str(error)
        self.changed.emit()

    @Slot()
    def up(self):
        if self.canGoUp:
            self.browse(str(self._folder.parent))

    @Slot()
    def cancel(self):
        self._callback = None
        self._overwrite = None
        self.changed.emit()

    @Slot(str)
    def accept(self, filename):
        if not self.active:
            return
        try:
            if self._mode == "folder":
                target = self._folder
                if not target.is_dir():
                    raise ValueError("当前目录已不可访问。")
            else:
                name = filename.strip().strip('"')
                if not name:
                    raise ValueError("请输入文件名。")
                target = Path(name)
                if not target.is_absolute():
                    if target.name != name:
                        raise ValueError("请输入文件名，或粘贴完整文件路径。")
                    target = self._folder / name
                if self._extension and not target.suffix and self._mode == "save":
                    target = target.with_suffix(self._extension)
                if self._extensions and target.suffix.lower() not in self._extensions:
                    raise ValueError(f"请选择 {' 或 '.join(self._extensions)} 文件。")
                if os.name == "nt" and os.path.isreserved(target.name):
                    raise ValueError("该文件名被 Windows 保留。")
                if self._mode == "open":
                    if not target.is_file():
                        raise ValueError("找不到所选文件。")
                else:
                    if not target.parent.is_dir() or target.is_dir() or target.is_symlink():
                        raise ValueError("请选择有效的保存路径。")
                    if target.exists() and target != self._overwrite:
                        if self._exists_notice:
                            raise ValueError(self._exists_notice)
                        self._overwrite = target
                        self._notice = f"文件「{target.name}」已存在。确认替换？"
                        self.changed.emit()
                        return
            callback = self._callback
            self.cancel()
            callback(str(target))
        except (OSError, ValueError) as error:
            self._notice = str(error)
            self.changed.emit()

    @Slot()
    def resetOverwrite(self):
        if self._overwrite is not None:
            self._overwrite = None
            self._notice = ""
            self.changed.emit()
