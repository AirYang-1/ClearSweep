"""Measure launch, first rendered frame and first inventory in a packaged build."""
import argparse
import json
import os
from pathlib import Path
from statistics import median
import subprocess
from tempfile import mkdtemp
from time import perf_counter


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", nargs="?", type=Path, default=Path("ClearSweep.exe"))
    parser.add_argument("label", nargs="?", default="singlefile")
    parser.add_argument("--output", type=Path, default=Path("startup-verification"))
    parser.add_argument("--offscreen", action="store_true", help="Use the software renderer and suppress the splash")
    parser.add_argument("--check-tls", action="store_true")
    args = parser.parse_args()
    executable = args.executable.resolve(strict=True)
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
        if args.check_tls:
            command.append("--check-tls")
        process = subprocess.run(command, capture_output=True, timeout=60, env=environment)
        if process.returncode or not report.exists():
            raise SystemExit(f"启动测试失败（{process.returncode}）\n{process.stderr.decode('utf-8', 'replace')}")
        data = json.loads(report.read_text(encoding="utf-8"))
        if not data.get("includesBootloader") or not {"pythonStartedMs","firstFrameMs","inventoryReadyMs"} <= data.keys():
            raise SystemExit(f"启动报告缺少首帧或软件清单数据：{report}")
        if not (data.get("readOnlyProbe") and data.get("accountVerified") and data.get("elevated") is False
                and (not data.get("machineHost") or data.get("verifiedHost"))
                and (not args.check_tls or data.get("tlsSupported"))):
            raise SystemExit(f"只读启动核验未通过：{report}")
        if not 0 <= data.get("hostStartedMs",0) <= data["pythonStartedMs"] <= data["firstFrameMs"] <= data["inventoryReadyMs"]:
            raise SystemExit(f"启动时间顺序无效：{report}")
        data["processExitMs"] = round((perf_counter() - origin) * 1000, 1)
        results.append(data)
    keys = ("hostStartedMs", "pythonStartedMs", "feedbackReadyMs", "importsReadyMs", "qmlStartedMs",
            "qmlLoadedMs", "firstFrameMs", "inventoryReadyMs", "processExitMs")
    summary = dict(reportDirectory=str(out), offscreen=environment.get("QT_QPA_PLATFORM")=="offscreen",
                   medianMs={key: median(row[key] for row in results) for key in keys if all(key in row for row in results)},
                   runs=results)
    report = json.dumps(summary, indent=2)
    (out / "summary.json").write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
