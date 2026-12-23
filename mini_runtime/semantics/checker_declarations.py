"""Register and validate top-level declarations."""
from mini_runtime.frontend.ast_nodes import Enum, Extern, Function, Struct
from mini_runtime.frontend.closures import resolve
from mini_runtime.frontend.defaults import fill_defaults, parameters
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.frontend.enums import collect
from mini_runtime.semantics.checker_scope import Scope
from mini_runtime.semantics.checker_statements import NO_VALUE
from mini_runtime.semantics.typesystem import RESERVED_BUILTINS, RESERVED_TYPES


def reserved(name):
    """Tell whether a type, which may belong to a module, has a name of the language."""
    name = name.rpartition(".")[2]
    return name in RESERVED_BUILTINS or name in RESERVED_TYPES


class DeclarationChecks:
    def declaration_attempt(self, action, *args):
        try:
            action(*args)
            return True
        except SourceError as error:
            if not self.collect_errors:
                raise
            self.errors.append(error)
            return False

    def register_enum(self, node):
        if reserved(node.name):
            self.error(node, f"enum com nome reservado: {node.name}")

    def register_struct(self, node):
        if node.name in self.structs or node.name in self.enums or reserved(node.name):
            self.error(node, f"estrutura duplicada ou reservada: {node.name}")
        fields = dict(node.fields)
        if len(fields) != len(node.fields):
            self.error(node, "campo duplicado")
        self.structs[node.name] = fields
        self.defaults[node.name] = {name for name, _ in node.defaults}

    def register_function(self, node):
        if node.name in self.functions or node.name in self.structs or node.name in self.enums or node.name in RESERVED_BUILTINS:
            self.error(node, f"função duplicada ou reservada: {node.name}")
        if any(t is None for _, t in node.params):
            self.error(node, "declare o tipo dos parâmetros, como em (nome: string)")
        if len({name for name, _ in node.params}) != len(node.params):
            self.error(node, "parâmetro duplicado")
        if len(set(node.type_params)) != len(node.type_params) or set(node.type_params) & (
            RESERVED_TYPES | set(self.structs) | set(self.enums)
        ):
            self.error(node, "parâmetro de tipo duplicado ou reservado")
        if isinstance(node, Extern) and (not node.library or not node.symbol or any(
            t not in ("int", "float", "bool", "string") for t in [node.result_type, *(t for _, t in node.params)]
        )):
            self.error(node, "extern exige tipos primitivos e biblioteca e símbolo válidos")
        self.validate_type(node, node.result_type, node.type_params)
        for _, annotation in node.params:
            self.validate_type(node, annotation, node.type_params)
        self.functions[node.name] = node
        self.defaults[node.name] = {name for name, _ in getattr(node, "defaults", ())}

    def check_default(self, value, expected):
        if expected is None:
            return  # The missing type was already reported.
        self.require(value, self.contextual(value, Scope(), expected), expected)

    def check(self, nodes):
        self.modules = {node.token.source: node.module for node in nodes if hasattr(node, "module")}
        self.enums = collect(nodes)
        resolve(nodes)
        self.completion = fill_defaults(nodes)
        for node in nodes:
            if isinstance(node, Struct):
                self.declaration_attempt(self.register_struct, node)
            elif isinstance(node, Enum):
                self.declaration_attempt(self.register_enum, node)
        for node in nodes:
            if isinstance(node, Struct):
                for _, annotation in node.fields:
                    self.declaration_attempt(self.validate_type, node, annotation)
            elif isinstance(node, Enum):
                for _, annotation in (field for _, fields in node.variants for field in fields):
                    self.declaration_attempt(self.validate_type, node, annotation)
            elif isinstance(node, (Function, Extern)):
                self.declaration_attempt(self.register_function, node)
        for node in nodes:
            for name, value in getattr(node, "defaults", ()):
                self.declaration_attempt(self.check_default, value, dict(parameters(node))[name])
        self.statements([n for n in nodes if not isinstance(n, (Function, Extern, Struct, Enum))], self.global_scope)
        for function in self.functions.values():
            if not isinstance(function, Extern):
                self.check_body(function)

    def check_body(self, function):
        self.type_vars, self.return_type = set(function.type_params), function.result_type
        scope = Scope(self.global_scope)
        scope.types.update(function.params)
        before = len(self.errors)
        returns = self.statements(function.body, scope, function.result_type or NO_VALUE)
        if function.result_type and not returns and len(self.errors) == before:
            self.declaration_attempt(self.error, function, f"a função {function.name} precisa retornar em todos os caminhos")
        self.type_vars, self.return_type = set(), None
