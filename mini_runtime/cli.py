"""Command line entry point for Mini projects."""
import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

import mini_runtime.tooling.runner as runner
from mini_runtime.frontend.compiler import parse_source
from mini_runtime.frontend.lexer import tokenize


def format_source(source):
    parse_source(source)
    depth = 0
    lines = []
    for line in source.splitlines():
        text = line.strip()
        if not text:
            if lines and lines[-1]:
                lines.append("")
            continue
        tokens = [t.value for t in tokenize(text) if t.kind != "EOF"]
        closing = 0
        for token in tokens:
            if token != "}":
                break
            closing += 1
        lines.append("    " * max(0, depth - closing) + text)
        depth += tokens.count("{") - tokens.count("}")
    return "\n".join(lines).rstrip() + "\n"


def initialize(directory):
    directory.mkdir(parents=True, exist_ok=True)
    manifest = directory / "mini.json"
    example = directory / "main.mini"
    if manifest.exists() or example.exists():
        raise ValueError("mini.json ou main.mini já existe")
    manifest.write_text(json.dumps({"name": directory.resolve().name, "dependencies": {}},
                                   indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    example.write_text('let mensagem: string = "Olá, Mini!"\nprint(mensagem)\n', encoding="utf-8")
    from mini_runtime.tooling.package_lock import write_lock
    write_lock(directory)


def package_add(source, root):
    source = source.resolve()
    if not source.is_file() or source.suffix != ".mini" or not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", source.stem):
        raise ValueError("Informe um arquivo .mini com nome de identificador")
    manifest = root / "mini.json"
    if not manifest.exists():
        raise ValueError("Execute mini init no projeto primeiro")
    data = json.loads(manifest.read_text(encoding="utf-8-sig"))
    dependencies = data.setdefault("dependencies", {})
    name = source.stem
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    target = root / "mini_packages" / name / source.name
    if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Pacote {name} já existe com conteúdo diferente")
    target.parent.mkdir(parents=True, exist_ok=True)
    if source != target.resolve():
        shutil.copyfile(source, target)
    dependencies[name] = {"sha256": digest}
    manifest.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    from mini_runtime.tooling.package_lock import write_lock
    write_lock(root)


def main():
    cli = argparse.ArgumentParser(prog="mini")
    from mini_runtime import __version__
    cli.add_argument("--version", action="version", version=f"Mini {__version__}")
    sub = cli.add_subparsers(dest="command", required=True)
    for name in ("run", "check", "build"):
        command = sub.add_parser(name)
        command.add_argument("file")
        if name == "run":
            command.add_argument("arguments", nargs=argparse.REMAINDER)
        if name == "build":
            command.add_argument("-o", "--output", required=True)
            command.add_argument("--incremental", action="store_true", help="Reutilizar bytecode em cache quando o programa e as dependências não mudarem")
    fmt = sub.add_parser("fmt")
    fmt.add_argument("file")
    fmt.add_argument("--check", action="store_true")
    test = sub.add_parser("test")
    test.add_argument("directory", nargs="?", default=".")
    init = sub.add_parser("init")
    init.add_argument("directory", nargs="?", default=".")
    pkg = sub.add_parser("pkg")
    actions = pkg.add_subparsers(dest="action", required=True)
    actions.add_parser("add").add_argument("file")
    for action in ("lock", "verify", "sync"):
        actions.add_parser(action)
    debug = sub.add_parser("debug")
    debug.add_argument("file")
    debug.add_argument("--break", dest="breakpoints", type=int, action="append", default=[])
    sub.add_parser("repl")
    sub.add_parser("lsp")
    sub.add_parser("debug-adapter", help=argparse.SUPPRESS)
    bench = sub.add_parser("bench")
    bench.add_argument("--repeat", type=int, default=3)
    bench.add_argument("--output", type=Path)
    registry = sub.add_parser("registry")
    registry.add_argument("arguments", nargs=argparse.REMAINDER)
    from mini_runtime.runtime.limits import add_limit_options, limits_from_args
    add_limit_options(cli)
    args = cli.parse_args()
    try:
        limits = limits_from_args(args)
        if args.command in ("run", "check", "build", "repl"):
            options = ["--typed", "--max-steps", str(args.max_steps), "--max-depth", str(args.max_depth),
                       "--max-tasks", str(args.max_tasks), "--workers", str(args.workers),
                       "--max-range", str(args.max_range)]
            options += ["--max-string-length", str(args.max_string_length),
                        "--max-int-bits", str(args.max_int_bits),
                        "--max-collection-items", str(args.max_collection_items)]
            if args.policy:
                options += ["--policy", args.policy]
            elif args.unsafe:
                options += ["--unsafe"]
            if args.command == "repl":
                options += ["--repl"]
            else:
                options += ["-f", args.file]
                if args.command == "run":
                    values = args.arguments[1:] if args.arguments[:1] == ["--"] else args.arguments
                    options += ["--args", *values]
                if args.command == "check":
                    options += ["--check"]
                if args.command == "build":
                    options += ["--optimize", "-o", args.output]
                    if args.incremental:
                        options += ["--cache-dir", str(Path(args.file).resolve().parent / ".mini-cache")]
            sys.argv = [sys.argv[0], *options]
            runner.main()
        elif args.command == "debug":
            from mini_runtime.tooling.debugger import Debugger
            from mini_runtime.tooling.runner import prepare
            from mini_runtime.runtime.vm import execute
            path = Path(args.file).resolve()
            from mini_runtime.frontend.source import read_source
            source = read_source(path)
            execute(prepare(source, path.parent, typed=True), trace=Debugger(source, args.breakpoints), limits=limits)
        elif args.command == "fmt":
            path = Path(args.file)
            from mini_runtime.frontend.source import read_source
            original = read_source(path)
            formatted = format_source(original)
            if args.check:
                return 0 if original == formatted else 1
            path.write_text(formatted, encoding="utf-8")
        elif args.command == "test":
            from mini_runtime.tooling.runner import prepare
            from mini_runtime.runtime.vm import execute
            files = sorted(Path(args.directory).rglob("test_*.mini"))
            files = [p for p in files if "mini_packages" not in p.parts]
            if not files:
                raise ValueError("Nenhum arquivo test_*.mini encontrado")
            failures = 0
            for path in files:
                try:
                    from mini_runtime.frontend.source import read_source
                    execute(prepare(read_source(path), path.resolve().parent, typed=True), limits=limits)
                    print(f"OK {path}")
                except (ValueError, OSError, ArithmeticError) as error:
                    failures += 1
                    print(f"FALHOU {path}: {error}")
            print(f"{len(files) - failures}/{len(files)} arquivos passaram")
            return int(failures > 0)
        elif args.command == "init":
            initialize(Path(args.directory))
        elif args.command == "pkg":
            if args.action == "add":
                package_add(Path(args.file), Path.cwd())
            else:
                from mini_runtime.tooling.package_lock import write_lock, verify, sync
                {"lock": write_lock, "verify": verify, "sync": sync}[args.action](Path.cwd())
                print("Pacotes atualizados ou verificados.")
        elif args.command == "registry":
            from mini_runtime.tooling.registry import main as registry_main
            registry_main(args.arguments)
        elif args.command == "bench":
            from mini_runtime.tooling.bench import run_benchmarks
            report = json.dumps(run_benchmarks(args.repeat), indent=2, ensure_ascii=False) + "\n"
            if args.output:
                args.output.write_text(report, encoding="utf-8")
            else:
                print(report, end="")
        elif args.command == "lsp":
            from mini_runtime.tooling.lsp import serve
            serve()
        elif args.command == "debug-adapter":
            from mini_runtime.tooling.dap import serve
            serve()
        return 0
    except (ValueError, OSError, ArithmeticError) as error:
        print(f"Erro: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
