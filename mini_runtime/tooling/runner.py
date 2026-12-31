"""Compile, check and run Mini programs."""
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

from mini_runtime.bytecode.format import load, save
from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.frontend.diagnostics import SourceWarning, describe, render
from mini_runtime.frontend.modules import Linker, link
from mini_runtime.frontend.optimizer import fold
from mini_runtime.frontend.source import read_source
from mini_runtime.runtime.vm import execute
from mini_runtime.semantics.checker import check, diagnose


def prepare(source, directory, typed=False, optimize=False, cache_dir=None):
    """Compile a program. The code has the warnings of the type checker, which a cached code does not need."""
    linker = Linker()
    nodes = linker.link(parse_source(source), directory)
    key = None
    if cache_dir is not None:
        from mini_runtime.bytecode.cache import cache_key, read_cached
        key = cache_key(source, directory, linker.sources, typed, optimize)
        cached = read_cached(cache_dir, key)
        if cached is not None:
            return cached
    warnings = check(nodes) if typed else []
    if optimize:
        nodes = fold(nodes)
    code = Compiler().program(nodes)
    if optimize:
        from mini_runtime.bytecode.optimizer import optimize_code
        code = optimize_code(code)
    code.typed, code.warnings = typed, warnings
    if key is not None and not warnings:  # They must appear again the next time.
        from mini_runtime.bytecode.cache import write_cached
        try:
            write_cached(cache_dir, key, code, typed, optimize)
        except OSError:
            # Cache storage is optional. Compilation remains usable on read-only projects.
            pass
    return code


def same_file(first, second):
    try:
        return os.path.samefile(first, second)
    except OSError:
        return False


def is_bytecode(path):
    return Path(path).suffix.lower() == ".mbc"


@dataclass
class Job:
    """One request to compile, check or run a program."""
    file: str | None = None
    code: str | None = None
    output: str | None = None
    emit_c: str | None = None
    native: str | None = None
    optimize: bool = False
    cache_dir: Path | None = None
    disassemble: bool = False
    typed: bool = False
    check: bool = False
    program_args: list = field(default_factory=list)
    repl: bool = False

    @property
    def bytecode(self):
        return bool(self.file) and is_bytecode(self.file)

    def conflict(self):
        """Return why the files of the job cannot be used, or None."""
        target = self.output or self.emit_c or self.native
        if self.bytecode and (target or self.typed or self.check or self.optimize):
            return "Para verificar ou otimizar, use o código fonte .mini"
        if self.file and target and same_file(self.file, target):
            return "A saída substituiria o código fonte; escolha outro arquivo"
        if self.output and not is_bytecode(self.output):
            return "Salve o bytecode em um arquivo .mbc"
        return None


def run_job(job, limits):
    """Run a job, report its errors and return the exit status."""
    source = None
    try:
        if job.repl or (not job.file and job.code is None):
            from mini_runtime.tooling.repl import interact
            interact(typed=job.typed, optimize=job.optimize, limits=limits)
            return 0
        if job.bytecode:
            code = load(job.file)
        else:
            source = read_source(job.file) if job.file else job.code
            directory = Path(job.file).resolve().parent if job.file else Path.cwd()
            if job.emit_c or job.native:
                return generate_native(job, source, directory, limits)
            if job.check:
                return report_types(source, directory)
            code = prepare(source, directory, typed=job.typed, optimize=job.optimize, cache_dir=job.cache_dir)
            show_warnings(code.warnings, source)
        if job.disassemble:
            for index, instruction in enumerate(code):
                print(index, *instruction)
        if job.output:
            save(job.output, code, typed=job.typed, optimized=job.optimize)
            print(f"Bytecode salvo em {job.output}")
            return 0
        prepare_input()
        execute(code, state={"argv": job.program_args or []}, limits=limits)
        return 0
    except (ValueError, ArithmeticError, OSError) as error:
        return fail(error, source)


def fail(error, source=None):
    print(f"Erro: {describe(error, source)}", file=sys.stderr)
    return 1


def show_warnings(warnings, source):
    for warning in warnings:
        print(f"Aviso: {render(warning, source)}", file=sys.stderr)


def generate_native(job, source, directory, limits):
    if limits.policy is not None:
        raise ValueError("O código C não aplica as permissões da VM; use --unsafe, sem --policy")
    from mini_runtime.native.generator import NativeEmitter, build
    nodes = link(parse_source(source), directory)
    if job.optimize:
        check(nodes)
        nodes = fold(nodes)
    emitter = NativeEmitter(nodes)
    show_warnings(emitter.checker.warnings.values(), source)
    c_source = emitter.emit()
    if job.emit_c:
        Path(job.emit_c).write_text(c_source, encoding="utf-8")
        print(f"C salvo em {job.emit_c}")
    else:
        build(c_source, job.native)
        print(f"Executável salvo em {job.native}")
    return 0


def report_types(source, directory):
    found = diagnose(link(parse_source(source), directory, tests=True))
    errors = [item for item in found if not isinstance(item, SourceWarning)]
    show_warnings([item for item in found if isinstance(item, SourceWarning)], source)
    if errors:
        print("\n".join(render(error, source) for error in errors), file=sys.stderr)
        return 1
    print("Tipos verificados.")
    return 0


def prepare_input():
    """Read UTF-8 everywhere, keeping invalid bytes so that only the line that has them fails."""
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8", errors="surrogateescape", newline="\n")


def escape_unsupported_characters():
    """Print what the output encoding cannot represent as an escape instead of failing."""
    if getattr(sys.stdout, "errors", None) == "strict" and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")


def guarded(action, *args):
    """Turn an interruption or an exhausted stack or memory into an exit status."""
    escape_unsupported_characters()
    try:
        return action(*args)
    except RecursionError:
        return fail("limite de recursão atingido")
    except MemoryError:
        return fail("memória insuficiente")
    except KeyboardInterrupt:
        print("Interrompido.", file=sys.stderr)
        return 130
