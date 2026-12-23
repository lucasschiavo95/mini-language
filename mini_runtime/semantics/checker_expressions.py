"""Static checks for expressions and function calls."""
from mini_runtime.frontend.ast_nodes import CallValue, Function, FunctionName, Lambda, Literal
from mini_runtime.frontend.defaults import missing_arguments
from mini_runtime.frontend.enums import constant_variant, suggestion
from mini_runtime.runtime.numeric import check_number
from mini_runtime.semantics.builtin_signatures import builtin_type
from mini_runtime.semantics.typesystem import (
    BUILTINS, FUNCTIONAL, PRIMITIVES, bind_type, compatible, complete_bindings, element_type, frozen_element, generic, is_list,
    list_type, split_type, substitute, type_variables, value_type,
)

NUMBERS = ("int", "float")


class ExpressionChecks:
    def expression(self, node, scope):
        """Return the type of an expression or report why it is invalid."""
        return self.visit_node("type_of_", node, scope)

    def type_of_Literal(self, node, scope):
        try:
            check_number(node.value)
        except ValueError as error:
            self.error(node, str(error))
        return value_type(node.value)

    def type_of_Variable(self, node, scope):
        found = scope.lookup(node.name)
        if found is None:
            hint = suggestion(node.name, scope.visible())
            if node.name in BUILTINS or node.name in self.functions:
                hint = f"; para chamar a função, escreva {node.name}(...)"
            elif node.name in self.enums:
                hint = f"; {node.name} é um enum, escreva {node.name}.{next(iter(self.enums[node.name]))}"
            self.error(node, f"variável não declarada: {node.name}{hint}")
        return found

    def type_of_ListLiteral(self, node, scope):
        return list_type(self.common(node, [self.expression(item, scope) for item in node.items], "lista"))

    def type_of_DictLiteral(self, node, scope):
        keys = [self.expression(key, scope) for key, _ in node.items]
        values = [self.expression(value, scope) for _, value in node.items]
        key = self.common(node, keys, "chaves")
        if key not in ("string", "int", "bool", "?"):
            self.error(node, "chaves devem ser string, int ou bool")
        return generic("dict", key, self.common(node, values, "valores"))

    def type_of_IsVariant(self, node, scope):
        return "bool"

    def type_of_VariantField(self, node, scope):
        fields = self.enums[self.expression(node.value, scope)][node.variant]
        return list(fields.values())[node.position]

    def type_of_Member(self, node, scope):
        name = constant_variant(node, self.enums)
        if name:
            kind, fields = self.constructor(node, name)
            self.used(kind, (node.name,), node.name_token)
            if fields:
                self.error(node, f"{node.name} tem campos; escreva {name}({', '.join(fields)})")
            return kind
        value = self.expression(node.value, scope)
        if value in self.enums:
            self.error(node, f"{value} é um enum; use match para ler os campos de cada variante")
        fields = self.structs.get(value)
        if fields is None or node.name not in fields:
            self.error(node, f"campo {node.name} não existe em {value}" + suggestion(node.name, fields or ()))
        self.used(value, (node.name,), node.name_token)
        return fields[node.name]

    def type_of_Index(self, node, scope):
        value = self.expression(node.value, scope)
        index = self.expression(node.index, scope)
        base, args = split_type(value)
        frozen = base == "Frozen"
        if frozen:
            base, args = split_type(args[0])
        self.require(node.index, index, args[0] if base == "dict" else "int")
        if value == "string":
            return "string"
        if base not in ("list", "dict"):
            self.error(node, "índice exige string, lista ou dicionário")
        return frozen_element(args[-1]) if frozen else args[-1]

    def type_of_Slice(self, node, scope):
        value = self.expression(node.value, scope)
        if value != "string" and not is_list(value):
            self.error(node, f"fatia exige lista ou string, recebido {value}")
        for position in (node.start, node.end):
            self.require(position, self.expression(position, scope), "int")
        return value

    def type_of_Unary(self, node, scope):
        value = self.expression(node.operand, scope)
        if node.op == "?":
            base, args = split_type(value)
            enclosing, result = split_type(self.return_type) if self.return_type else ("", ())
            if base != "Result" or enclosing != "Result" or not compatible(args[1], result[1]):
                self.error(node, "? exige Result e função com o mesmo tipo de erro")
            return args[0]
        if node.op == "not":
            self.require(node, value, "bool")
        elif value not in NUMBERS:
            self.error(node, "negação aritmética exige número")
        return value

    def type_of_Binary(self, node, scope):
        left = self.expression(node.left, scope)
        right = self.expression(node.right, scope)
        if node.op in ("and", "or"):
            self.require(node.left, left, "bool")
            self.require(node.right, right, "bool")
            return "bool"
        if node.op == "in":
            self.membership(node, left, right)
            return "bool"
        numeric = left in NUMBERS and right in NUMBERS
        if numeric and left != right:
            self.error(node, "números de tipos diferentes exigem conversão explícita")
        if node.op in ("==", "!="):
            if not numeric and not (compatible(left, right) or compatible(right, left)):
                self.error(node, f"não é possível comparar {left} e {right}")
            self.refuse_functions(node, left)
            return "bool"
        if left == right == "string" and node.op in ("+", "<", "<=", ">", ">="):
            return "string" if node.op == "+" else "bool"
        if not numeric:
            hint = '; use $"{valor}" para formar o texto' if node.op == "+" and "string" in (left, right) else ""
            self.error(node, f"{node.op} não aceita {left} e {right}{hint}")
        if node.op in ("<", "<=", ">", ">="):
            return "bool"
        if node.op == "//" and left != "int":
            self.error(node, "// exige int; use floor(a / b) para float")
        return "float" if node.op == "/" else left

    def membership(self, node, item, container):
        base, args = split_type(container)
        frozen = base == "Frozen"
        if frozen:
            base, args = split_type(args[0])
        if container != "string" and base not in ("list", "dict"):
            self.error(node, f"in exige string, lista ou dicionário, recebido {container}")
        expected = "string" if container == "string" else frozen_element(args[0]) if frozen else args[0]
        if not (compatible(item, expected) or compatible(expected, item)):
            self.error(node, f"{container} não contém {item}")
        self.refuse_functions(node, item)

    def type_of_Interpolation(self, node, scope):
        for part in node.parts:
            kind = self.expression(part, scope)
            if kind not in PRIMITIVES:
                self.error(part, f"texto aceita int, float, bool e string entre chaves, recebido {kind}")
        return "string"

    def type_of_Call(self, node, scope):
        result = self.call_type(node, scope)
        if result is None:
            self.error(node, f"{node.name} não retorna valor")
        return result

    def call_type(self, node, scope):
        """Return the type of a call, or None if the function returns no value."""
        kind = self.callee_type(node, scope) if isinstance(node, CallValue) else self.called_variable(node, scope)
        if kind:
            return self.value_call_type(node, kind, scope)
        constructor = self.constructor(node, node.name)
        builtin = node.name in BUILTINS and node.name not in self.functions and not constructor
        if node.labels and builtin:
            self.error(node, "argumentos nomeados exigem função ou estrutura declarada")
        if node.name == "spawn":
            return self.spawn_type(node, scope)
        if node.name == "parallel_map":
            return self.parallel_map_type(node, scope)
        if constructor:
            return self.record_type(node, scope, *constructor)
        if builtin and node.name in FUNCTIONAL:
            return self.functional_type(node, scope)
        if builtin:
            types = self.argument_types(node, scope)
            try:
                return builtin_type(node.name, types)
            except ValueError as error:
                self.error(node, str(error))
        return self.function_type(node, scope)

    def argument_types(self, node, scope):
        """Return the types of the arguments of a built-in."""
        types = []
        for arg in node.args:
            element = element_type(types[0]) if node.name in ("append", "insert") and types and is_list(types[0]) else None
            types.append(self.function_literal(arg, scope, element) if isinstance(arg, (FunctionName, Lambda))
                         else self.expression(arg, scope))
        if node.name == "find" and types:
            self.refuse_functions(node, types[-1])
        return types

    def constructor(self, node, name):
        """Return the type and the fields that a name builds, or None if it is not a structure or variant."""
        if name in self.structs:
            return name, self.structs[name]
        enum, _, variant = name.rpartition(".")
        if enum not in self.enums:
            return None
        if variant not in self.enums[enum]:
            self.error(node, f"{enum} não tem a variante {variant}{suggestion(variant, self.enums[enum])}")
        return enum, self.enums[enum][variant]

    def field_types(self, name):
        """Return the types that a structure or any variant of an enum can hold."""
        groups = self.enums[name].values() if name in self.enums else [self.structs.get(name, {})]
        return [kind for fields in groups for kind in fields.values()]

    def record_type(self, node, scope, kind, fields):
        owner = (node.name.rpartition(".")[2],) if kind in self.enums else ()
        if owner:
            self.used(kind, owner, node.name_token)
        for label in filter(None, node.label_tokens if node.labels else ()):
            self.used(kind, (*owner, label.value), label)
        if len(node.args) != len(fields):
            self.wrong_count(node, list(fields.items()), f"{node.name} espera {len(fields)} campos")
        for arg, expected in zip(self.ordered(node, list(fields.items())), fields.values()):
            self.require(arg, self.contextual(arg, scope, expected), expected)
        return kind

    def wrong_count(self, node, params, message):
        """Report a wrong number of arguments and the ones that are missing."""
        unknown = next((label for label in node.labels if label and label not in dict(params)), None)
        if unknown:
            self.error(node, f"Argumento desconhecido: {unknown}")
        optional = self.defaults.get(node.name, ())
        missing = [name for name in missing_arguments(node, params) if name not in optional]
        self.error(node, message + (f"; falta {' e '.join(missing)}" if missing else ""))

    def function_type(self, node, scope):
        fn = self.functions.get(node.name)
        if fn is None:
            if node.name in self.enums:
                self.error(node, f"{node.name} é um enum, escreva {node.name}.{next(iter(self.enums[node.name]))}")
            candidates = {*self.functions, *self.structs, *BUILTINS}
            owner, _, method = node.name.rpartition(".")
            hint = f"; escreva {method}({owner}, ...)" if owner and method in candidates else (
                self.recursion_hint(node.name) or suggestion(node.name, candidates))
            self.error(node, f"função não definida: {node.name}{hint}")
        if len(node.args) != len(fn.params):
            self.wrong_count(node, fn.params, f"quantidade incorreta de argumentos em {node.name}")
        bindings, unknown = {}, dict.fromkeys(fn.type_params, "?")
        # The other arguments tell the types that an anonymous function leaves out.
        pairs = sorted(zip(self.ordered(node, fn.params), fn.params), key=lambda pair: isinstance(pair[0], (FunctionName, Lambda)))
        for arg, (_, expected) in pairs:
            # An annotation with undetermined type parameters says nothing about a literal.
            known = (isinstance(arg, (FunctionName, Lambda))
                     or all("?" not in bindings.get(name, "?") for name in type_variables(expected, fn.type_params)))
            actual = self.contextual(arg, scope, substitute(expected, {**unknown, **bindings}) if known else None)
            if not bind_type(actual, expected, fn.type_params, bindings):
                self.error(arg, f"esperado {substitute(expected, bindings)}, recebido {actual}")
        return substitute(fn.result_type, complete_bindings(fn.type_params, bindings))

    def task_function(self, node, argument):
        """Return the one-parameter function named by the first argument."""
        if len(node.args) != 2 or not isinstance(node.args[0], Literal) or type(node.args[0].value) is not str:
            self.error(node, f"{node.name} exige uma função declarada no programa e {argument}")
        fn = self.functions.get(node.args[0].value)
        if not isinstance(fn, Function) or len(fn.params) != 1:
            self.error(node, f"{node.name} exige função Mini com um parâmetro")
        if not fn.result_type:
            self.error(node, f"{node.name} exige função que retorne um valor")
        return fn

    def task_result(self, node, fn, actual, problem):
        bindings = {}
        if not bind_type(actual, fn.params[0][1], fn.type_params, bindings):
            self.error(node, problem)
        return substitute(fn.result_type, complete_bindings(fn.type_params, bindings))

    def spawn_type(self, node, scope):
        fn = self.task_function(node, "argumento")
        actual = self.contextual(node.args[1], scope, None if fn.type_params else fn.params[0][1])
        return generic("Task", self.task_result(node, fn, actual, "argumento incompatível com a função"))

    def parallel_map_type(self, node, scope):
        fn = self.task_function(node, "lista")
        sequence = self.contextual(node.args[1], scope, None if fn.type_params else list_type(fn.params[0][1]))
        if not is_list(sequence):
            self.error(node, "parallel_map exige lista")
        return list_type(self.task_result(node, fn, element_type(sequence), "tipo da lista incompatível com a função"))
