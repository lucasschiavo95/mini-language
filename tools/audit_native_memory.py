"""Run a native GC stress program under the compiler's address sanitizer."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from mini_runtime.frontend.compiler import parse_source
from mini_runtime.tooling.native import emit_c

SOURCE = '''
struct Box { value: string }
fn make(s: string) -> Box { return Box(s + s) }
let kept: list[Box] = []
for i in range(3000) {
    let b = make("''' + "a" * 512 + '''")
    if i < 4 { append(kept, b) }
    let parts = unwrap(split_text("a,ação,b", ","))
    assert(join_text(parts, "|") == "a|ação|b")
    let rows = unwrap(parse_csv("a,b"))
    assert(format_csv(rows) == "a,b\\r\\n")
    assert(path_stem("arquivo.csv") == "arquivo")
    try { print(1 / 0) } catch e { }
}
assert(len(kept) == 4)
assert(len(kept[0].value) == 1024)
let values: list[list[int]] = [[1, 2], [3]]
let snapshot = freeze(values)
values[0][0] = 9
let copy = thaw(snapshot)
assert(copy[0][0] == 1)
assert(snapshot[1][0] == 3)
'''


def main():
    # MSVC's developer environment also exposes its ASan runtime DLL on PATH.
    if os.name == "nt" and not shutil.which("cl"):
        vswhere = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft Visual Studio/Installer/vswhere.exe"
        if vswhere.is_file():
            result = subprocess.run([str(vswhere), "-latest", "-products", "*", "-requires",
                                     "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
                                     "-property", "installationPath"], capture_output=True, text=True, check=True)
            devcmd = Path(result.stdout.strip()) / "Common7/Tools/VsDevCmd.bat"
            if result.stdout.strip() and devcmd.is_file():
                command = f'call "{devcmd}" -arch=x64 && "{sys.executable}" -m tools.audit_native_memory'
                return subprocess.call(command, shell=True, executable=os.environ.get("COMSPEC", "cmd.exe"))
    names = ("cl", "clang", "gcc", "cc") if os.name == "nt" else ("clang", "gcc", "cc", "cl")
    compiler = next((path for name in names
                     if (path := shutil.which(name))), None)
    if not compiler:
        print("Compilador C com sanitizador indisponível.")
        return 1
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        source = root / "audit.c"
        executable = root / ("audit.exe" if os.name == "nt" else "audit")
        source.write_text(emit_c(parse_source(SOURCE)), encoding="utf-8")
        if Path(compiler).stem.lower() == "cl":
            command = [compiler, "/nologo", "/std:c11", "/fsanitize=address", "/Zi",
                       str(source), f"/Fe:{executable}", "/link", "/INCREMENTAL:NO"]
        else:
            command = [compiler, "-std=c11", "-g", "-O1", "-fsanitize=address,undefined",
                       "-fno-omit-frame-pointer", str(source), "-o", str(executable)]
            if sys.platform != "win32":
                command.append("-lm")
            if os.sys.platform.startswith("linux"):
                command.append("-ldl")
        subprocess.run(command, cwd=root, check=True, timeout=120)
        environment = dict(os.environ)
        if os.sys.platform.startswith("linux"):
            environment.setdefault("ASAN_OPTIONS", "detect_leaks=1:halt_on_error=1")
            environment.setdefault("UBSAN_OPTIONS", "halt_on_error=1")
        subprocess.run([str(executable)], cwd=root, env=environment, check=True, timeout=60)
    print("Auditoria de memória concluída.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
