"""Stamp the channel separately from the numeric version used for updates."""
import argparse
import json
from pathlib import Path
import re
import subprocess
from app_meta import BUILD_FILE, DEV_MARKER, VERSION


def identity(root, release=False):
    revision, dirty = "", False
    if (root / ".git").exists():
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=root, timeout=6,
                                           stderr=subprocess.DEVNULL).strip()
        try:
            value = git("rev-parse", "--verify", "HEAD")
            if re.fullmatch(b"[0-9a-f]{40}|[0-9a-f]{64}", value):
                dirty = bool(git("status", "--porcelain", "--untracked-files=no"))
                revision = value.decode("ascii")
        except (OSError, subprocess.SubprocessError):
            pass  # Building a source archive or building without Git is supported.
    return dict(version=VERSION, channel="release" if release else "development",
                revision=revision, dirty=dirty)


def resource_text(info):
    parts = tuple(map(int, VERSION.split('.'))) + (0,)
    dev = info["channel"] == "development"
    flags = 0x0a if dev else 0  # VS_FF_PRERELEASE and VS_FF_PRIVATEBUILD
    extra = f"StringStruct('PrivateBuild','{DEV_MARKER}')," if dev else ""
    commit = info["revision"][:10] + ("+" if info["dirty"] else "")
    return f'''VSVersionInfo(
  ffi=FixedFileInfo(filevers={parts!r},prodvers={parts!r},mask=0x3f,flags={flags},OS=0x40004,fileType=0x1,subtype=0x0,date=(0,0)),
  kids=[StringFileInfo([StringTable('080404B0',[
    StringStruct('CompanyName','ClearSweep'),
    StringStruct('FileDescription','ClearSweep 软件管理{" · 开发版" if dev else ""}'),
    StringStruct('Comments','{info["channel"]} {commit}'),
    {extra}
    StringStruct('FileVersion','{VERSION}.0'),
    StringStruct('InternalName','ClearSweep'),
    StringStruct('OriginalFilename','ClearSweep.exe'),
    StringStruct('ProductName','ClearSweep'),
    StringStruct('ProductVersion','{VERSION}')
  ])]),VarFileInfo([VarStruct('Translation',[0x0804,1200])])]
)
'''


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--release", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    build = identity(root, args.release)
    (root / BUILD_FILE).write_text(json.dumps(build, sort_keys=True), encoding="utf-8")
    (root / "version_info.txt").write_text(resource_text(build), encoding="utf-8")
    print("ClearSweep", build)
