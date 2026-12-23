"""Run native parity tests with an installed C compiler, including MSVC."""
import subprocess
import sys

from mini_runtime.native.build import find_compiler
from tools.visual_studio import run_with_msvc

COMMANDS = [[sys.executable, "-m", "unittest", "tests.native.test_native_parity", "tests.native.test_extensions"],
            [sys.executable, "-m", "tools.check_conformance"]]


def main():
    if find_compiler():
        return next((status for command in COMMANDS if (status := subprocess.call(command))), 0)
    status = run_with_msvc(" && ".join(subprocess.list2cmdline(command) for command in COMMANDS))
    if status is None:
        print("Compilador C não encontrado.", file=sys.stderr)
        return 1
    return status


if __name__ == "__main__":
    raise SystemExit(main())
