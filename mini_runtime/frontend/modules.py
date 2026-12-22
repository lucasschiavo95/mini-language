from dataclasses import fields, is_dataclass
from hashlib import sha256
import json
from pathlib import Path

from mini_runtime.frontend.compiler import parse_source
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.frontend.parser import Call, Function, Import, Literal
from mini_runtime.semantics.typesystem import BUILTINS


class Linker:
    """Local modules export top-level functions and may import other modules."""

    def __init__(self, overlays=None):
        self.overlays = {Path(p).resolve(): s for p, s in (overlays or {}).items()}
        self.loaded = {}
        self.loading = set()
        self.functions = []
        self.sources = {}

    def rewrite(self, value, names, prefix=""):
        if isinstance(value, Call):
            if value.name in ("spawn", "parallel_map") and value.args and isinstance(value.args[0], Literal):
                # These built-ins receive the function name as a literal string.
                target = value.args[0]
                if type(target.value) is str:
                    target.value = names.get(target.value, prefix + target.value)
            value.name = names.get(value.name, value.name if value.name in BUILTINS else prefix + value.name)
        if isinstance(value, (list, tuple)):
            for item in value:
                self.rewrite(item, names, prefix)
        elif is_dataclass(value):
            for field in fields(value):
                self.rewrite(getattr(value, field.name), names, prefix)
        return value

    def load(self, name, directory):
        path = (directory / (name + ".mini")).resolve()
        if path.parent != directory.resolve():
            raise ValueError("Caminho de módulo inválido")
        if not path.is_file() and path not in self.overlays:
            package = (self.root / "mini_packages" / name / (name + ".mini")).resolve()
            if package.is_file() and package.parent == (self.root / "mini_packages" / name).resolve():
                path = package
                if (self.root / "mini.lock").exists():
                    from mini_runtime.tooling.package_lock import locked
                    locked(self.root)
                manifest = self.root / "mini.json"
                try:
                    dependencies = json.loads(manifest.read_text(encoding="utf-8-sig"))["dependencies"]
                    dependency = dependencies[name]
                    expected = dependency["sha256"]
                except (OSError, ValueError, KeyError, TypeError):
                    raise ValueError(f"Pacote {name} sem hash no mini.json") from None
                from mini_runtime.tooling.package_lock import verify_signature
                verify_signature(self.root, name, dependency)
                if sha256(path.read_bytes()).hexdigest() != expected:
                    raise ValueError(f"Hash do pacote {name} não confere")
        if path in self.loading:
            raise ValueError(f"Importação circular: {name}")
        if path in self.loaded:
            return self.loaded[path]
        self.loading.add(path)
        try:
            try:
                from mini_runtime.frontend.source import read_source
                source = self.overlays[path] if path in self.overlays else read_source(path)
                self.sources[str(path)] = sha256(source.encode("utf-8")).hexdigest()
                nodes = parse_source(source, source_name=str(path))
            except SourceError:
                raise
            except (ValueError, OSError) as error:
                raise ValueError(f"Módulo {path.name}: {error}") from None
            if any(not isinstance(n, (Import, Function)) for n in nodes):
                raise ValueError(f"Módulo {path.name} só pode conter funções e importações")
            prefix = "__m" + sha256(str(path).encode()).hexdigest()[:16] + "."
            exports = {n.name: prefix + n.name for n in nodes if isinstance(n, Function)}
            names = dict(exports)
            for node in nodes:
                if isinstance(node, Import):
                    child = self.load(node.name, path.parent)
                    names.update({node.name + "." + k: v for k, v in child.items()})
            for node in nodes:
                if isinstance(node, Function):
                    self.rewrite(node, names, prefix)
                    node.name = exports[node.name]
                    self.functions.append(node)
            self.loaded[path] = exports
            return exports
        finally:
            self.loading.remove(path)

    def link(self, nodes, directory):
        self.root = Path(directory).resolve()
        for candidate in (self.root, *self.root.parents):
            if (candidate / "mini.json").is_file():
                self.root = candidate
                break
        names = {}
        for node in nodes:
            if isinstance(node, Import):
                exports = self.load(node.name, Path(directory))
                names.update({node.name + "." + k: v for k, v in exports.items()})
        root = [n for n in nodes if not isinstance(n, Import)]
        self.rewrite(root, names)
        return self.functions + root


def link(nodes, directory, overlays=None):
    return Linker(overlays).link(nodes, directory)







