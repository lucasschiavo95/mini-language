"""Run a native GC stress program under the compiler's address sanitizer."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from mini_runtime.frontend.compiler import parse_source
from mini_runtime.tooling.native import emit_c
from mini_runtime.tooling.native_build import compiler_command, find_compiler, is_msvc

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
let index: dict[string, list[int]] = {}
for i in range(20000) { index[unwrap(to_string(i))] = [i] }
for i in range(20000) { assert(index[unwrap(to_string(i))][0] == i) }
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
    compiler = find_compiler(names)
    if not compiler:
        print("Compilador C com sanitizador indisponível.")
        return 1
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        source = root / "audit.c"
        executable = root / ("audit.exe" if os.name == "nt" else "audit")
        source.write_text(emit_c(parse_source(SOURCE)), encoding="utf-8")
        if is_msvc(compiler):
            command = [*compiler_command(compiler, source, executable, ("/fsanitize=address", "/Zi")),
                       "/link", "/INCREMENTAL:NO"]
        else:
            command = compiler_command(compiler, source, executable, (
                "-g", "-O1", "-fsanitize=address,undefined", "-fno-omit-frame-pointer"))
        subprocess.run(command, cwd=root, check=True, timeout=120)
        environment = dict(os.environ)
        if sys.platform.startswith("linux"):
            environment.setdefault("ASAN_OPTIONS", "detect_leaks=1:halt_on_error=1")
            environment.setdefault("UBSAN_OPTIONS", "halt_on_error=1")
        subprocess.run([str(executable)], cwd=root, env=environment, check=True, timeout=60)
    print("Auditoria de memória concluída.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
