import argparse
import re
from pathlib import Path

from mini_runtime.tooling.bytecode import load, save
from mini_runtime.semantics.checker import check
from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.frontend.modules import link, Linker
from mini_runtime.frontend.optimizer import fold
from mini_runtime.runtime.vm import execute


def prepare(source, directory, typed=False, optimize=False, cache_dir=None):
    linker = Linker()
    nodes = linker.link(parse_source(source), directory)
    key = None
    if cache_dir is not None:
        from mini_runtime.tooling.compilation_cache import cache_key, read_cached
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
        from mini_runtime.tooling.bytecode_optimizer import optimize_code
        code = optimize_code(code)
    if key is not None:
        from mini_runtime.tooling.compilation_cache import write_cached
        try:
            write_cached(cache_dir, key, code, typed, optimize)
        except OSError:
            # Cache storage is optional. Compilation remains usable on read-only projects.
            pass
    return code


def diagnostic(error, source=None):
    from mini_runtime.frontend.diagnostics import render
    if getattr(error, "token", None):
        return render(error, source)
    message = str(error)
    match = re.search(r"Linha (\d+), coluna (\d+)", message)
    if not source or not match or re.search(r"^.+: Linha ", message) or re.search(r"^\s*import\s", source, re.MULTILINE):
        return message
    line, column = int(match[1]), int(match[2])
    lines = source.splitlines()
    if not 1 <= line <= len(lines):
        return message
    return f"{message}\n  {lines[line - 1]}\n  {' ' * max(0, column - 1)}^"


def main():
    cli = argparse.ArgumentParser(description="Compilador Mini")
    cli.add_argument("codigo", nargs="?", help="Código Mini em uma linha")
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
    from mini_runtime.runtime.limits import add_limit_options, limits_from_args
    add_limit_options(cli)
    args = cli.parse_args()
    if args.file and args.codigo is not None:
        cli.error("Escolha arquivo ou código na linha de comando")
    if args.repl and (args.file or args.codigo is not None or args.output or args.check or args.disassemble):
        cli.error("--repl deve ser usado sem arquivo, código ou opções de saída")
    if (args.emit_c or args.native) and (args.output or args.check or args.repl):
        cli.error("Escolha uma única saída")
    if args.emit_c and args.native:
        cli.error("Escolha --emit-c ou --native")
    if args.check and args.output:
        cli.error("--check não gera bytecode")
    source = None
    try:
        limits = limits_from_args(args)
        if not args.unsafe and (args.native or args.emit_c):
            raise ValueError("Backend C não aplica permissões da VM; use --unsafe para gerar código nativo")
        if args.policy and (args.native or args.emit_c):
            raise ValueError('Backend C indisponível com política ativa')
        if args.repl or (not args.file and args.codigo is None):
            if args.output or args.check or args.disassemble or args.emit_c or args.native:
                cli.error("Informe um arquivo ou código")
            from mini_runtime.tooling.repl import interact
            interact(typed=args.typed, optimize=args.optimize, limits=limits)
            return
        path = Path(args.file) if args.file else None
        if path and path.suffix.lower() == ".mbc":
            if args.typed or args.check or args.optimize or args.output or args.emit_c or args.native:
                cli.error("Para verificar ou otimizar, use o código fonte .mini")
            code = load(path)
        else:
            from mini_runtime.frontend.source import read_source
            source = read_source(path) if path else args.codigo
            directory = path.resolve().parent if path else Path.cwd()
            if args.emit_c or args.native:
                from mini_runtime.tooling.native import build, emit_c
                nodes = link(parse_source(source), directory)
                if args.optimize:
                    check(nodes)
                    nodes = fold(nodes)
                c_source = emit_c(nodes)
                if args.emit_c:
                    Path(args.emit_c).write_text(c_source, encoding="utf-8")
                    print(f"C salvo em {args.emit_c}")
                else:
                    build(c_source, args.native)
                    print(f"Executável salvo em {args.native}")
                return
            if args.check:
                from mini_runtime.semantics.checker import diagnose
                from mini_runtime.frontend.diagnostics import render
                errors = diagnose(link(parse_source(source), directory))
                if errors:
                    cli.exit(1, "\n".join(render(error, source) for error in errors) + "\n")
                print("Tipos verificados.")
                return
            code = prepare(source, directory, typed=args.typed, optimize=args.optimize, cache_dir=args.cache_dir)
        if args.disassemble:
            for index, instruction in enumerate(code):
                print(index, *instruction)
        if args.output:
            save(args.output, code, typed=args.typed, optimized=args.optimize)
            print(f"Bytecode salvo em {args.output}")
            return
        execute(code, state={"argv": args.program_args or []}, limits=limits)
    except (ValueError, ZeroDivisionError, OverflowError, OSError) as error:
        cli.exit(1, f"Erro: {diagnostic(error, source)}\n")


if __name__ == "__main__":
    main()











