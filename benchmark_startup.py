"""Measure launch, first rendered frame and first inventory in a packaged build."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
from tempfile import mkdtemp
from time import perf_counter
from uuid import uuid4


def check_launch(data, *, tls, compatibility):
    required = ["includesBootloader", "readOnlyProbe", "accountVerified"]
    if tls or compatibility:
        required.append("tlsSupported")
    if compatibility:
        required += ["machineHost", "verifiedHost", "inventoryComplete"]
    if (not isinstance(data, dict) or any(data.get(key) is not True for key in required)
            or data.get("elevated") is not False
            or (compatibility and data.get("qtPlatform") not in ("offscreen", "windows"))
            or (data.get("machineHost") and data.get("verifiedHost") is not True)):
        raise ValueError("只读启动核验未通过")
    keys = ["pythonStartedMs", "firstFrameMs", "inventoryReadyMs"]
    if compatibility or "hostStartedMs" in data:
        keys.insert(0, "hostStartedMs")
    times = [data.get(key) for key in keys]
    if (any(type(t) not in (int,float) or not math.isfinite(t) or t < 0 for t in times)
            or times != sorted(times)):
        raise ValueError("启动计时缺失或顺序无效")


def check_cli(executable, out, environment):
    def run(*args):
        process = subprocess.run([str(executable), *args], capture_output=True, timeout=60,
                                 creationflags=subprocess.CREATE_NO_WINDOW, env=environment)
        if process.returncode:
            raise ValueError(f"命令行检查未通过，退出码 {process.returncode}")
        return process.stdout

    if not run("--list", "--help").startswith(b"ClearSweep --list "):
        raise ValueError("未取得内置命令行帮助")
    # Use a fresh, unguessable search term so the result contains no installed software.
    target = out / "cli.json"
    run("--list", "--category", "apps", "--search", uuid4().hex, "--output", str(target))
    data = json.loads(target.read_text(encoding="utf-8"))
    if (data != {"schema":1,"count":0,"apps":[]} or type(data["schema"]) is not int
            or type(data["count"]) is not int):
        raise ValueError("命令行清单结构或筛选结果异常")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", nargs="?", type=Path, default=Path("ClearSweep.exe"))
    parser.add_argument("label", nargs="?", default="singlefile")
    parser.add_argument("--output", type=Path, default=Path("startup-verification"))
    parser.add_argument("--offscreen", action="store_true", help="Use the software renderer and suppress the splash")
    parser.add_argument("--check-tls", action="store_true")
    parser.add_argument("--compatibility", action="store_true",
                        help="Require a verified single EXE, complete inventory, TLS and CLI. Write a shareable summary.")
    args = parser.parse_args()
    executable = args.executable.resolve(strict=True)
    initial = digest(executable) if args.compatibility else None
    output = args.output.resolve()
    output.mkdir(parents=True,exist_ok=True)
    out = Path(mkdtemp(prefix=Path(args.label).name + "-", dir=output))
    preferences = out / "appearance.json"
    environment = dict(os.environ, CLEARSWEEP_APPEARANCE_FILE=str(preferences))
    for key in ("CLEARSWEEP_START_TICKS", "CLEARSWEEP_HOST"):
        environment.pop(key, None)
    for name in ("LOCALAPPDATA", "APPDATA", "TEMP", "QML_DISK_CACHE_PATH"):
        folder = out / name
        folder.mkdir()
        environment[name] = str(folder)
    environment["TMP"] = environment["TEMP"]
    if args.offscreen:
        environment.update(QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software",
                           PYINSTALLER_SUPPRESS_SPLASH_SCREEN="1")
    results = []
    for index in range(3):
        report = out / f"launch-{index + 1}.json"
        origin = perf_counter()
        command = [str(executable), "--appearance-file", str(preferences), "--startup-report", str(report),
                   "--launch-clock", str(origin), "--exit-after-startup", "--probe-privileges"]
        if args.check_tls or args.compatibility:
            command.append("--check-tls")
        process = subprocess.run(command, capture_output=True, timeout=60, env=environment)
        if process.returncode or not report.exists():
            raise SystemExit(f"启动测试失败（{process.returncode}）\n{process.stderr.decode('utf-8', 'replace')}")
        data = json.loads(report.read_text(encoding="utf-8"))
        try:
            check_launch(data, tls=args.check_tls, compatibility=args.compatibility)
        except ValueError as error:
            raise SystemExit(f"{error} · {report}") from error
        data["processExitMs"] = round((perf_counter() - origin) * 1000, 1)
        results.append(data)
    keys = ("hostStartedMs", "pythonStartedMs", "feedbackReadyMs", "importsReadyMs", "qmlStartedMs",
            "qmlLoadedMs", "firstFrameMs", "inventoryReadyMs", "processExitMs")
    summary = dict(reportDirectory=str(out), offscreen=environment.get("QT_QPA_PLATFORM")=="offscreen",
                   medianMs={key: median(row[key] for row in results) for key in keys if all(key in row for row in results)},
                   runs=results)
    if args.compatibility:
        if any(row["qtPlatform"] != ("offscreen" if summary["offscreen"] else "windows") for row in results):
            raise SystemExit("实际 Qt 平台与测试模式不一致。")
        try:
            check_cli(executable, out, environment)
        except (ValueError, OSError, subprocess.TimeoutExpired) as error:
            raise SystemExit("单文件命令行核验未通过。") from error
        if digest(executable) != initial:
            raise SystemExit("测试期间单文件已变化，请重新核对。")
        machine = platform.machine().lower()
        # Only include explicit, checked fields. Never copy paths, process output or raw reports.
        elapsed = {key:summary["medianMs"][key] for key in ("hostStartedMs","firstFrameMs","inventoryReadyMs")}
        evidence = dict(schema=1, sha256=initial, windowsBuild=sys.getwindowsversion().build,
                        machine=machine if machine in ("amd64","arm64","x86") else "unknown",
                        offscreen=summary["offscreen"], launches=len(results), medianMs=elapsed,
                        elevated=False, accountVerified=True, verifiedHost=True, inventoryComplete=True, tlsSupported=True,
                        cliHelp=True, cliFilteredExport=True, uacTested=False, visualReview=False)
        (out / "compatibility.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    report = json.dumps(summary, indent=2)
    (out / "summary.json").write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
