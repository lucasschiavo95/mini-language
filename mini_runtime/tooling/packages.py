"""Create projects and add local packages to them."""
import json
import shutil

from mini_runtime.tooling.package_lock import package_path, write_lock, write_manifest
from mini_runtime.tooling.package_metadata import NAME, digest


def initialize(directory):
    directory.mkdir(parents=True, exist_ok=True)
    manifest = directory / "mini.json"
    example = directory / "main.mini"
    if manifest.exists() or example.exists():
        raise ValueError("mini.json ou main.mini já existe")
    write_manifest(directory, {"name": directory.resolve().name, "dependencies": {}})
    example.write_text('let mensagem: string = "Olá, Mini!"\nprint(mensagem)\n', encoding="utf-8")
    write_lock(directory)


def package_add(source, root):
    source = source.resolve()
    if not source.is_file() or source.suffix != ".mini" or not NAME.fullmatch(source.stem):
        raise ValueError("Informe um arquivo .mini com nome de identificador")
    manifest = root / "mini.json"
    if not manifest.exists():
        raise ValueError("Execute mini init no projeto primeiro")
    data = json.loads(manifest.read_text(encoding="utf-8-sig"))
    name = source.stem
    checksum = digest(source.read_bytes())
    target = package_path(root, name)
    if target.exists() and digest(target.read_bytes()) != checksum:
        raise ValueError(f"Pacote {name} já existe com conteúdo diferente")
    target.parent.mkdir(parents=True, exist_ok=True)
    if source != target.resolve():
        shutil.copyfile(source, target)
    data.setdefault("dependencies", {})[name] = {"sha256": checksum}
    write_manifest(root, data)
    write_lock(root)
