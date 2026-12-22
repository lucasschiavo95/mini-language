"""Create projects and add local packages to them."""
from mini_runtime.tooling.package_lock import load_manifest, save_manifest, store_module
from mini_runtime.tooling.package_metadata import NAME, digest


def initialize(directory):
    directory.mkdir(parents=True, exist_ok=True)
    manifest = directory / "mini.json"
    example = directory / "main.mini"
    if manifest.exists() or example.exists():
        raise ValueError("mini.json ou main.mini já existe")
    example.write_text('let mensagem: string = "Olá, Mini!"\nprint(mensagem)\n', encoding="utf-8")
    save_manifest(directory, {"name": directory.resolve().name, "dependencies": {}})


def package_add(source, root):
    source = source.resolve()
    if not source.is_file() or source.suffix != ".mini" or not NAME.fullmatch(source.stem):
        raise ValueError("Informe um arquivo .mini com nome de identificador")
    if not (root / "mini.json").exists():
        raise ValueError("Execute mini init no projeto primeiro")
    manifest = load_manifest(root)
    data = source.read_bytes()
    store_module(root, source.stem, data)
    manifest.setdefault("dependencies", {})[source.stem] = {"sha256": digest(data)}
    save_manifest(root, manifest)
