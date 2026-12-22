"""Static checks for expressions and function calls."""
from mini_runtime.frontend.parser import (
    Literal, Variable, Unary, Binary, Call, ListLiteral, DictLiteral, Index, Member, Function,
)
from mini_runtime.semantics.typesystem import (
    BUILTINS, bind_type, compatible, generic, is_list, list_type,
    element_type, split_type, substitute, frozen_element,
)
from mini_runtime.semantics.builtin_signatures import builtin_type
from mini_runtime.semantics.checker_scope import suggestion


class ExpressionChecks:
    def expression(self, node, scope):
        if isinstance(node, Literal):
            from mini_runtime.runtime.numeric import check_number
            try:
                check_number(node.value)
            except ValueError as error:
                self.error(node, str(error))
            return "string" if type(node.value) is str else type(node.value).__name__
        if isinstance(node, Variable):
            found = scope.lookup(node.name)
            if found is None:
                names = set()
                current = scope
                while current:
                    names.update(current.types)
                    current = current.parent
                self.error(node, f"variável não declarada: {node.name}" + suggestion(node.name, names))
            return found
        if isinstance(node, ListLiteral):
            return list_type(self.common(node, [self.expression(x, scope) for x in node.items], "lista"))
        if isinstance(node, DictLiteral):
            keys = [self.expression(k, scope) for k, _ in node.items]
            values = [self.expression(v, scope) for _, v in node.items]
            key = self.common(node, keys, "chaves")
            if key not in ("string", "int", "bool", "?"):
                self.error(node, "chaves devem ser string, int ou bool")
            return generic("dict", key, self.common(node, values, "valores"))
        if isinstance(node, Member):
            value = self.expression(node.value, scope)
            fields = self.structs.get(value)
            if fields is None or node.name not in fields:
                self.error(node, f"campo {node.name} não existe em {value}" + suggestion(node.name, fields or ()))
            return fields[node.name]
        if isinstance(node, Index):
            value = self.expression(node.value, scope)
            index = self.expression(node.index, scope)
            base, args = split_type(value)
            frozen = base == "Frozen"
            if frozen:
                base, args = split_type(args[0])
            if base == "dict":
                self.require(node.index, index, args[0])
                return frozen_element(args[1]) if frozen else args[1]
            self.require(node.index, index, "int")
            if value == "string":
                return "string"
            if base == "list":
                return frozen_element(args[0]) if frozen else args[0]
            self.error(node, "índice exige string, lista ou dicionário")
        if isinstance(node, Unary):
            value = self.expression(node.operand, scope)
            if node.op == "?":
                base, args = split_type(value)
                enclosing, result = split_type(self.return_type) if self.return_type else ("", [])
                if base != "Result" or enclosing != "Result" or not compatible(args[1], result[1]):
                    self.error(node, "? exige Result e função com o mesmo tipo de erro")
                return args[0]
            if node.op == "not":
                self.require(node, value, "bool")
                return "bool"
            if value not in ("int", "float"):
                self.error(node, "negação aritmética exige número")
            return value
        if isinstance(node, Binary):
            left = self.expression(node.left, scope)
            right = self.expression(node.right, scope)
            if node.op in ("and", "or"):
                self.require(node.left, left, "bool")
                self.require(node.right, right, "bool")
                return "bool"
            numeric = left in ("int", "float") and right in ("int", "float")
            if numeric and left != right:
                self.error(node, "números de tipos diferentes exigem conversão explícita")
            if node.op in ("==", "!="):
                if not numeric and not (compatible(left, right) or compatible(right, left)):
                    self.error(node, f"não é possível comparar {left} e {right}")
                return "bool"
            if node.op == "+" and left == right == "string":
                return "string"
            if not numeric:
                self.error(node, "operação exige números ou duas strings para +")
            if node.op in ("<", "<=", ">", ">="):
                return "bool"
            return "float" if node.op == "/" or "float" in (left, right) else "int"
        if isinstance(node, Call):
            return self.call_expression(node, scope)
        raise TypeError("Expressão desconhecida")

    def call_expression(self, node, scope):
        if node.labels and node.name in BUILTINS:
            self.error(node, "argumentos nomeados exigem função ou estrutura declarada")
        if node.name == "spawn":
            if len(node.args) != 2 or not isinstance(node.args[0], Literal) or type(node.args[0].value) is not str:
                self.error(node, "spawn exige nome literal de função e argumento")
            fn = self.functions.get(node.args[0].value)
            if not isinstance(fn, Function) or len(fn.params) != 1:
                self.error(node, "spawn exige função Mini com um parâmetro")
            bindings = {}
            actual = self.expression(node.args[1], scope)
            if not bind_type(actual, fn.params[0][1], fn.type_params, bindings):
                self.error(node, "argumento incompatível com a função")
            for variable in fn.type_params:
                bindings.setdefault(variable, "?")
            return generic("Task", substitute(fn.result_type, bindings))
        if node.name == "parallel_map":
            if len(node.args) != 2 or not isinstance(node.args[0], Literal) or type(node.args[0].value) is not str:
                self.error(node, "parallel_map exige nome literal de função e lista")
            name = node.args[0].value
            fn = self.functions.get(name)
            if not isinstance(fn, Function) or len(fn.params) != 1:
                self.error(node, "parallel_map exige função Mini com um parâmetro")
            sequence = self.expression(node.args[1], scope)
            if not is_list(sequence):
                self.error(node, "parallel_map exige lista")
            bindings = {}
            if not bind_type(element_type(sequence), fn.params[0][1], fn.type_params, bindings):
                self.error(node, "tipo da lista incompatível com a função")
            for variable in fn.type_params:
                bindings.setdefault(variable, "?")
            return list_type(substitute(fn.result_type, bindings))
        if node.name in self.structs:
            fields = self.structs[node.name]
            if len(node.args) != len(fields):
                self.error(node, f"{node.name} espera {len(fields)} campos")
            for arg, expected in zip(self.ordered(node, list(fields.items())), fields.values()):
                self.require(arg, self.contextual(arg, scope, expected), expected)
            return node.name
        if node.name in BUILTINS:
            types = [self.expression(arg, scope) for arg in node.args]
            try:
                return builtin_type(node.name, types)
            except ValueError as error:
                self.error(node, str(error))
        if node.name not in self.functions:
            candidates = {*self.functions, *self.structs, *BUILTINS}
            self.error(node, f"função não definida: {node.name}" + suggestion(node.name, candidates))
        fn = self.functions[node.name]
        if len(node.args) != len(fn.params):
            self.error(node, f"quantidade incorreta de argumentos em {node.name}")
        bindings = {}
        for arg, (_, expected) in zip(self.ordered(node, fn.params), fn.params):
            actual = self.contextual(arg, scope, expected)
            if not bind_type(actual, expected, fn.type_params, bindings):
                self.error(arg, f"esperado {substitute(expected, bindings)}, recebido {actual}")
        for variable in fn.type_params:
            bindings.setdefault(variable, "?")
        return substitute(fn.result_type, bindings)
