"""Pinned package manifests and reproducible installation."""
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from urllib.request import urlopen

NAME = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")
HASH = re.compile(r"[0-9a-f]{64}")


def read_manifest(root):
    data = json.loads((root / "mini.json").read_text(encoding="utf-8-sig"))
    deps = data.get("dependencies")
    if not isinstance(deps, dict):
        raise ValueError("Dependências inválidas")
    for name, dep in deps.items():
        if (not NAME.fullmatch(name) or not isinstance(dep, dict)
                or not isinstance(dep.get("sha256"), str) or not HASH.fullmatch(dep["sha256"])):
            raise ValueError("Dependência inválida")
        if ("registry" in dep) != ("version" in dep):
            raise ValueError("Registro ou versão ausente")
        if "version" in dep:
            from registry import validate, address
            validate(name, dep["version"])
            address(dep["registry"], name, dep["version"])
    return deps


def write_lock(root):
    root = Path(root)
    data = {"format": 1, "dependencies": read_manifest(root)}
    fd, temp = tempfile.mkstemp(dir=root, prefix=".mini-lock-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, indent=2, sort_keys=True, ensure_ascii=False)
            stream.write("\n")
        os.replace(temp, root / "mini.lock")
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def locked(root):
    root = Path(root)
    data = json.loads((root / "mini.lock").read_text(encoding="utf-8-sig"))
    deps = read_manifest(root)
    if data.get("format") != 1 or data.get("dependencies") != deps:
        raise ValueError("mini.lock diverge de mini.json; revise e execute mini pkg lock")
    return deps


def verify(root):
    root = Path(root)
    for name, dep in locked(root).items():
        path = root / "mini_packages" / name / (name + ".mini")
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != dep["sha256"]:
            raise ValueError(f"Hash do pacote {name} não confere ou arquivo ausente")


def sync(root):
    from registry import address, MAX_PACKAGE
    root = Path(root)
    for name, dep in locked(root).items():
        path = root / "mini_packages" / name / (name + ".mini")
        if path.exists():
            if hashlib.sha256(path.read_bytes()).hexdigest() != dep["sha256"]:
                raise ValueError(f"Hash do pacote {name} não confere")
            continue
        if "registry" not in dep:
            raise ValueError(f"Pacote local ausente: {name}")
        with urlopen(address(dep["registry"], name, dep["version"]), timeout=15) as response:
            data = response.read(MAX_PACKAGE + 1)
        if len(data) > MAX_PACKAGE or hashlib.sha256(data).hexdigest() != dep["sha256"]:
            raise ValueError(f"Hash do pacote {name} não confere")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    verify(root)

