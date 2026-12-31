"""Resolve imports and join module functions into one program."""
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path

from mini_runtime.frontend.ast_nodes import (
    DECLARATIONS, NODE_FIELDS, Assign, Enum, Extern, Function, FunctionName, Import, Literal, Member, Struct, TypeAlias, Unpack, Variable,
    dotted, without_tests,
)
from mini_runtime.frontend.closures import member_call, resolve
from mini_runtime.frontend.compiler import parse_source
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.frontend.enums import refuse_hidden
from mini_runtime.frontend.lowering import at
from mini_runtime.frontend.methods import owner
from mini_runtime.frontend.source import read_source
from mini_runtime.semantics.typesystem import BUILTINS, REPLACEABLE_BUILTINS, RESERVED_TYPES, TASK_STARTERS, generic, is_tuple, split_type


# Names given to types that use others could otherwise grow without end, as in type B = fn(A, A), type C = fn(B, B)...
MAX_TYPE_LENGTH = 2000


def project_root(directory):
    """Return the nearest directory with a manifest, or the directory itself."""
    directory = Path(directory).resolve()
    return next((path for path in (directory, *directory.parents) if (path / "mini.json").is_file()), directory)


def names_variable(node):
    """Tell whether an expression like name.field starts at a variable, which may have the name of a module."""
    while isinstance(node, Member):
        node = node.value
    return getattr(node, "bound", False)


def belongs_to_module(node, names):
    """Tell whether a node is an expression like module.name."""
    return (isinstance(node, Member) and isinstance(node.value, Variable) and node.value.name in names.modules
            and not names_variable(node))


def value_in_module(name, names):
    """Tell whether a call like module.name.method(...) starts at a constant or variant of a module."""
    parts = name.split(".")
    value = ".".join(parts[:2])
    return value in names.constants or len(parts) > 3 and value in names.enums


def type_bases(kind):
    """Return the name of every type written in a type."""
    base, args = split_type(kind)
    return [base, *(name for arg in args if arg for name in type_bases(arg))]


def too_large(node):
    return SourceError(f"o tipo {node.name} é grande demais; use uma struct para parte dele", node.token)


def check_module(nodes, name):
    """Refuse a module with anything that runs when it is imported, other than constants."""
    for node in nodes:
        if isinstance(node, Assign) and node.declared and node.constant:
            continue
        if not isinstance(node, (Import, Function, Struct, Enum, TypeAlias)):
            hint = f"; use const {node.name} = ..." if isinstance(node, Assign) and node.declared else ""
            if isinstance(node, Unpack):
                hint = "; declare cada constante com seu próprio const"
            raise SourceError(f"Módulo {name} só pode conter funções, estruturas, enums, tipos, constantes e importações{hint}", node.token)


@dataclass
class Names:
    """Internal names of what a file can use, by the way it writes them.

    What belongs to a module has the name of the module in front, so that messages and other modules can tell it.
    """
    prefix: str = ""
    functions: dict = field(default_factory=dict)
    types: dict = field(default_factory=dict)
    constants: dict = field(default_factory=dict)
    enums: set = field(default_factory=set)
    modules: dict = field(default_factory=dict)  # The prefix of each imported module.
    aliases: dict = field(default_factory=dict)  # The type that each name given with type stands for.

    def include(self, module, names):
        self.modules[module] = names.prefix
        for own, others in ((self.functions, names.functions), (self.types, names.types), (self.constants, names.constants),
                            (self.aliases, names.aliases)):
            own.update({f"{module}.{name}": internal for name, internal in others.items()})
        self.enums.update(f"{module}.{name}" for name in names.enums)

    def add(self, names):
        """Add the names that a module declares."""
        self.prefix = names.prefix
        self.functions.update(names.functions)
        self.types.update(names.types)
        self.constants.update(names.constants)
        self.enums.update(names.enums)

    def known(self, name):
        """Tell whether a dotted name starts at an imported module or at a type of the file."""
        head = name.partition(".")[0]
        return head in self.modules or head in self.types

    def internal(self, name):
        """Return the internal form of a name that nothing declares, as errors show it."""
        head, dot, rest = name.partition(".")
        if dot:
            return self.modules.get(head, self.types.get(head, head) + dot) + rest
        return self.prefix + name

    def constructor(self, name):
        """Return the internal name of a structure or variant, or None."""
        owner, _, variant = name.rpartition(".")
        return f"{self.types[owner]}.{variant}" if owner in self.enums else self.types.get(name)


class Linker:
    """Local modules export functions, structures, enums and constants and may import other modules."""

    def __init__(self, overlays=None):
        self.overlays = {Path(p).resolve(): s for p, s in (overlays or {}).items()}
        self.loaded = {}
        self.loading = set()
        self.declarations = []
        self.tuples = {}
        self.constants = []  # Declarations that run before the program, in the order of the imports.
        self.sources = {}
        self.builtins_used = {}
        self.origins = {}  # The file and the name of each declaration of a module.
        self.prefixes = set()
        self.missing = []
        self.type_params = ()  # Those of the function or type being rewritten.
        self.methods = set()  # Internal names, which no call can use.

    def rewrite(self, value, names):
        """Replace the names that the file uses by the internal ones and return the node."""
        if isinstance(value, list):
            value[:] = [self.rewrite(item, names) for item in value]
        elif isinstance(value, tuple):
            return tuple(self.rewrite(item, names) for item in value)
        parts = NODE_FIELDS[type(value)]
        if parts is None:
            return value
        replacement = getattr(self, f"rewrite_{type(value).__name__}", self.unchanged)(value, names)
        if replacement is not None:
            return replacement
        for part in parts:
            setattr(value, part, self.rewrite(getattr(value, part), names))
        return value

    # Each method below changes the names that a node has, or returns another one to take its place.

    def unchanged(self, node, names):
        """The names of this node are all in the nodes inside it."""

    def rewrite_Member(self, node, names):
        if belongs_to_module(node, names):
            return self.module_member(node, names)
        if isinstance(node.value, Variable) and not names_variable(node):
            self.missing.append((dotted(node), node.token, False))
        return None

    def rewrite_SetField(self, node, names):
        if belongs_to_module(node.target, names):
            name = dotted(node.target)
            raise SourceError(f"{name} pertence ao módulo {name.partition('.')[0]} e não pode ser alterado", node.target.token)

    rewrite_Update = rewrite_SetField

    def rewrite_FunctionName(self, node, names):
        node.name = names.functions.get(node.name, node.name)

    def rewrite_Assign(self, node, names):
        if getattr(node, "top_level", False):
            node.name = names.constants.get(node.name, node.name)
        # Without let, the name could be a variable of the program that imports the module.
        node.undeclared = bool(names.prefix) and not node.declared and not node.bound
        node.type_name = self.type_name(node.type_name, names, node.token)

    def rewrite_Unpack(self, node, names):
        node.structure = self.type_name(node.structure, names, node.token)
        node.type_name = self.type_name(node.type_name, names, node.token)

    def rewrite_Shape(self, node, names):
        if "." in node.name:
            node.structure = self.type_name(node.name, names, node.token)
        elif node.structure and not is_tuple(node.structure):  # It may also be a variant, which only the type of the value tells.
            node.structure = names.types.get(node.name, names.prefix + node.name)

    def declare_type_params(self, node, names):
        if any(name in names.types or name in names.aliases for name in node.type_params):
            raise SourceError("parâmetro de tipo duplicado ou reservado", node.token)
        self.type_params = node.type_params

    def rewrite_Function(self, node, names):
        self.declare_type_params(node, names)
        self.rewrite_Lambda(node, names)

    def rewrite_Lambda(self, node, names):
        node.params = self.typed(node.params, names, node.token)
        node.result_type = self.type_name(node.result_type, names, node.token)

    def rewrite_Struct(self, node, names):
        self.declare_type_params(node, names)
        node.fields = self.typed(node.fields, names, node.token)

    def rewrite_Enum(self, node, names):
        self.declare_type_params(node, names)
        node.variants = [(name, self.typed(parts, names, node.token)) for name, parts in node.variants]

    def rewrite_Variable(self, node, names):
        name = node.name
        if getattr(node, "bound", False):
            if node.top_level:
                node.name = names.constants.get(name, name)
        elif name in names.types:
            node.name = names.types[name]
        elif names.prefix and name not in BUILTINS and name not in names.modules:
            # Without the prefix it could name a variable of the program that imports the module.
            node.name = names.prefix + name

    def module_member(self, node, names):
        """Return the node of an expression like module.name."""
        name = dotted(node)
        if name in names.functions:
            return at(node.token, FunctionName(names.functions[name]))
        internal = names.constants.get(name) or names.types.get(name) or names.internal(name)
        result = at(node.token, Variable(internal))
        result.bound = result.top_level = name in names.constants
        return result

    def rewrite_Call(self, node, names):
        """A field of a constant gives another call to rewrite in the place of this one."""
        if is_tuple(node.name):
            return None
        if node.name in TASK_STARTERS and node.args and not getattr(node, "calls_value", False):
            # These built-ins receive the function name as a literal string.
            target = node.args[0]
            if isinstance(target, Member) and dotted(target) in names.functions:
                node.args[0] = at(target.token, Literal(names.functions[dotted(target)]))
            elif isinstance(target, Literal) and type(target.value) is str:
                target.value = names.functions.get(target.value) or self.unknown(target.value, names, target.token)
                self.refuse_method(target.value, target.token)
        if hasattr(node, "variable"):
            if node.top_level:
                node.variable = names.constants.get(node.variable, node.variable)
        elif node.name in names.constants:
            node.name = node.variable = names.constants[node.name]
            node.calls_value = True
        elif value_in_module(node.name, names):
            return self.rewrite(member_call(node), names)
        internal = names.functions.get(node.name) or names.constructor(node.name)
        if internal:
            node.name = internal
        elif node.name in names.aliases:
            raise SourceError(f"{node.name} não cria valores, pois é outro nome para {names.aliases[node.name]}", node.token)
        elif node.name in BUILTINS:
            if names.prefix and node.name in REPLACEABLE_BUILTINS:
                self.builtins_used.setdefault(node.name, node.token)
        elif not hasattr(node, "variable"):
            node.name = self.unknown(node.name, names, node.token)
        self.refuse_method(node.name, node.token)
        return None

    def refuse_method(self, name, token):
        if name in self.methods:
            method = name.rpartition(".")[2]
            raise SourceError(f"{method} é um método; escreva valor.{method}(...)", token)

    def unknown(self, name, names, token):
        """Return the internal form of a name that the file does not have."""
        if "." in name and not names.known(name):
            self.missing.append((name, token, bool(names.prefix)))
        return names.internal(name)

    def typed(self, pairs, names, token):
        return [(name, self.type_name(kind, names, token)) for name, kind in pairs]

    def type_name(self, name, names, token):
        if name is None:
            return None
        base, args = split_type(name)
        if base in names.aliases and base not in self.type_params:
            if args:
                raise SourceError(f"{base} não recebe tipos, pois é outro nome para {names.aliases[base]}", token)
            return names.aliases[base]
        if "." in base and base not in names.types:
            base = self.unknown(base, names, token)
        elif names.prefix and not is_tuple(base) and base not in names.types and base not in (*RESERVED_TYPES, "fn", "?", *self.type_params):
            base = names.prefix + base  # It could be a type of the program that imports the module.
        base = names.types.get(base, base)
        return generic(base, *(self.type_name(arg, names, token) for arg in args)) if args else base

    def expand_aliases(self, nodes, names):
        """Find the type that each name given with type stands for and return those of the file."""
        pending = {}
        for node in nodes:
            if isinstance(node, DECLARATIONS):
                if node.name in pending and TypeAlias in (type(node), type(pending[node.name])):
                    raise SourceError(f"nome já declarado: {node.name}", node.token)
                pending[node.name] = node
        enums = {names.types[name] for name in names.enums} | {names.prefix + node.name for node in nodes if isinstance(node, Enum)}
        pending = {name: node for name, node in pending.items() if isinstance(node, TypeAlias)}
        found = {}

        def expand(node, inside):
            if node.name in RESERVED_TYPES:
                raise SourceError(f"{node.name} já é um tipo da linguagem", node.token)
            if node.name in inside:
                raise SourceError(f"o tipo {node.name} é feito dele mesmo; use uma struct", node.token)
            if len(inside) > MAX_TYPE_LENGTH // 20:
                raise too_large(node)
            if node.name not in found:
                for name in type_bases(node.kind):
                    if name in pending:
                        expand(pending[name], (*inside, node.name))
                kind = self.type_name(node.kind, names, node.token)
                if len(kind) > MAX_TYPE_LENGTH:
                    raise too_large(node)
                node.kind = found[node.name] = names.aliases[node.name] = kind
                if split_type(node.kind) == (node.kind, ()) and node.kind not in RESERVED_TYPES:
                    names.types[node.name] = node.kind  # The new name also creates and matches values.
                    if node.kind in enums:
                        names.enums.add(node.name)

        self.type_params = ()
        for node in pending.values():
            expand(node, ())
        return found

    def check_missing(self):
        """Refuse something of a module that the file did not import."""
        for name, token, in_module in self.missing:
            owner = name if name in self.origins else name.rpartition(".")[0]
            if owner in self.origins:
                raise SourceError(f"para usar {owner}, escreva import {self.origins[owner][0].stem}", token)
            if in_module:
                # An enum of the program that imports the module could have this name.
                raise SourceError(f"nome não declarado: {name}", token)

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
            nodes = without_tests(parse_source(source, source_name=str(path)))
        except SourceError:
            raise
        except FileNotFoundError:
            raise ValueError(f"Módulo {path.name} não encontrado em {path.parent}") from None
        except (ValueError, OSError) as error:
            raise ValueError(f"Módulo {path.name}: {error}") from None
        check_module(nodes, path.name)
        return nodes

    def imports(self, nodes, directory):
        """Return the names that the imports of a file give access to."""
        names, enums, used = Names(), {node.name: node.token for node in nodes if isinstance(node, Enum)}, {}
        for node in nodes:
            if isinstance(node, Import):
                if node.local in enums:
                    raise SourceError(f"{node.local} já é o nome de um módulo importado", enums[node.local])
                if used.setdefault(node.local, node.name) != node.name:
                    raise SourceError(f"{node.local} já é o nome de um módulo importado", node.token)
                try:
                    exports = self.load(node.name, directory)
                except SourceError:
                    raise
                except (ValueError, OSError) as error:
                    raise SourceError(str(error), node.token) from None
                names.include(node.local, exports)
        refuse_hidden(nodes, {name.partition(".")[0] for name in names.enums}, "módulo importado")
        return names

    def prefix(self, path):
        """Choose how the names of a module appear in messages, which is its own name unless two modules share it."""
        name, number = path.stem, 1
        while name in self.prefixes:
            number += 1
            name = f"{path.stem}_{number}"
        self.prefixes.add(name)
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
            exports = Names(self.prefix(path))
            declared = [node for node in self.keep_tuples(nodes) if not isinstance(node, Import)]
            for node in declared:
                self.export(node, exports, path)
            refuse_hidden(declared, exports.enums)
            names = self.imports(nodes, path.parent)
            resolve(declared, [node.local for node in nodes if isinstance(node, Import)])
            names.add(exports)
            for name, kind in self.expand_aliases(declared, names).items():
                exports.aliases[name] = kind
                if name in names.types:
                    exports.types[name] = kind
                if name in names.enums:
                    exports.enums.add(name)
            for node in declared:
                self.type_params = ()
                self.rewrite(node, names)
                node.name, node.module = exports.prefix + node.name, exports.prefix
                (self.constants if isinstance(node, Assign) else self.declarations).append(node)
            self.loaded[path] = exports
            return exports
        finally:
            self.loading.remove(path)

    def export(self, node, exports, path):
        """Give a declaration of a module its internal name."""
        if isinstance(node, TypeAlias):
            return  # Nothing keeps its name.
        group = {Function: exports.functions, Assign: exports.constants}.get(type(node), exports.types)
        for others in (exports.functions, exports.constants, exports.types):
            # The checker reports other repeated names.
            if others is not group and node.name in others:
                label = "função duplicada ou reservada" if isinstance(node, Function) else "nome repetido no módulo"
                raise SourceError(f"{label}: {node.name}", node.token)
        group[node.name] = exports.prefix + node.name
        if isinstance(node, Function) and node.method:
            self.methods.add(exports.prefix + node.name)
        self.origins[exports.prefix + node.name] = path, node.name
        if isinstance(node, Enum):
            exports.enums.add(node.name)

    def link(self, nodes, directory, tests=False):
        """Join a program and its modules. Test blocks stay only if asked for, and never those of the modules."""
        nodes = nodes if tests else without_tests(nodes)
        self.root = project_root(directory)
        methods = [node for node in nodes if isinstance(node, Function) and node.method]
        self.methods.update(node.name for node in methods)
        # What belongs to a module must not look like the variants of an enum or like a method.
        self.prefixes.update(node.name for node in nodes if isinstance(node, Enum))
        self.prefixes.update(map(owner, methods))
        names = self.imports(nodes, Path(directory))
        root = [node for node in self.keep_tuples(nodes) if not isinstance(node, Import)]
        for node in root:
            if isinstance(node, (Function, Extern, Struct, Enum)) and node.name in self.builtins_used:
                module = Path(self.builtins_used[node.name].source).name
                raise SourceError(f"o módulo {module} usa a função {node.name} da linguagem; escolha outro nome", node.token)
        resolve(root, [node.local for node in nodes if isinstance(node, Import)])
        self.expand_aliases(root, names)
        self.rewrite(root, names)
        self.check_missing()
        return [self.tuples[name] for name in sorted(self.tuples)] + self.declarations + self.constants + root

    def keep_tuples(self, nodes):
        """Set aside the structures of the tuples, which all files share, and return the other nodes."""
        own = [node for node in nodes if isinstance(node, Struct) and is_tuple(node.name)]
        for node in own:
            self.tuples.setdefault(node.name, node)
        return [node for node in nodes if not (isinstance(node, Struct) and is_tuple(node.name))] if own else nodes


def link(nodes, directory, overlays=None, tests=False):
    return Linker(overlays).link(nodes, directory, tests)
