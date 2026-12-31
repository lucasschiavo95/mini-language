"""Compile generated C using an available system compiler."""
import subprocess
import sys
import tempfile
from pathlib import Path
from shutil import which

STACK_SIZE = 8 * 1024 * 1024  # What the other systems give to a program, for its recursive functions.


def is_msvc(compiler):
    return Path(compiler).stem.lower() == "cl"


def links_like_msvc(compiler):
    """Tell whether clang uses the linker of Visual Studio, which has other options."""
    result = subprocess.run([compiler, "-dumpmachine"], capture_output=True, text=True, errors="replace", timeout=60)
    return "msvc" in result.stdout


def find_compiler(names=("clang", "gcc", "cc", "cl")):
    return next((path for name in names if (path := which(name))), None)


def compiler_command(compiler, source, output, options=()):
    if is_msvc(compiler):
        return [compiler, "/nologo", "/std:c11", "/O2", *options, str(source), f"/Fe:{output}", "/link", f"/STACK:{STACK_SIZE}"]
    libraries = [] if sys.platform == "win32" else ["-lm"]
    if sys.platform.startswith("linux"):
        libraries.append("-ldl")
    if sys.platform == "win32":
        libraries.append(f"-Wl,{'/STACK:' if links_like_msvc(compiler) else '--stack,'}{STACK_SIZE}")
    return [compiler, "-std=c11", "-O2", "-fno-strict-aliasing", *options, str(source), "-o", str(output), *libraries]


def build(c_source, output):
    compiler = find_compiler()
    if not compiler:
        raise ValueError("Nenhum compilador C encontrado. Use --emit-c para salvar o código C.")
    with tempfile.TemporaryDirectory() as temp:
        source = Path(temp) / "mini.c"
        source.write_text(c_source, encoding="utf-8")
        command = compiler_command(compiler, source, Path(output).resolve())
        try:
            result = subprocess.run(command, cwd=temp, capture_output=True, text=True,
                                    encoding="utf-8", errors="replace", timeout=60)
        except subprocess.TimeoutExpired:
            raise ValueError("Tempo limite da compilação C excedido") from None
    if result.returncode:
        raise ValueError("Falha no compilador C:\n" + result.stderr + result.stdout)
