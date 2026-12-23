"""Static checks for functions used as values."""
from mini_runtime.frontend.ast_nodes import Call, CallValue, ExpressionStatement, FunctionName, Member, Return, Variable
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.frontend.enums import suggestion
from mini_runtime.semantics.checker_scope import Scope
from mini_runtime.semantics.checker_statements import UNKNOWN
from mini_runtime.semantics.typesystem import (
    BUILTINS, FUNCTIONAL, bind_type, compatible, element_type, generic, is_list, list_type, merge_types, split_type, substitute,
)

SORT_KEYS = ("int", "float", "string")
FUNCTIONAL_ARGUMENTS = {"reduce": "lista, valor inicial e função"}


def is_function(kind):
    return bool(kind) and split_type(kind)[0] == "fn"


def dotted(node):
    """Return the text of an expression like value.field, or None for any other."""
    if isinstance(node, Variable):
        return node.name
    owner = dotted(node.value) if isinstance(node, Member) else None
    return owner and f"{owner}.{node.name}"


class FunctionChecks:
    inferred = None  # The result of the anonymous function being checked, as its return statements tell.
    declaring = None  # The name of the variable whose value is being checked.
    trusted = False  # Whether the types that a first check wrote in the functions can be used again.

    def function_literal(self, node, scope, expected):
        """Return the type of a function written as a value, whose missing types come from the context."""
        expected = expected if is_function(expected) else None
        if isinstance(node, FunctionName):
            return self.named_function(node, expected)
        if not self.trusted:
            self.check_lambda(node, scope, expected)
        return generic("fn", *(kind for _, kind in node.params), node.result_type)

    def type_of_Lambda(self, node, scope):
        return self.function_literal(node, scope, None)

    type_of_FunctionName = type_of_Lambda

    def named_function(self, node, expected):
        if self.trusted or (expected is None and hasattr(node, "type_name")):
            return node.type_name
        fn = self.functions.get(node.name)
        if fn is None:
            self.error(node, f"função não definida: {node.name}")
        kind = generic("fn", *(kind for _, kind in fn.params), fn.result_type or "")
        if fn.type_params:
            bindings = {}
            wanted, own = split_type(expected)[1] if expected else (), split_type(kind)[1]
            for actual, formal in zip(wanted, own) if len(wanted) == len(own) else ():
                if actual and formal and "?" not in actual:
                    bind_type(actual, formal, fn.type_params, bindings)
            if not bindings.keys() >= set(fn.type_params):
                self.error(node, f"a função {node.name} é genérica; declare o tipo, "
                                 f"como em let f: fn(int) -> int = {node.name}")
            kind = substitute(kind, bindings)
        node.type_name = kind
        return kind

    def check_lambda(self, node, scope, expected):
        """Check an anonymous function and write in it the types that it left out."""
        count = len(node.params)
        wanted = split_type(expected)[1] if expected else ("?",) * (count + 1)
        if len(wanted) != count + 1:
            self.error(node, f"esperado {expected}, recebido função com {count} parâmetro{'s' * (count != 1)}")
        node.params = [(name, self.parameter_type(node, name, kind, token, context))
                       for (name, kind), token, context in zip(node.params, node.param_tokens, wanted)]
        if node.result_type:
            self.validate_type(node, node.result_type, self.type_vars)
        result = node.result_type
        if result is None and "?" not in wanted[-1]:
            result = wanted[-1]
        inner = Scope(scope)
        inner.types.update(node.params)
        saved = self.return_type, self.loop_depth, self.inferred
        self.return_type, self.loop_depth, self.inferred = result or None, 0, None
        try:
            if node.arrow and isinstance(node.body[0], Return):
                result = self.arrow_result(node, inner, result)
            else:
                before = len(self.errors)
                returns = self.statements(node.body, inner, UNKNOWN if result is None else result)
                if result is None:
                    result = self.inferred or ""
                if result and not returns and len(self.errors) == before:
                    self.error(node, "a função anônima precisa retornar em todos os caminhos")
        finally:
            self.return_type, self.loop_depth, self.inferred = saved
        node.result_type = result

    def infer_return(self, node, scope):
        """Learn the result of an anonymous function from its return statements, which must agree."""
        known = self.inferred
        actual = "" if node.value is None else self.contextual(node.value, scope, None if "?" in (known or "?") else known)
        merged = actual if known in (None, actual) else merge_types(known, actual) if known and actual else None
        if merged is None:
            self.error(node, f"os retornos da função têm tipos diferentes: {known or 'sem valor'} e {actual or 'sem valor'}")
        self.inferred = merged

    def parameter_type(self, node, name, kind, token, context):
        if kind is not None:
            self.validate_type(node, kind, self.type_vars)
            return kind
        if "?" not in context:
            return context
        builtin = getattr(node, "builtin", None)
        if builtin:
            self.error(node, f"declare o tipo da função {builtin}, como em let f: fn(string) -> string = {builtin}; "
                             f"para chamar a função, escreva {builtin}(...)")
        raise SourceError(f"declare o tipo do parâmetro {name}, como em fn({name}: int)", token)

    def arrow_result(self, node, scope, wanted):
        """Return the type of the expression after =>. A function without result only runs it."""
        value = node.body[0].value
        if isinstance(value, (Call, CallValue)):
            actual = self.call_type(value, scope) or ""
        else:
            actual = self.contextual(value, scope, wanted)
        if wanted == "" or (wanted is None and not actual):
            node.body[0] = ExpressionStatement(value)
            node.body[0].token = value.token
            return ""
        if not actual:
            self.error(value, "a expressão não retorna valor")
        if wanted is None:
            return actual
        self.require(value, actual, wanted)
        return wanted

    def called_variable(self, node, scope):
        """Return the type of the function in the variable that a call names, or None if it names something else.

        A variable that holds no function does not hide a function with the same name.
        """
        name = getattr(node, "variable", None)
        if name is None:
            return None
        kind = scope.lookup(name)
        if is_function(kind):
            if node.labels:
                self.error(node, "argumentos nomeados exigem função ou estrutura declarada")
            return kind
        if not node.calls_value and (node.name in self.functions or node.name in BUILTINS or self.constructor(node, node.name)):
            return None
        self.error(node, f"variável não declarada: {name}{self.recursion_hint(name)}" if kind is None else f"{name} não é uma função, é {kind}")

    def recursion_hint(self, name):
        """Explain why an anonymous function cannot call the variable that will hold it."""
        return f"; para chamar a si mesma, declare a função com fn {name}(...)" if name == self.declaring else ""

    def value_call_type(self, node, kind, scope):
        """Check the arguments of a call by the type of the function."""
        *params, result = split_type(kind)[1]
        if len(node.args) != len(params):
            self.error(node, f"a função espera {len(params)} argumento{'s' * (len(params) != 1)}, recebido {len(node.args)}")
        for arg, expected in zip(node.args, params):
            self.require(arg, self.contextual(arg, scope, expected), expected)
        return result or None

    def type_of_CallValue(self, node, scope):
        result = self.call_type(node, scope)
        if result is None:
            self.error(node, "a função não retorna valor")
        return result

    def callee_type(self, node, scope):
        callee = node.callee
        if isinstance(callee, Member):
            owner, text = self.expression(callee.value, scope), dotted(callee.value)
            fields = self.structs.get(owner, {})
            if text and callee.name not in fields:
                known = callee.name in self.functions or callee.name in BUILTINS
                hint = f"; escreva {callee.name}({text}, ...)" if known else suggestion(callee.name, fields)
                self.error(node, f"função não definida: {text}.{callee.name}{hint}")
        kind = self.expression(callee, scope)
        if not is_function(kind):
            self.error(node, f"a chamada exige uma função, recebido {kind}")
        return kind

    def functional_type(self, node, scope):
        """Return the type of a built-in that calls a function for each element of a list."""
        name = node.name
        if len(node.args) != FUNCTIONAL[name]:
            self.error(node, f"{name} exige {FUNCTIONAL_ARGUMENTS.get(name, 'lista e função')}")
        source, *initial, function = node.args
        kind = self.expression(source, scope)
        if not is_list(kind):
            self.error(source, f"{name} exige lista, recebido {kind}")
        start = [self.expression(value, scope) for value in initial]
        params = [*start, element_type(kind)]
        expected = generic("fn", *params, {"filter": "bool", "reduce": params[0]}.get(name, "?"))
        actual = self.contextual(function, scope, expected)
        if not compatible(actual, expected):
            result = {"filter": " e retorne bool", "reduce": f" e retorne {params[0]}"}.get(name, "")
            self.error(function, f"{name} exige função que receba {' e '.join(params)}{result}, recebido {actual}")
        result = split_type(actual)[1][-1] if is_function(actual) else "?"
        if name == "filter":
            return kind
        if name == "reduce":
            return merge_types(start[0], result)
        if not result:
            self.error(function, f"{name} exige função que retorne um valor")
        if name == "map":
            return list_type(result)
        if result not in SORT_KEYS:
            self.error(function, f"sort_by exige função que retorne int, float ou string, recebido {result}")
        return kind

    def refuse_functions(self, node, kind):
        """Report a comparison of values that are or hold functions."""
        pending, seen = [kind], set()
        while pending:
            current = pending.pop()
            base, args = split_type(current)
            if base == "fn":
                self.error(node, "funções não podem ser comparadas")
            if current not in seen:
                seen.add(current)
                pending.extend(args or self.field_types(current))
