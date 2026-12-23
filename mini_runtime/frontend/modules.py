"""Resolve imports and join module functions into one program."""
from dataclasses import dataclass, field, fields, is_dataclass
from hashlib import sha256
from pathlib import Path

from mini_runtime.frontend.ast_nodes import Assign, Call, Enum, Extern, Function, FunctionName, Import, Lambda, Literal, Member, Struct, Variable
from mini_runtime.frontend.closures import resolve
from mini_runtime.frontend.compiler import parse_source
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.frontend.enums import refuse_hidden
from mini_runtime.frontend.lowering import at
from mini_runtime.frontend.source import read_source
from mini_runtime.semantics.typesystem import BUILTINS, REPLACEABLE_BUILTINS, TASK_STARTERS, generic, split_type


def project_root(directory):
    """Return the nearest directory with a manifest, or the directory itself."""
    directory = Path(directory).resolve()
    return next((path for path in (directory, *directory.parents) if (path / "mini.json").is_file()), directory)


def dotted(node):
    """Return the text of an expression like module.Type, or None for any other."""
    if isinstance(node, Variable):
        return node.name
    owner = dotted(node.value) if isinstance(node, Member) else None
    return owner and f"{owner}.{node.name}"


def names_variable(node):
    """Tell whether an expression like name.field starts at a variable, which may have the name of a module."""
    while isinstance(node, Member):
        node = node.value
    return getattr(node, "bound", False)


@dataclass
class Names:
    """Internal names of the functions and types that a file can use, by the way it writes them."""
    functions: dict = field(default_factory=dict)
    types: dict = field(default_factory=dict)
    enums: set = field(default_factory=set)

    def include(self, module, names):
        self.functions.update({f"{module}.{name}": internal for name, internal in names.functions.items()})
        self.types.update({f"{module}.{name}": internal for name, internal in names.types.items()})
        self.enums.update(f"{module}.{name}" for name in names.enums)

    def constructor(self, name):
        """Return the internal name of a structure or variant, or None."""
        owner, _, variant = name.rpartition(".")
        return f"{self.types[owner]}.{variant}" if owner in self.enums else self.types.get(name)


class Linker:
    """Local modules export top-level functions, structures and enums and may import other modules."""

    def __init__(self, overlays=None):
        self.overlays = {Path(p).resolve(): s for p, s in (overlays or {}).items()}
        self.loaded = {}
        self.loading = set()
        self.declarations = []
        self.sources = {}
        self.builtins_used = {}
        self.origins = {}  # The file and the name of each type declared in a module.
        self.type_prefixes = set()
        self.missing = []

    def rewrite(self, value, names, prefix=""):
        """Replace the names of functions and types by the internal ones and return the node."""
        if isinstance(value, list):
            value[:] = [self.rewrite(item, names, prefix) for item in value]
        elif isinstance(value, tuple):
            return tuple(self.rewrite(item, names, prefix) for item in value)
        if not is_dataclass(value):
            return value
        if isinstance(value, (Member, Variable)):
            name = dotted(value)
            if name in names.enums:
                return at(value.token, Variable(names.types[name]))
            if isinstance(value, Member) and name in names.functions and not names_variable(value):
                return at(value.token, FunctionName(names.functions[name]))
        elif isinstance(value, FunctionName):
            value.name = names.functions.get(value.name, value.name)
        elif isinstance(value, Call):
            self.rewrite_call(value, names, prefix)
        elif isinstance(value, Assign):
            value.type_name = self.type_name(value.type_name, names, value.token)
        elif isinstance(value, (Function, Lambda)):
            if isinstance(value, Function) and any(name in names.types for name in value.type_params):
                raise SourceError("parâmetro de tipo duplicado ou reservado", value.token)
            value.params = self.typed(value.params, names, value.token)
            value.result_type = self.type_name(value.result_type, names, value.token)
        elif isinstance(value, Struct):
            value.fields = self.typed(value.fields, names, value.token)
        elif isinstance(value, Enum):
            value.variants = [(name, self.typed(parts, names, value.token)) for name, parts in value.variants]
        for item in fields(value):
            setattr(value, item.name, self.rewrite(getattr(value, item.name), names, prefix))
        return value

    def rewrite_call(self, node, names, prefix):
        if node.name in TASK_STARTERS and node.args and not getattr(node, "calls_value", False):
            # These built-ins receive the function name as a literal string.
            target = node.args[0]
            if isinstance(target, Member) and dotted(target) in names.functions:
                node.args[0] = at(target.token, Literal(names.functions[dotted(target)]))
            elif isinstance(target, Literal) and type(target.value) is str:
                target.value = names.functions.get(target.value, prefix + target.value)
        internal = names.functions.get(node.name) or names.constructor(node.name)
        if internal:
            node.name = internal
        elif node.name in BUILTINS:
            if prefix and node.name in REPLACEABLE_BUILTINS:
                self.builtins_used.setdefault(node.name, node.token)
        elif not hasattr(node, "variable"):
            self.missing.append((node.name, node.token))
            node.name = prefix + node.name

    def typed(self, pairs, names, token):
        return [(name, self.type_name(kind, names, token)) for name, kind in pairs]

    def type_name(self, name, names, token):
        if name is None:
            return None
        base, args = split_type(name)
        if "." in base and base not in names.types:
            self.missing.append((base, token))
        base = names.types.get(base, base)
        return generic(base, *(self.type_name(arg, names, token) for arg in args)) if args else base

    def check_missing(self):
        """Refuse a type of a module that the file did not import."""
        for name, token in self.missing:
            owner = name if name in self.origins else name.rpartition(".")[0]
            if owner in self.origins:
                raise SourceError(f"para usar {owner}, escreva import {self.origins[owner][0].stem}", token)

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
        if any(not isinstance(node, (Import, Function, Struct, Enum)) for node in nodes):
            raise ValueError(f"Módulo {path.name} só pode conter funções, estruturas, enums e importações")
        return nodes

    def imports(self, nodes, directory):
        """Return the names that the imports of a file give access to."""
        names, enums = Names(), {node.name: node.token for node in nodes if isinstance(node, Enum)}
        for node in nodes:
            if isinstance(node, Import):
                if node.name in enums:
                    raise SourceError(f"{node.name} já é o nome de um módulo importado", enums[node.name])
                try:
                    exports = self.load(node.name, directory)
                except SourceError:
                    raise
                except (ValueError, OSError) as error:
                    raise SourceError(str(error), node.token) from None
                names.include(node.name, exports)
        refuse_hidden(nodes, {name.partition(".")[0] for name in names.enums}, "módulo importado")
        return names

    def type_prefix(self, path):
        """Choose how the types of a module appear in messages, which is its name unless two modules share it."""
        name, number = path.stem, 1
        while name in self.type_prefixes:
            number += 1
            name = f"{path.stem}_{number}"
        self.type_prefixes.add(name)
        return name + "."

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
            type_prefix = self.type_prefix(path)
            declared = [node for node in nodes if not isinstance(node, Import)]
            exports = Names()
            for node in declared:
                if isinstance(node, Function):
                    exports.functions[node.name] = prefix + node.name
                else:
                    exports.types[node.name] = type_prefix + node.name
                    self.origins[type_prefix + node.name] = path, node.name
                if isinstance(node, Enum):
                    exports.enums.add(node.name)
            for node in declared:
                if isinstance(node, Function) and node.name in exports.types:
                    raise SourceError(f"função duplicada ou reservada: {node.name}", node.token)
            refuse_hidden(declared, exports.enums)
            names = self.imports(nodes, path.parent)
            resolve(declared, [node.name for node in nodes if isinstance(node, Import)])
            names.functions.update(exports.functions)
            names.types.update(exports.types)
            names.enums.update(exports.enums)
            for node in declared:
                self.rewrite(node, names, prefix)
                node.name = (exports.functions if isinstance(node, Function) else exports.types)[node.name]
                self.declarations.append(node)
            self.loaded[path] = exports
            return exports
        finally:
            self.loading.remove(path)

    def link(self, nodes, directory):
        self.root = project_root(directory)
        # The types of a module must not look like the variants of an enum.
        self.type_prefixes.update(node.name for node in nodes if isinstance(node, Enum))
        names = self.imports(nodes, Path(directory))
        root = [node for node in nodes if not isinstance(node, Import)]
        for node in root:
            if isinstance(node, (Function, Extern, Struct, Enum)) and node.name in self.builtins_used:
                module = Path(self.builtins_used[node.name].source).name
                raise SourceError(f"o módulo {module} usa a função {node.name} da linguagem; escolha outro nome", node.token)
        resolve(root, [node.name for node in nodes if isinstance(node, Import)])
        self.rewrite(root, names)
        self.check_missing()
        return self.declarations + root


def link(nodes, directory, overlays=None):
    return Linker(overlays).link(nodes, directory)
