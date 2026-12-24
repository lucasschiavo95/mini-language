"""Command line entry point for Mini projects."""
import argparse
import sys
from pathlib import Path

from mini_runtime import __version__
from mini_runtime.frontend.formatter import format_source
from mini_runtime.frontend.source import read_source
from mini_runtime.packages.project import initialize, package_add
from mini_runtime.runtime.files.atomic import replace_file
from mini_runtime.runtime.limits import add_limit_options, limits_from_args
from mini_runtime.tooling.runner import Job, fail, guarded, is_bytecode, prepare, run_job
from mini_runtime.tooling.testing import run_tests


def run(args, limits):
    values = args.arguments[1:] if args.arguments[:1] == ["--"] else args.arguments
    job = Job(file=args.file, program_args=values)
    job.typed = not job.bytecode
    return run_job(job, limits)


def check(args, limits):
    return run_checked(Job(file=args.file, typed=True, check=True), limits)


def build(args, limits):
    cache = Path(args.file).resolve().parent / ".mini-cache" if args.incremental else None
    job = Job(file=args.file, output=args.output, emit_c=args.emit_c, native=args.native,
              typed=True, optimize=True, cache_dir=cache)
    return run_checked(job, limits)


def run_checked(job, limits):
    conflict = job.conflict()
    if conflict:
        raise ValueError(conflict)
    return run_job(job, limits)


def repl(args, limits):
    return run_job(Job(repl=True, typed=True), limits)


def source_file(name):
    """Return the path and the text of a source file, refusing compiled programs."""
    if is_bytecode(name):
        raise ValueError(f"Informe o código fonte .mini, não o bytecode: {name}")
    path = Path(name).resolve()
    return path, read_source(path)


def debug(args, limits):
    from mini_runtime.editor.debugger import Debugger
    from mini_runtime.runtime.vm import execute
    path, source = source_file(args.file)
    execute(prepare(source, path.parent, typed=True), trace=Debugger(source, args.breakpoints), limits=limits)


def fmt(args, limits):
    path, original = source_file(args.file)
    formatted = format_source(original)
    if args.check:
        return int(original != formatted)
    if original != formatted:
        replace_file(path, formatted.encode())
    return 0


def test(args, limits):
    return run_tests(Path(args.path), limits)


def init(args, limits):
    initialize(Path(args.directory))


def pkg(args, limits):
    if args.action == "add":
        package_add(Path(args.file), Path.cwd())
        return
    from mini_runtime.packages import lock
    actions = {"lock": lock.write_lock, "verify": lock.verify, "sync": lock.sync}
    actions[args.action](Path.cwd())
    print("Pacotes atualizados ou verificados.")


def registry(args, limits):
    from mini_runtime.packages.registry import main as registry_main
    registry_main(args.arguments)


def bench(args, limits):
    from mini_runtime.tooling.bench import run_benchmarks, write_report
    write_report(run_benchmarks(args.repeat), args.output)


def lsp(args, limits):
    from mini_runtime.editor.lsp import serve
    serve()


def debug_adapter(args, limits):
    from mini_runtime.editor.dap import serve
    serve()


def arguments():
    cli = argparse.ArgumentParser(prog="mini")
    cli.add_argument("--version", action="version", version=f"Mini {__version__}")
    add_limit_options(cli)
    sub = cli.add_subparsers(dest="command", required=True)

    def command(name, action, **options):
        parser = sub.add_parser(name, **options)
        parser.set_defaults(action_function=action)
        return parser

    parser = command("run", run)
    parser.add_argument("file")
    parser.add_argument("arguments", nargs=argparse.REMAINDER)
    command("check", check).add_argument("file")
    parser = command("build", build)
    parser.add_argument("file")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("-o", "--output", metavar="ARQUIVO.mbc", help="Salvar bytecode")
    target.add_argument("--emit-c", metavar="ARQUIVO", help="Salvar o código C; exige --unsafe antes do comando")
    target.add_argument("--native", metavar="EXECUTAVEL",
                        help="Compilar com o compilador C instalado; exige --unsafe antes do comando")
    parser.add_argument("--incremental", action="store_true",
                        help="Reutilizar bytecode em cache quando o programa e as dependências não mudarem")
    parser = command("fmt", fmt)
    parser.add_argument("file")
    parser.add_argument("--check", action="store_true")
    command("test", test).add_argument("path", nargs="?", default=".", metavar="PASTA_OU_ARQUIVO")
    command("init", init).add_argument("directory", nargs="?", default=".")
    actions = command("pkg", pkg).add_subparsers(dest="action", required=True)
    actions.add_parser("add").add_argument("file")
    for action in ("lock", "verify", "sync"):
        actions.add_parser(action)
    parser = command("debug", debug)
    parser.add_argument("file")
    parser.add_argument("--break", dest="breakpoints", type=int, action="append", default=[])
    command("repl", repl)
    command("lsp", lsp)
    command("debug-adapter", debug_adapter, help=argparse.SUPPRESS)
    parser = command("bench", bench)
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--output", type=Path)
    # The registry has its own parser. Without a usable prefix, its options (--help too) reach it untouched.
    parser = command("registry", registry, add_help=False, prefix_chars="\0")
    parser.add_argument("arguments", nargs=argparse.REMAINDER)
    return cli.parse_args()


def execute_command(args):
    try:
        return args.action_function(args, limits_from_args(args)) or 0
    except (ValueError, OSError, ArithmeticError) as error:
        return fail(error)


def main():
    return guarded(execute_command, arguments())


if __name__ == "__main__":
    sys.exit(main())
