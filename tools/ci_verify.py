"""Run tests and verify the wheel on the current operating system."""
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(command, cwd=ROOT):
    subprocess.run([str(x) for x in command], cwd=cwd, check=True, timeout=600)


def main():
    report = {"platform": platform.platform(), "python": platform.python_version(),
              "status": "failed"}
    started = time.monotonic()
    try:
        run([sys.executable, "-m", "unittest", "discover", "-v"])
        report["tests"] = "passed"
        with tempfile.TemporaryDirectory(prefix=".mini-ci-", dir=ROOT.parent) as tmp:
            tmp = Path(tmp)
            run([sys.executable, "-m", "pip", "wheel", ".", "--no-index", "--no-deps",
                 "--no-build-isolation", "-w", tmp])
            wheel = next(tmp.glob("*.whl"))
            run([sys.executable, "-m", "venv", tmp / "venv"])
            scripts = tmp / "venv" / ("Scripts" if os.name == "nt" else "bin")
            python = scripts / ("python.exe" if os.name == "nt" else "python")
            mini = scripts / ("mini.exe" if os.name == "nt" else "mini")
            run([python, "-m", "pip", "install", "--no-index", "--no-deps", wheel], cwd=tmp)
            run([mini, "--version"], cwd=tmp)
            sample = tmp / "sample.mini"
            sample.write_text('fn double(n: int) -> int { return n * 2 }\n'
                              'print(unwrap(Ok(parallel_map("double", [21])[0])))', encoding="utf-8")
            output = subprocess.check_output([str(mini), "run", str(sample)], cwd=tmp,
                                             text=True, timeout=30)
            if output.strip() != "42":
                raise ValueError("Resultado inesperado do wheel")
            report["wheel"] = "passed"
        report["status"] = "passed"
    finally:
        report["seconds"] = round(time.monotonic() - started, 3)
        destination = ROOT / "reports" / "ci" / "ci-report.json"
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
