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


def docker_command(script, arguments=(), image="mini-sandbox:1.2"):
    script = Path(script).resolve()
    if not script.is_file() or script.suffix != ".mini":
        raise ValueError("Informe um arquivo .mini existente")
    if "," in str(script.parent):
        raise ValueError("O diretório de entrada não pode conter vírgulas")
    return ["docker", "run", *sandbox_flags(),
            "--mount", f"type=bind,source={script.parent},target=/input,readonly",
            "--workdir", "/tmp", image, "--policy", "/opt/mini/sandbox-policy.json",
            "run", "/input/" + script.name, "--", *arguments]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--image", default="mini-sandbox:1.2")
    cli.add_argument("script", type=Path)
    cli.add_argument("arguments", nargs=argparse.REMAINDER)
    args = cli.parse_args()
    try:
        if not shutil.which("docker"):
            raise ValueError("Docker não encontrado")
        values = args.arguments[1:] if args.arguments[:1] == ["--"] else args.arguments
        command = docker_command(args.script, values, args.image)
        name = "mini-sandbox-" + uuid.uuid4().hex
        command[2:2] = ["--name", name]
        try:
            return subprocess.call(command)
        except KeyboardInterrupt:
            subprocess.run(["docker", "stop", "--time", "2", name], check=False)
            return 130
    except (ValueError, OSError) as error:
        cli.exit(1, f"Erro: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
