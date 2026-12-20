"""Publish Mini to a private GitHub repository using the local gh login."""
import argparse
import json
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(*args, capture=False, check=True):
    return subprocess.run(args, cwd=ROOT, text=True, capture_output=capture, check=check)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-watch", action="store_true", help="Não aguardar o CI")
    args = parser.parse_args()
    try:
        run("gh", "auth", "status")
        owner = run("gh", "api", "user", "--jq", ".login", capture=True).stdout.strip()
        if not owner:
            raise ValueError("Não foi possível identificar a conta GitHub.")
        repo = f"{owner}/Mini-Lang"
        if "origin" in run("git", "remote", capture=True).stdout.splitlines():
            raise ValueError("O remoto origin já existe. Confira git remote -v.")
        sha = run("git", "rev-parse", "--verify", "HEAD", capture=True).stdout.strip()
        run("gh", "repo", "create", repo, "--private", "--source", ".", "--remote", "origin")
        run("git", "-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential",
            "push", "-u", "origin", "main")
        print(f"Publicado em https://github.com/{repo}", flush=True)
        if args.no_watch:
            return 0
        for _ in range(12):
            result = run("gh", "run", "list", "--repo", repo, "--commit", sha,
                         "--limit", "1", "--json", "databaseId", capture=True)
            runs = json.loads(result.stdout)
            if runs:
                run("gh", "run", "watch", str(runs[0]["databaseId"]), "--repo", repo, "--exit-status")
                return 0
            time.sleep(5)
        print(f"CI ainda não apareceu. Consulte https://github.com/{repo}/actions")
        return 0
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Falha: {error}")
        print("Se a criação ocorreu, confira git remote -v antes de tentar novamente.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
