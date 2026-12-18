import argparse
import re
from pathlib import Path

from bytecode import load, save
from checker import check
from compiler import Compiler, parse_source
from modules import link
from optimizer import fold
from vm import execute


def prepare(source, directory, typed=False, optimize=False):
    nodes = link(parse_source(source), directory)
    if typed:
        check(nodes)
    if optimize:
        nodes = fold(nodes)
    return Compiler().program(nodes)


def diagnostic(error, source=None):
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
    cli.add_argument("--emit-c", metavar="ARQUIVO", help="Gerar código C para o subconjunto numérico")
    cli.add_argument("--native", metavar="EXECUTAVEL", help="Compilar com um compilador C instalado")
    cli.add_argument("--optimize", action="store_true", help="Simplificar constantes")
    cli.add_argument("--disassemble", action="store_true", help="Mostrar instruções")
    cli.add_argument("--typed", action="store_true", help="Verificar tipos antes de executar")
    cli.add_argument("--check", action="store_true", help="Verificar tipos sem executar")
    cli.add_argument("--args", dest="program_args", nargs=argparse.REMAINDER, help="Argumentos do programa")
    cli.add_argument("--repl", action="store_true", help="Abrir terminal interativo")
    from limits import add_limit_options, limits_from_args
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
        if args.policy and (args.native or args.emit_c):
            raise ValueError('Backend C indisponível com política ativa')
        if args.repl or (not args.file and args.codigo is None):
            if args.output or args.check or args.disassemble or args.emit_c or args.native:
                cli.error("Informe um arquivo ou código")
            from repl import interact
            interact(typed=args.typed, optimize=args.optimize, limits=limits)
            return
        path = Path(args.file) if args.file else None
        if path and path.suffix.lower() == ".mbc":
            if args.typed or args.check or args.optimize or args.output or args.emit_c or args.native:
                cli.error("Para verificar ou otimizar, use o código fonte .mini")
            code = load(path)
        else:
            source = path.read_text(encoding="utf-8-sig") if path else args.codigo
            directory = path.resolve().parent if path else Path.cwd()
            if args.emit_c or args.native:
                from native import build, emit_c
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
                check(link(parse_source(source), directory))
                print("Tipos verificados.")
                return
            code = prepare(source, directory, typed=args.typed, optimize=args.optimize)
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











