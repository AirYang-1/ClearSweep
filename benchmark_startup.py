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
    parser.add_argument("executable", nargs="?", type=Path, default=Path("qt-dist/ClearSweep.StartupBench.exe"))
    parser.add_argument("label", nargs="?", default="singlefile")
    parser.add_argument("--check-tls", action="store_true")
    args = parser.parse_args()
    executable = args.executable.resolve(strict=True)
    output = Path.cwd() / "startup-verification"
    output.mkdir(exist_ok=True)
    out = Path(mkdtemp(prefix=Path(args.label).name + "-", dir=output))
    preferences = out / "appearance.json"
    environment = dict(os.environ, CLEARSWEEP_APPEARANCE_FILE=str(preferences))
    results = []
    for index in range(3):
        report = out / f"launch-{index + 1}.json"
        origin = perf_counter()
        command = [str(executable), "--appearance-file", str(preferences), "--startup-report", str(report),
                   "--launch-clock", str(origin), "--exit-after-startup"]
        if args.check_tls:
            command.append("--check-tls")
        process = subprocess.run(command, capture_output=True, timeout=60, env=environment)
        if process.returncode or not report.exists():
            raise SystemExit(f"启动测试失败（{process.returncode}）\n{process.stderr.decode('utf-8', 'replace')}")
        data = json.loads(report.read_text(encoding="utf-8"))
        if not data.get("includesBootloader") or not {"firstFrameMs", "inventoryReadyMs"} <= data.keys():
            raise SystemExit(f"启动报告缺少首帧或软件清单数据：{report}")
        data["processExitMs"] = round((perf_counter() - origin) * 1000, 1)
        results.append(data)
    keys = ("pythonStartedMs", "firstFrameMs", "inventoryReadyMs")
    summary = dict(reportDirectory=str(out), medianMs={key: median(row[key] for row in results) for key in keys},
                   runs=results)
    report = json.dumps(summary, indent=2)
    (out / "summary.json").write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
