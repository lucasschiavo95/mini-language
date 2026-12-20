"""Build version-matched release artifacts and checksums."""
import argparse
import hashlib
from pathlib import Path
import re

import mini_build


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tag", required=True)
    parser.add_argument("--output", type=Path, default=Path("dist"))
    args = parser.parse_args()
    project = (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    version = re.search(r'(?m)^version\s*=\s*"([^"]+)"', project)
    if not version or version.group(1) != mini_build.VERSION:
        parser.error("As versões de pyproject.toml e mini_build.py devem coincidir")
    if args.tag != f"v{mini_build.VERSION}":
        parser.error(f"A tag deve corresponder à versão v{mini_build.VERSION}")
    args.output.mkdir(parents=True, exist_ok=True)
    names = [mini_build.build_wheel(args.output), mini_build.build_sdist(args.output)]
    checksums = []
    for name in sorted(names):
        digest = hashlib.sha256((args.output / name).read_bytes()).hexdigest()
        checksums.append(f"{digest}  {name}")
    (args.output / "SHA256SUMS").write_text("\n".join(checksums) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
