"""Static checks for functions used as values."""
from mini_runtime.frontend.ast_nodes import Call, CallValue, ExpressionStatement, FunctionName, Return
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.runtime.stdlib.collections import SORTABLE
from mini_runtime.semantics.checker_scope import Scope
from mini_runtime.semantics.checker_statements import UNKNOWN
from mini_runtime.semantics.typesystem import (
    FUNCTIONAL, bind_type, compatible, element_type, generic, is_list, is_ordered, list_type, merge_types, split_type,
    substitute,
)

FUNCTIONAL_ARGUMENTS = {"reduce": "lista, valor inicial e função"}
TESTS = ("filter", "any", "all", "count")  # Built-ins whose function tells whether an element is accepted.


def is_function(kind):
    return bool(kind) and split_type(kind)[0] == "fn"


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
        saved = self.return_type, self.loop_depth, self.inferred, self.in_test
        self.return_type, self.loop_depth, self.inferred, self.in_test = result or None, 0, None, False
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
            self.return_type, self.loop_depth, self.inferred, self.in_test = saved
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
            actual = self.call_type(value, scope, wanted) or ""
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

    def functional_type(self, node, scope):
        """Return the type of a built-in that calls a function for each element of a list."""
        name = node.name
        if len(node.args) != FUNCTIONAL[name]:
            self.error(node, f"{name} exige {FUNCTIONAL_ARGUMENTS.get(name, 'lista e função')}")
        source, *initial, function = node.args
        kind = self.expression(source, scope)
        if not is_list(kind):
            hint = "; use values(conjunto)" if split_type(kind)[0] == "set" else ""
            self.error(source, f"{name} exige lista, recebido {kind}{hint}")
        start = [self.expression(value, scope) for value in initial]
        params = [*start, element_type(kind)]
        expected = generic("fn", *params, "bool" if name in TESTS else params[0] if name == "reduce" else "?")
        actual = self.contextual(function, scope, expected)
        if not compatible(actual, expected):
            result = " e retorne bool" if name in TESTS else f" e retorne {params[0]}" if name == "reduce" else ""
            self.error(function, f"{name} exige função que receba {' e '.join(params)}{result}, recebido {actual}")
        result = split_type(actual)[1][-1] if is_function(actual) else "?"
        if name in TESTS:
            return {"filter": kind, "count": "int"}.get(name, "bool")
        if name == "reduce":
            return merge_types(start[0], result)
        if not result:
            self.error(function, f"{name} exige função que retorne um valor")
        if name == "map":
            return list_type(result)
        if not is_ordered(result) or "?" in result:
            self.error(function, f"sort_by exige função que retorne {SORTABLE}, recebido {result}")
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
                pending.extend(self.held_types(current))
