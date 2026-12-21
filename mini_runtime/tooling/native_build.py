"""Compile generated C using an available system compiler."""
import subprocess
import sys
import tempfile
from pathlib import Path
from shutil import which


def build(c_source, output):
    compiler = next((p for name in ("clang", "gcc", "cc", "cl") if (p := which(name))), None)
    if not compiler:
        raise ValueError("Nenhum compilador C encontrado. Use --emit-c para salvar o código C.")
    output = Path(output).resolve()
    with tempfile.TemporaryDirectory() as temp:
        source = Path(temp) / "mini.c"
        source.write_text(c_source, encoding="utf-8")
        if Path(compiler).stem.lower() == "cl":
            command = [compiler, "/nologo", "/std:c11", str(source), f"/Fe:{output}"]
        else:
            command = [compiler, "-std=c11", str(source), "-o", str(output)]
            if sys.platform != "win32":
                command.append("-lm")
            if sys.platform.startswith("linux"):
                command.append("-ldl")
        try:
            result = subprocess.run(command, cwd=temp, capture_output=True, text=True,
                                    encoding="utf-8", errors="replace", timeout=60)
        except subprocess.TimeoutExpired:
            raise ValueError("Tempo limite da compilação C excedido") from None
        if result.returncode:
            raise ValueError("Falha no compilador C:\n" + result.stderr + result.stdout)
