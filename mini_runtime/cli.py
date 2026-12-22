"""Command line entry point for Mini projects."""
import argparse
import json
import sys
from pathlib import Path

from mini_runtime import __version__
from mini_runtime.frontend.formatter import format_source
from mini_runtime.frontend.source import read_source
from mini_runtime.runtime.limits import add_limit_options, limits_from_args
from mini_runtime.tooling.packages import initialize, package_add
from mini_runtime.tooling.runner import Job, fail, guarded, prepare, run_job, run_tests


def run(args, limits):
    values = args.arguments[1:] if args.arguments[:1] == ["--"] else args.arguments
    job = Job(file=args.file, program_args=values)
    job.typed = not job.bytecode
    return run_job(job, limits)


def check(args, limits):
    return run_checked(Job(file=args.file, typed=True, check=True), limits)


def build(args, limits):
    cache = Path(args.file).resolve().parent / ".mini-cache" if args.incremental else None
    return run_checked(Job(file=args.file, output=args.output, typed=True, optimize=True, cache_dir=cache), limits)


def run_checked(job, limits):
    conflict = job.conflict()
    if conflict:
        raise ValueError(conflict)
    return run_job(job, limits)


def repl(args, limits):
    return run_job(Job(repl=True, typed=True), limits)


def debug(args, limits):
    from mini_runtime.runtime.vm import execute
    from mini_runtime.tooling.debugger import Debugger
    path = Path(args.file).resolve()
    source = read_source(path)
    execute(prepare(source, path.parent, typed=True), trace=Debugger(source, args.breakpoints), limits=limits)


def fmt(args, limits):
    path = Path(args.file)
    original = read_source(path)
    formatted = format_source(original)
    if args.check:
        return 0 if original == formatted else 1
    path.write_text(formatted, encoding="utf-8")


def test(args, limits):
    return run_tests(args.directory, limits)


def init(args, limits):
    initialize(Path(args.directory))


def pkg(args, limits):
    if args.action == "add":
        package_add(Path(args.file), Path.cwd())
        return
    from mini_runtime.tooling import package_lock
    actions = {"lock": package_lock.write_lock, "verify": package_lock.verify, "sync": package_lock.sync}
    actions[args.action](Path.cwd())
    print("Pacotes atualizados ou verificados.")


def registry(args, limits):
    from mini_runtime.tooling.registry import main as registry_main
    registry_main(args.arguments)


def bench(args, limits):
    from mini_runtime.tooling.bench import run_benchmarks, write_report
    write_report(run_benchmarks(args.repeat), args.output)


def lsp(args, limits):
    from mini_runtime.tooling.lsp import serve
    serve()


def debug_adapter(args, limits):
    from mini_runtime.tooling.dap import serve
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
    parser.add_argument("-o", "--output", required=True)
    parser.add_argument("--incremental", action="store_true",
                        help="Reutilizar bytecode em cache quando o programa e as dependências não mudarem")
    parser = command("fmt", fmt)
    parser.add_argument("file")
    parser.add_argument("--check", action="store_true")
    command("test", test).add_argument("directory", nargs="?", default=".")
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
    command("registry", registry).add_argument("arguments", nargs=argparse.REMAINDER)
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
