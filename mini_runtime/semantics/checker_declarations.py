"""Register and validate top-level declarations."""
from copy import deepcopy

from mini_runtime.frontend.ast_nodes import DECLARATIONS, Enum, ExpressionStatement, Extern, Function, Struct, TypeAlias, is_test
from mini_runtime.frontend.closures import resolve
from mini_runtime.frontend.defaults import fill_defaults, parameters
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.frontend.enums import collect
from mini_runtime.semantics.checker_scope import Scope
from mini_runtime.semantics.checker_statements import NO_VALUE
from mini_runtime.semantics.typesystem import RESERVED_BUILTINS, RESERVED_TYPES, is_tuple, split_type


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
        if node.type_params:
            self.type_params[node.name] = node.type_params

    def register_struct(self, node):
        if node.name in self.structs or node.name in self.enums or reserved(node.name):
            self.error(node, f"estrutura duplicada ou reservada: {node.name}")
        fields = dict(node.fields)
        if len(fields) != len(node.fields):
            self.error(node, "campo duplicado")
        self.structs[node.name] = fields
        self.struct_nodes[node.name] = node
        if node.type_params:
            self.type_params[node.name] = node.type_params
        self.defaults[node.name] = {name for name, _ in node.defaults}

    def register_function(self, node):
        if node.name in self.functions or node.name in self.structs or node.name in self.enums or node.name in RESERVED_BUILTINS:
            self.error(node, f"função duplicada ou reservada: {node.name}")
        if any(t is None for _, t in node.params):
            self.error(node, "declare o tipo dos parâmetros, como em (nome: string)")
        if len({name for name, _ in node.params}) != len(node.params):
            self.error(node, "parâmetro duplicado")
        self.check_type_params(node)
        if isinstance(node, Extern) and (not node.library or not node.symbol or any(
            t not in ("int", "float", "bool", "string") for t in [node.result_type, *(t for _, t in node.params)]
        )):
            self.error(node, "extern exige tipos primitivos e biblioteca e símbolo válidos")
        self.validate_type(node, node.result_type, node.type_params)
        for _, annotation in node.params:
            self.validate_type(node, annotation, node.type_params)
        self.functions[node.name] = node
        self.defaults[node.name] = {name for name, _ in getattr(node, "defaults", ())}

    def check_type_params(self, node):
        names = set(node.type_params)
        if len(names) != len(node.type_params) or any(name in RESERVED_TYPES or name in self.structs or name in self.enums for name in names):
            self.error(node, "parâmetro de tipo duplicado ou reservado")

    def declared_fields(self, node):
        """Return the fields of a structure or of all variants of an enum."""
        return node.fields if isinstance(node, Struct) else [field for _, fields in node.variants for field in fields]

    def register_fields(self, node):
        self.declaration_attempt(self.check_type_params, node)
        for _, annotation in self.declared_fields(node):
            self.declaration_attempt(self.validate_type, node, annotation, node.type_params)

    def check_default(self, value, expected):
        if expected is None:
            return  # The missing type was already reported.
        value = deepcopy(value)  # What the checker writes in it belongs only to this check.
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
        # Everything that follows the types of the fields needs them to have an end.
        self.refuse_growth([node for node in nodes if isinstance(node, (Struct, Enum))])
        for node in nodes:
            if isinstance(node, (Struct, Enum)):
                self.register_fields(node)
            elif isinstance(node, (Function, Extern)):
                self.declaration_attempt(self.register_function, node)
            elif isinstance(node, TypeAlias):
                self.declaration_attempt(self.validate_type, node, node.kind)
        for node in nodes:
            for name, value in getattr(node, "defaults", ()):
                self.declaration_attempt(self.check_default, value, dict(parameters(node))[name])
        self.statements([n for n in nodes if not isinstance(n, DECLARATIONS)], self.global_scope)
        for function in self.functions.values():
            if not isinstance(function, Extern):
                self.check_body(function)
                if function.name == "main" and not hasattr(function, "module") and not getattr(function, "called", True):
                    self.warn(function, "main nunca é chamada; o arquivo é executado de cima para baixo, então escreva main() depois dela")
        self.warn_impossible([node for node in nodes if isinstance(node, (Struct, Enum))])
        self.declare_field_defaults()

    def warn_impossible(self, nodes):
        """Warn about types that need a value of themselves before the first one exists."""
        possible, pending = set(), nodes

        def exists(kind):
            base, args = split_type(kind)
            if base == "Result" or is_tuple(base):
                return (any if base == "Result" else all)(map(exists, args))
            return base in possible or base not in names

        names = {node.name for node in nodes}
        while True:
            choices = {node.name: [node.fields] if isinstance(node, Struct) else [fields for _, fields in node.variants] for node in pending}
            found = {name for name, options in choices.items() if any(all(exists(kind) for _, kind in fields) for fields in options)}
            if not found:
                break
            possible |= found
            pending = [node for node in pending if node.name not in found]
        for node in pending:
            self.warn(node, f"nenhum valor de {node.name} pode existir, porque ele exige outro {node.name} pronto; use Option ou list em um dos campos")

    def check_body(self, function):
        self.type_vars, self.return_type = set(function.type_params), function.result_type
        self.in_test = is_test(function)
        scope = Scope(self.global_scope)
        scope.types.update(function.params)
        before = len(self.errors)
        returns = self.statements(function.body, scope, function.result_type or NO_VALUE)
        if function.result_type and not returns and len(self.errors) == before:
            self.declaration_attempt(self.error, function, f"a função {function.name} precisa retornar em todos os caminhos" + (
                "; use return antes do último valor" if function.body and isinstance(function.body[-1], ExpressionStatement) else ""))
        self.type_vars, self.return_type, self.in_test = set(), None, False
