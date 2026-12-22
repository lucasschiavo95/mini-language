"""Compile, check and run Mini programs."""
import argparse
import os
import sys
from dataclasses import dataclass, field, fields
from pathlib import Path

from mini_runtime.bytecode.format import load, save
from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.frontend.diagnostics import render
from mini_runtime.frontend.modules import Linker, link
from mini_runtime.frontend.optimizer import fold
from mini_runtime.frontend.source import read_source
from mini_runtime.runtime.limits import add_limit_options, limits_from_args
from mini_runtime.runtime.vm import execute
from mini_runtime.semantics.checker import check, diagnose


def prepare(source, directory, typed=False, optimize=False, cache_dir=None):
    linker = Linker()
    nodes = linker.link(parse_source(source), directory)
    key = None
    if cache_dir is not None:
        from mini_runtime.bytecode.cache import cache_key, read_cached
        key = cache_key(source, directory, linker.sources, typed, optimize)
        cached = read_cached(cache_dir, key)
        if cached is not None:
            return cached
    if typed:
        check(nodes)
    if optimize:
        nodes = fold(nodes)
    code = Compiler().program(nodes)
    if optimize:
        from mini_runtime.bytecode.optimizer import optimize_code
        code = optimize_code(code)
    if key is not None:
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
        """Return why the options cannot be used together, or None."""
        if self.file and self.code is not None:
            return "Escolha arquivo ou código na linha de comando"
        has_source = self.file or self.code is not None
        if self.repl and (has_source or self.output or self.check or self.disassemble):
            return "--repl deve ser usado sem arquivo, código ou opções de saída"
        if (self.emit_c or self.native) and (self.output or self.check or self.repl):
            return "Escolha uma única saída"
        if self.emit_c and self.native:
            return "Escolha --emit-c ou --native"
        if self.check and self.output:
            return "--check não gera bytecode"
        if not has_source and (self.output or self.check or self.disassemble or self.emit_c or self.native):
            return "Informe um arquivo ou código"
        if self.bytecode and (self.typed or self.check or self.optimize or self.output or self.emit_c or self.native):
            return "Para verificar ou otimizar, use o código fonte .mini"
        target = self.output or self.emit_c or self.native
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
        if job.disassemble:
            for index, instruction in enumerate(code):
                print(index, *instruction)
        if job.output:
            save(job.output, code, typed=job.typed, optimized=job.optimize)
            print(f"Bytecode salvo em {job.output}")
            return 0
        execute(code, state={"argv": job.program_args or []}, limits=limits)
        return 0
    except (ValueError, ArithmeticError, OSError) as error:
        return fail(error, source)


def describe(error, source=None):
    """Explain an error, without the operating system's wording for the common file errors."""
    if isinstance(error, OSError) and error.filename is not None:
        if isinstance(error, FileNotFoundError):
            return f"Arquivo ou diretório não encontrado: {error.filename}"
        if isinstance(error, IsADirectoryError) or os.path.isdir(error.filename):
            return f"Informe um arquivo, não um diretório: {error.filename}"
        if isinstance(error, PermissionError):
            return f"O sistema negou o acesso a {error.filename}"
    return render(error, source)


def fail(error, source=None):
    print(f"Erro: {describe(error, source)}", file=sys.stderr)
    return 1


def generate_native(job, source, directory, limits):
    if limits.policy is not None:
        raise ValueError("O código C não aplica as permissões da VM; use --unsafe, sem --policy")
    from mini_runtime.native.generator import build, emit_c
    nodes = link(parse_source(source), directory)
    if job.optimize:
        check(nodes)
        nodes = fold(nodes)
    c_source = emit_c(nodes)
    if job.emit_c:
        Path(job.emit_c).write_text(c_source, encoding="utf-8")
        print(f"C salvo em {job.emit_c}")
    else:
        build(c_source, job.native)
        print(f"Executável salvo em {job.native}")
    return 0


def report_types(source, directory):
    errors = diagnose(link(parse_source(source), directory))
    if errors:
        print("\n".join(render(error, source) for error in errors), file=sys.stderr)
        return 1
    print("Tipos verificados.")
    return 0


def run_tests(directory, limits):
    """Run each test_*.mini file and return the exit status."""
    files = [path for path in sorted(Path(directory).rglob("test_*.mini")) if "mini_packages" not in path.parts]
    if not files:
        raise ValueError("Nenhum arquivo test_*.mini encontrado")
    failures = 0
    for path in files:
        problem = None
        try:
            execute(prepare(read_source(path), path.resolve().parent, typed=True), limits=limits)
        except (ValueError, OSError, ArithmeticError) as error:
            problem = error
        except SystemExit as stop:
            # exit() ends one test file, not the whole run.
            problem = f"exit({stop.code})" if stop.code else None
        if problem is None:
            print(f"OK {path}")
        else:
            failures += 1
            print(f"FALHOU {path}: {problem}")
    print(f"{len(files) - failures}/{len(files)} arquivos passaram")
    return int(failures > 0)


def main(argv=None):
    cli = argparse.ArgumentParser(description="Compilador Mini")
    cli.add_argument("code", nargs="?", metavar="codigo", help="Código Mini em uma linha")
    cli.add_argument("-f", "--file", help="Arquivo .mini ou .mbc")
    cli.add_argument("-o", "--output", help="Salvar bytecode em arquivo .mbc")
    cli.add_argument("--emit-c", metavar="ARQUIVO", help="Gerar código C para recursos nativos suportados")
    cli.add_argument("--native", metavar="EXECUTAVEL", help="Compilar com um compilador C instalado")
    cli.add_argument("--optimize", action="store_true", help="Otimizar AST e bytecode")
    cli.add_argument("--cache-dir", type=Path, help="Diretório do cache incremental de bytecode")
    cli.add_argument("--disassemble", action="store_true", help="Mostrar instruções")
    cli.add_argument("--typed", action="store_true", help="Verificar tipos antes de executar")
    cli.add_argument("--check", action="store_true", help="Verificar tipos sem executar")
    cli.add_argument("--args", dest="program_args", nargs=argparse.REMAINDER, help="Argumentos do programa")
    cli.add_argument("--repl", action="store_true", help="Abrir terminal interativo")
    add_limit_options(cli)
    args = cli.parse_args(argv)
    job = Job(**{item.name: getattr(args, item.name) for item in fields(Job)})
    conflict = job.conflict()
    if conflict:
        cli.error(conflict)
    try:
        limits = limits_from_args(args)
    except (ValueError, OSError) as error:
        sys.exit(fail(error))
    sys.exit(guarded(run_job, job, limits))


def escape_unsupported_characters():
    """Print what the output encoding cannot represent as an escape instead of failing."""
    if getattr(sys.stdout, "errors", None) == "strict" and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")


def guarded(action, *args):
    """Turn an interruption or an exhausted Python stack into an exit status."""
    escape_unsupported_characters()
    try:
        return action(*args)
    except RecursionError:
        return fail("limite de recursão atingido")
    except KeyboardInterrupt:
        print("Interrompido.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    main()
