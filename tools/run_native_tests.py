"""Run native parity tests with an installed C compiler, including MSVC."""
import os
from pathlib import Path
import shutil
import subprocess
import sys


def main():
    command = [sys.executable, "-m", "unittest", "tests.native.test_native_parity", "tests.native.test_extensions"]
    conformance = [sys.executable, "-m", "tools.check_conformance"]
    if any(shutil.which(name) for name in ("clang", "gcc", "cc", "cl")):
        status = subprocess.call(command)
        return status or subprocess.call(conformance)
    if os.name == "nt":
        vswhere = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft Visual Studio/Installer/vswhere.exe"
        if vswhere.is_file():
            result = subprocess.run([str(vswhere), "-latest", "-products", "*", "-requires",
                                     "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
                                     "-property", "installationPath"], capture_output=True, text=True, check=True)
            if result.stdout.strip():
                devcmd = Path(result.stdout.strip()) / "Common7/Tools/VsDevCmd.bat"
                if devcmd.is_file():
                    line = (f'call "{devcmd}" -arch=x64 && "{sys.executable}" -m unittest '
                            f'tests.native.test_native_parity tests.native.test_extensions && '
                            f'"{sys.executable}" -m tools.check_conformance')
                    return subprocess.call(line, shell=True, executable=os.environ.get("COMSPEC", "cmd.exe"))
    print("Compilador C não encontrado.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
