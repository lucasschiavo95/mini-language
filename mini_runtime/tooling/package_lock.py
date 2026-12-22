"""Pinned package manifests and reproducible installation."""
import json
import os
import tempfile
from pathlib import Path

from mini_runtime.tooling.package_metadata import CHECKSUM, NAME, digest


def package_path(root, name):
    return Path(root) / "mini_packages" / name / (name + ".mini")


def write_manifest(root, data):
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    (Path(root) / "mini.json").write_text(text, encoding="utf-8")


def read_manifest(root):
    data = json.loads((root / "mini.json").read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("Manifesto inválido")
    deps = data.get("dependencies")
    if not isinstance(deps, dict):
        raise ValueError("Dependências inválidas")
    for name, dep in deps.items():
        if (not NAME.fullmatch(name) or not isinstance(dep, dict)
                or not isinstance(dep.get("sha256"), str) or not CHECKSUM.fullmatch(dep["sha256"])):
            raise ValueError("Dependência inválida")
        if ("registry" in dep) != ("version" in dep):
            raise ValueError("Registro ou versão ausente")
        if "attestation" in dep:
            if "version" not in dep or "registry" not in dep:
                raise ValueError("Assinatura exige registro e versão")
            from mini_runtime.tooling.signatures import validate_attestation
            validate_attestation(dep["attestation"])
        if "version" in dep:
            from mini_runtime.tooling.registry import validate, address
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
    if not isinstance(data, dict) or data.get("format") != 1 or data.get("dependencies") != deps:
        raise ValueError("mini.lock diverge de mini.json; revise e execute mini pkg lock")
    for name, dep in deps.items():
        for child, version in dep.get("attestation", {}).get("dependencies", {}).items():
            if (child not in deps or deps[child].get("version") != version
                    or deps[child].get("registry") != dep.get("registry")):
                raise ValueError(f"Dependência assinada ausente ou divergente: {name} -> {child}")
    return deps


def verify(root):
    root = Path(root)
    for name, dep in locked(root).items():
        verify_signature(root, name, dep)
        path = package_path(root, name)
        if not path.is_file() or digest(path.read_bytes()) != dep["sha256"]:
            raise ValueError(f"Hash do pacote {name} não confere ou arquivo ausente")


def verify_signature(root, name, dep):
    if "attestation" in dep:
        from mini_runtime.tooling.signatures import verify
        verify(root, name, dep["version"], dep["sha256"], dep["attestation"])
    elif "registry" in dep and dep.get("unsigned") is not True:
        raise ValueError(f"Pacote remoto sem assinatura: {name}")


def sync(root):
    from mini_runtime.tooling.registry import address, open_registry, MAX_PACKAGE
    root = Path(root)
    for name, dep in locked(root).items():
        verify_signature(root, name, dep)
        path = package_path(root, name)
        if path.exists():
            if digest(path.read_bytes()) != dep["sha256"]:
                raise ValueError(f"Hash do pacote {name} não confere")
            continue
        if "registry" not in dep:
            raise ValueError(f"Pacote local ausente: {name}")
        with open_registry(address(dep["registry"], name, dep["version"])) as response:
            data = response.read(MAX_PACKAGE + 1)
        if len(data) > MAX_PACKAGE or digest(data) != dep["sha256"]:
            raise ValueError(f"Hash do pacote {name} não confere")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    verify(root)

