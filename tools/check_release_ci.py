"""Require a successful main-branch push CI run for the release commit."""
import json
import subprocess
import sys


def approved(runs, sha):
    return any(run.get("headSha") == sha and run.get("status") == "completed"
               and run.get("conclusion") == "success" for run in runs)


def main():
    if len(sys.argv) != 2:
        raise SystemExit("Uso: python -m tools.check_release_ci COMMIT_SHA")
    sha = sys.argv[1]
    result = subprocess.run(
        ["gh", "run", "list", "--workflow", "ci.yml", "--branch", "main",
         "--event", "push", "--commit", sha, "--limit", "100",
         "--json", "headSha,status,conclusion"],
        check=True, capture_output=True, text=True,
    )
    if not approved(json.loads(result.stdout), sha):
        raise SystemExit("A CI de main ainda não aprovou este commit.")
    print("CI aprovada para o commit da release.")


if __name__ == "__main__":
    main()
