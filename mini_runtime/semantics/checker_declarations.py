"""Register and validate top-level declarations."""
from mini_runtime.frontend.parser import Struct, Function, Extern
from mini_runtime.semantics.typesystem import BUILTINS
from mini_runtime.semantics.checker_scope import Scope


class DeclarationChecks:
    def check(self, nodes):
        for node in nodes:
            if isinstance(node, Struct):
                if node.name in self.structs or node.name in BUILTINS or node.name in (
                    "int", "float", "bool", "string", "json", "any", "list", "dict", "Option", "Result", "Task", "Frozen"
                ):
                    self.error(node, f"estrutura duplicada ou reservada: {node.name}")
                fields = dict(node.fields)
                if len(fields) != len(node.fields):
                    self.error(node, "campo duplicado")
                self.structs[node.name] = fields
        for node in nodes:
            if isinstance(node, Struct):
                for _, annotation in node.fields:
                    self.validate_type(node, annotation)
            if isinstance(node, (Function, Extern)):
                if node.name in self.functions or node.name in self.structs or node.name in BUILTINS:
                    self.error(node, f"função duplicada ou reservada: {node.name}")
                if not node.result_type or any(t is None for _, t in node.params):
                    self.error(node, "tipagem estática exige tipos nos parâmetros e no retorno")
                if len({name for name, _ in node.params}) != len(node.params):
                    self.error(node, "parâmetro duplicado")
                if len(set(node.type_params)) != len(node.type_params) or set(node.type_params) & (
                    {"int", "float", "bool", "string", "json", "any", "list", "dict", "Option", "Result", "Task", "Frozen"} | set(self.structs)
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
        self.statements([n for n in nodes if not isinstance(n, (Function, Extern, Struct))], self.global_scope)
        for fn in self.functions.values():
            if isinstance(fn, Extern):
                continue
            self.type_vars = set(fn.type_params)
            scope = Scope(self.global_scope)
            scope.types.update(fn.params)
            if not self.statements(fn.body, scope, fn.result_type):
                self.error(fn, f"a função {fn.name} precisa retornar em todos os caminhos")
        self.type_vars = set()
