"""Install Mini in a virtual environment on Windows, Linux, or macOS."""
import argparse
import os
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--venv", type=Path, default=ROOT / ".venv", help="Diretório do ambiente virtual")
    mode.add_argument("--user", action="store_true", help="Instalar no ambiente de usuário do Python")
    args = cli.parse_args()
    try:
        if args.user:
            python = Path(sys.executable)
            extra = ["--user"]
        else:
            env = args.venv.resolve()
            if env.exists() and any(env.iterdir()) and not (env / "pyvenv.cfg").is_file():
                raise ValueError("O diretório existe e não é um ambiente virtual")
            if not (env / "pyvenv.cfg").is_file():
                venv.EnvBuilder(with_pip=True).create(env)
            python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
            extra = []
        subprocess.run([str(python), "-m", "pip", "install", "--no-index",
                        "--no-build-isolation", *extra, str(ROOT)], check=True)
        print("Mini instalado. Para verificar a versão execute")
        if args.user:
            print("mini --version")
        else:
            executable = python.parent / ("mini.exe" if os.name == "nt" else "mini")
            print(subprocess.list2cmdline([str(executable), "--version"]) if os.name == "nt"
                  else f"{str(executable)!r} --version")
        return 0
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Falha na instalação: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
