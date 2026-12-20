"""Run a Mini script inside a restricted Linux Docker container."""
import argparse
import shutil
import subprocess
import uuid
from pathlib import Path


def sandbox_flags():
    return ["--rm", "--network", "none", "--read-only", "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges:true", "--pids-limit", "64",
            "--memory", "256m", "--memory-swap", "256m", "--cpus", "1",
            "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=64m",
            "--user", "65534:65534"]


def docker_command(script, arguments=(), image="mini-sandbox:2.0", project_dir=None):
    script = Path(script).resolve()
    if not script.is_file() or script.suffix != ".mini":
        raise ValueError("Informe um arquivo .mini existente")
    source = Path(project_dir).resolve() if project_dir else script
    if project_dir and (not source.is_dir() or not script.is_relative_to(source)):
        raise ValueError("O script deve estar dentro do diretório do projeto")
    if "," in str(source) or "," in script.name:
        raise ValueError("O diretório de entrada não pode conter vírgulas")
    target = "/input" if project_dir else "/input/" + script.name
    relative = script.relative_to(source).as_posix() if project_dir else script.name
    return ["docker", "run", *sandbox_flags(),
            "--mount", f"type=bind,source={source},target={target},readonly",
            "--workdir", "/tmp", image, "--policy", "/opt/mini/sandbox-policy.json",
            "run", "/input/" + relative, "--", *arguments]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--image", default="mini-sandbox:2.0")
    cli.add_argument("--project-dir", type=Path, help="Montar explicitamente o projeto para imports")
    cli.add_argument("--timeout", type=int, default=30, help="Tempo máximo em segundos")
    cli.add_argument("script", type=Path)
    cli.add_argument("arguments", nargs=argparse.REMAINDER)
    args = cli.parse_args()
    try:
        if not shutil.which("docker"):
            raise ValueError("Docker não encontrado")
        if not 1 <= args.timeout <= 3600:
            raise ValueError("Timeout deve estar entre 1 e 3600 segundos")
        values = args.arguments[1:] if args.arguments[:1] == ["--"] else args.arguments
        command = docker_command(args.script, values, args.image, args.project_dir)
        name = "mini-sandbox-" + uuid.uuid4().hex
        command[2:2] = ["--name", name]
        try:
            return subprocess.run(command, timeout=args.timeout).returncode
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "rm", "-f", name], check=False)
            print("Tempo limite do contêiner excedido.")
            return 124
        except KeyboardInterrupt:
            subprocess.run(["docker", "stop", "--time", "2", name], check=False)
            return 130
    except (ValueError, OSError) as error:
        cli.exit(1, f"Erro: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
