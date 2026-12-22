"""Resolve imports and join module functions into one program."""
from dataclasses import fields, is_dataclass
from hashlib import sha256
from pathlib import Path

from mini_runtime.frontend.ast_nodes import Call, Enum, Function, Import, Literal
from mini_runtime.frontend.compiler import parse_source
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.frontend.source import read_source
from mini_runtime.semantics.typesystem import BUILTINS, REPLACEABLE_BUILTINS


def project_root(directory):
    """Return the nearest directory with a manifest, or the directory itself."""
    directory = Path(directory).resolve()
    return next((path for path in (directory, *directory.parents) if (path / "mini.json").is_file()), directory)


class Linker:
    """Local modules export top-level functions and may import other modules."""

    def __init__(self, overlays=None):
        self.overlays = {Path(p).resolve(): s for p, s in (overlays or {}).items()}
        self.loaded = {}
        self.loading = set()
        self.functions = []
        self.sources = {}
        self.builtins_used = {}

    def rewrite(self, value, names, prefix=""):
        if isinstance(value, Call):
            if value.name in ("spawn", "parallel_map") and value.args and isinstance(value.args[0], Literal):
                # These built-ins receive the function name as a literal string.
                target = value.args[0]
                if type(target.value) is str:
                    target.value = names.get(target.value, prefix + target.value)
            if prefix and value.name in REPLACEABLE_BUILTINS and value.name not in names:
                self.builtins_used.setdefault(value.name, value.token)
            value.name = names.get(value.name, value.name if value.name in BUILTINS else prefix + value.name)
        if isinstance(value, (list, tuple)):
            for item in value:
                self.rewrite(item, names, prefix)
        elif is_dataclass(value):
            for field in fields(value):
                self.rewrite(getattr(value, field.name), names, prefix)
        return value

    def locate(self, name, directory):
        """Find a module next to its importer or among the project packages."""
        path = (directory / (name + ".mini")).resolve()
        if path.parent != directory.resolve():
            raise ValueError("Caminho de módulo inválido")
        if path.is_file() or path in self.overlays:
            return path
        folder = (self.root / "mini_packages" / name).resolve()
        package = (folder / (name + ".mini")).resolve()
        if not package.is_file() or package.parent != folder:
            return path
        self.verify_package(name, package)
        return package

    def verify_package(self, name, path):
        from mini_runtime.packages.lock import load_manifest, locked, verify_signature
        if (self.root / "mini.lock").exists():
            locked(self.root)
        try:
            dependency = load_manifest(self.root)["dependencies"][name]
            expected = dependency["sha256"]
        except (OSError, ValueError, KeyError, TypeError):
            raise ValueError(f"Pacote {name} sem hash no mini.json") from None
        verify_signature(self.root, name, dependency)
        if sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f"Hash do pacote {name} não confere")

    def parse(self, path):
        try:
            source = self.overlays[path] if path in self.overlays else read_source(path)
            self.sources[str(path)] = sha256(source.encode("utf-8")).hexdigest()
            nodes = parse_source(source, source_name=str(path))
        except SourceError:
            raise
        except FileNotFoundError:
            raise ValueError(f"Módulo {path.name} não encontrado em {path.parent}") from None
        except (ValueError, OSError) as error:
            raise ValueError(f"Módulo {path.name}: {error}") from None
        if any(not isinstance(node, (Import, Function)) for node in nodes):
            raise ValueError(f"Módulo {path.name} só pode conter funções e importações")
        return nodes

    def imports(self, nodes, directory):
        """Map each qualified name imported by the nodes to its internal name."""
        names = {}
        for node in nodes:
            if isinstance(node, Import):
                try:
                    exports = self.load(node.name, directory)
                except SourceError:
                    raise
                except (ValueError, OSError) as error:
                    raise SourceError(str(error), node.token) from None
                names.update({f"{node.name}.{name}": internal for name, internal in exports.items()})
        return names

    def load(self, name, directory):
        path = self.locate(name, directory)
        if path in self.loading:
            raise ValueError(f"Importação circular: {name}")
        if path in self.loaded:
            return self.loaded[path]
        self.loading.add(path)
        try:
            nodes = self.parse(path)
            prefix = "__m" + sha256(str(path).encode()).hexdigest()[:16] + "."
            functions = [node for node in nodes if isinstance(node, Function)]
            exports = {node.name: prefix + node.name for node in functions}
            names = {**exports, **self.imports(nodes, path.parent)}
            for node in functions:
                self.rewrite(node, names, prefix)
                node.name = exports[node.name]
                self.functions.append(node)
            self.loaded[path] = exports
            return exports
        finally:
            self.loading.remove(path)

    def link(self, nodes, directory):
        self.root = project_root(directory)
        names = self.imports(nodes, Path(directory))
        root = [node for node in nodes if not isinstance(node, Import)]
        modules = {node.name for node in nodes if isinstance(node, Import)}
        for node in root:
            if isinstance(node, Enum) and node.name in modules:
                raise SourceError(f"{node.name} já é o nome de um módulo importado", node.token)
            if isinstance(node, Function) and node.name in self.builtins_used:
                module = Path(self.builtins_used[node.name].source).name
                raise SourceError(f"o módulo {module} usa a função {node.name} da linguagem; escolha outro nome", node.token)
        self.rewrite(root, names)
        return self.functions + root


def link(nodes, directory, overlays=None):
    return Linker(overlays).link(nodes, directory)
