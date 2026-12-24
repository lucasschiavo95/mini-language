"""Run the option-based command line, used by the untyped mode."""
import argparse
from dataclasses import fields
from pathlib import Path

from mini_runtime.runtime.limits import add_limit_options, limits_from_args
from mini_runtime.tooling.runner import Job, fail, guarded, run_job


def parser():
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
    return cli


def conflict(job):
    """Return why the options cannot be used together, or None."""
    has_source = bool(job.file) or job.code is not None
    outputs = [name for name in ("output", "check", "emit_c", "native") if getattr(job, name)]
    if job.file and job.code is not None:
        return "Escolha arquivo ou código na linha de comando"
    if job.repl and (has_source or outputs or job.disassemble):
        return "--repl deve ser usado sem arquivo, código ou opções de saída"
    if len(outputs) > 1:
        return f"Escolha uma única saída: {' ou '.join('--' + name.replace('_', '-') for name in outputs)}"
    if not has_source and (outputs or job.disassemble):
        return "Informe um arquivo ou código"
    return job.conflict()


def main():
    cli = parser()
    args = cli.parse_args()
    job = Job(**{item.name: getattr(args, item.name) for item in fields(Job)})
    problem = conflict(job)
    if problem:
        cli.error(problem)
    try:
        limits = limits_from_args(args)
    except (ValueError, OSError) as error:
        return fail(error)
    return guarded(run_job, job, limits)


if __name__ == "__main__":
    raise SystemExit(main())
