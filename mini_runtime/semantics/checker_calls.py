"""Static checks for calls of functions, constructors, built-ins and function values."""
from mini_runtime.frontend.ast_nodes import CallValue, Function, FunctionName, Lambda, Literal, Member, dotted
from mini_runtime.frontend.callargs import argument_order, changed_fields
from mini_runtime.frontend.defaults import missing_arguments
from mini_runtime.frontend.diagnostics import SourceError, counted, suggestion
from mini_runtime.frontend.enums import constant_variant
from mini_runtime.frontend.hints import FUNCTIONS, advice
from mini_runtime.frontend.lowering import at
from mini_runtime.runtime.regex import compile_pattern
from mini_runtime.runtime.stdlib.patterns import NAMES as PATTERNS
from mini_runtime.semantics.builtin_catalog import COPY, FORMAT, FROM_JSON, JSON_READ, JSON_VALUE
from mini_runtime.semantics.builtin_signatures import JSON_WRITERS, builtin_type
from mini_runtime.semantics.checker_functions import is_function
from mini_runtime.semantics.checker_json import literal_type
from mini_runtime.semantics.checker_statements import returns_value
from mini_runtime.semantics.checker_types import key_problem
from mini_runtime.semantics.typesystem import (
    BUILTINS, FUNCTIONAL, bind_type, complete_bindings, described_type, element_type, generic, is_key, is_list, list_type,
    split_type, substitute, type_variables, unwrapping,
)


class CallChecks:
    def type_of_Call(self, node, scope, expected=None):
        result = self.call_type(node, scope, expected)
        if result is None:
            function = self.functions.get(node.name)
            missing = isinstance(function, Function) and returns_value(function.body)
            self.error(node, f"{node.name} não " + ("declara o tipo que retorna; escreva -> e o tipo depois dos parâmetros" if missing else "retorna valor"))
        return result

    def type_of_CallValue(self, node, scope):
        result = self.call_type(node, scope)
        if result is None:
            self.error(node, f"{node.function or 'a função'} não retorna valor")
        return result

    def call_type(self, node, scope, expected=None):
        """Return the type of a call, or None if the function returns no value.

        The expected type tells what the fields of a generic structure or variant leave out.
        """
        if isinstance(node, CallValue):
            return self.callee_type(node, scope)
        if node.name == JSON_READ:
            return generic("Result", node.args[1].value, "string")
        kind = self.called_variable(node, scope)
        if kind:
            return self.value_call_type(node, kind, scope)
        constructor = self.constructor(node, node.name)
        builtin = (node.name in BUILTINS or node.name in (FORMAT, JSON_VALUE)) and node.name not in self.functions and not constructor
        if builtin and node.name == COPY:
            return self.copy_type(node, scope)
        if node.labels and builtin:
            self.error(node, "argumentos nomeados exigem função ou estrutura declarada")
        if builtin and node.name == FROM_JSON:
            return self.from_json_type(node, scope, expected)
        if node.name == "spawn":
            return self.spawn_type(node, scope)
        if node.name == "parallel_map":
            return self.parallel_map_type(node, scope)
        if constructor:
            return self.record_type(node, scope, *constructor, expected)
        if builtin and node.name in FUNCTIONAL:
            return self.functional_type(node, scope)
        return self.builtin_call_type(node, scope) if builtin else self.function_type(node, scope)

    def builtin_call_type(self, node, scope):
        types = self.argument_types(node, scope)
        try:
            if node.name in PATTERNS and types[1:2] == ["string"] and isinstance(node.args[1], Literal):
                compile_pattern(node.args[1].value)
            kind = builtin_type(node.name, types)
        except ValueError as error:
            self.error(node, str(error))
        if node.name == "set" and not is_key(split_type(kind)[1][0], "?", *self.type_vars):
            self.error(node, key_problem("set", split_type(kind)[1][0]))
        if node.name == "sum" and len(types) == 1 and kind == "float":
            # An empty list does not tell its type at run time.
            node.args.append(at(node.token, Literal(0.0)))
        return kind

    def copy_type(self, node, scope):
        """Check copy(value, field: new) and return the type of the value."""
        try:
            names = changed_fields(node.labels, len(node.args))
        except ValueError as error:
            self.error(node, str(error))
        kind = self.expression(node.args[0], scope)
        fields = self.fields_of(kind)
        if fields is None and (names or split_type(kind)[0] not in ("list", "dict", "set")):
            self.error(node.args[0], f"copy {'só troca campos de uma estrutura' if names else 'exige estrutura, lista, dicionário ou conjunto'}, recebido {kind}")
        for name, arg, token in zip(names, node.args[1:], node.label_tokens[1:] if names else ()):
            if name not in fields:
                raise SourceError(self.written(node, f"campo {name} não existe em {kind}{suggestion(name, fields)}"), token)
            self.used(self.declared_type(kind), (name,), token)
            self.require(arg, self.contextual(arg, scope, fields[name]), fields[name])
        return kind

    def callee_type(self, node, scope):
        """Return the type of a call of a method or of the function that an expression gives."""
        callee = node.callee
        if isinstance(callee, Member) and not constant_variant(callee, self.enums):
            receiver = self.expression(callee.value, scope)
            owner = self.declared_type(receiver)
            method = self.functions.get(f"{owner}.{callee.name}")
            if method:
                return self.method_type(node, owner, receiver, method, scope)
            if callee.name not in self.structs.get(owner, ()):
                self.unknown_method(node, owner or receiver)
            node.function = ""
            kind = self.field_type(callee, receiver)
        else:
            kind = self.expression(callee, scope)
        if node.labels:
            self.error(node, "argumentos nomeados exigem função ou estrutura declarada")
        if not is_function(kind):
            self.error(node, f"a chamada exige uma função, recebido {kind}")
        return self.value_call_type(node, kind, scope)

    def method_type(self, node, owner, receiver, method, scope):
        name = node.callee.name
        self.used(owner, (name,), node.callee.name_token)
        for label in filter(None, node.label_tokens if node.labels else ()):
            self.used(owner, (name, label.value), label)
        node.function = method.name
        self.completion.fill(node, method.name)
        bindings = {}
        bind_type(receiver, method.params[0][1], method.type_params, bindings)
        return self.declared_call_type(node, method, method.params[1:], scope, bindings)

    def unknown_method(self, node, owner):
        name = node.callee.name
        if name in self.functions or name in BUILTINS:
            hint = f"; escreva {name}({dotted(node.callee.value) or 'valor'}{', ...' * bool(node.args)})"
        else:
            methods = [item.rpartition(".")[2] for item in self.functions if item.rpartition(".")[0] == owner]
            hint = suggestion(name, [*methods, *self.structs.get(owner, ())]) or unwrapping(owner) or advice(FUNCTIONS, name)
        raise SourceError(self.written(node, f"{described_type(owner)} não tem o método {name}{hint}"), node.callee.name_token)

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
            self.error(node, f"a função espera {counted(len(params), 'argumento')}, recebido {len(node.args)}")
        for arg, expected in zip(node.args, params):
            self.require(arg, self.contextual(arg, scope, expected), expected)
        return result or None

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

    def record_type(self, node, scope, kind, fields, expected_type):
        owner = (node.name.rpartition(".")[2],) if kind in self.enums else ()
        if owner:
            self.used(kind, owner, node.name_token)
        for label in filter(None, node.label_tokens if node.labels else ()):
            self.used(kind, (*owner, label.value), label)
        if len(node.args) != len(fields):
            self.wrong_count(node, list(fields.items()), f"{node.name} espera {counted(len(fields), 'campo')}")
        if kind in self.type_params:
            wanted = self.type_arguments(expected_type) if self.declared_type(expected_type or "") == kind else {}
            bindings = {name: known for name, known in wanted.items() if "?" not in known}
            self.bind_arguments(node, list(fields.items()), self.type_params[kind], bindings, scope)
            result = self.with_arguments(kind, bindings)
            self.refuse_keys(node, result)
            return result
        for arg, expected in zip(self.ordered(node, list(fields.items())), fields.values()):
            self.require(arg, self.contextual(arg, scope, expected), expected)
        return kind

    def function_type(self, node, scope):
        fn = self.functions.get(node.name)
        if fn is None:
            if node.name in self.enums:
                self.error(node, f"{node.name} é um enum, escreva {node.name}.{next(iter(self.enums[node.name]))}")
            candidates = {*self.functions, *self.structs, *BUILTINS}
            owner, _, method = self.written(node, node.name).rpartition(".")
            hint = f"; escreva {method}({owner}, ...)" if owner and method in candidates else (
                self.recursion_hint(node.name) or advice(FUNCTIONS, node.name) or self.suggestion(node, node.name, candidates))
            self.error(node, f"função não definida: {node.name}{hint}")
        return self.declared_call_type(node, fn, fn.params, scope)

    def declared_call_type(self, node, fn, params, scope, bindings=None):
        """Check the arguments that a function or method declares and return the type of its result."""
        bindings = bindings or {}
        if len(node.args) != len(params):
            self.wrong_count(node, params, f"quantidade incorreta de argumentos em {fn.name}")
        self.bind_arguments(node, params, fn.type_params, bindings, scope)
        result = substitute(fn.result_type, complete_bindings(fn.type_params, bindings))
        if fn.type_params and result:
            self.refuse_keys(node, result)
        return result

    def bind_arguments(self, node, params, type_params, bindings, scope):
        """Check the arguments of a call and learn from them the types that the type parameters stand for."""
        unknown = dict.fromkeys(type_params, "?")
        # The other arguments tell the types that an anonymous function leaves out.
        pairs = sorted(zip(self.ordered(node, params), params), key=lambda pair: isinstance(pair[0], (FunctionName, Lambda)))
        for arg, (_, expected) in pairs:
            # An annotation with undetermined type parameters says nothing about a literal.
            known = (isinstance(arg, (FunctionName, Lambda))
                     or all("?" not in bindings.get(name, "?") for name in type_variables(expected, type_params)))
            actual = self.contextual(arg, scope, substitute(expected, {**unknown, **bindings}) if known else None)
            if not bind_type(actual, expected, type_params, bindings):
                self.require(arg, actual, substitute(expected, bindings))
                self.error(arg, f"esperado {substitute(expected, bindings)}, recebido {actual}")

    def ordered(self, node, params):
        if not node.labels:
            return node.args
        try:
            return [node.args[i] for i in argument_order(params, node.labels)]
        except ValueError as error:
            self.error(node, str(error))

    def wrong_count(self, node, params, message):
        """Report a wrong number of arguments and the ones that are missing."""
        unknown = next((label for label in node.labels if label and label not in dict(params)), None)
        if unknown:
            self.error(node, f"Argumento desconhecido: {unknown}")
        optional = self.defaults.get(node.function if isinstance(node, CallValue) else node.name, ())
        missing = [name for name in missing_arguments(len(node.args), node.labels, params) if name not in optional]
        self.error(node, message + (f"; falta {' e '.join(missing)}" if missing else ""))

    def argument_types(self, node, scope):
        """Return the types of the arguments of a built-in."""
        types = []
        for arg in node.args:
            element = element_type(types[0]) if node.name in ("append", "insert") and types and is_list(types[0]) else None
            if node.name in JSON_WRITERS:
                self.json_argument(arg, scope)
            types.append(self.contextual(arg, scope, element) if element == "json" and literal_type(arg)
                         else self.function_literal(arg, scope, element) if isinstance(arg, (FunctionName, Lambda))
                         else self.expression(arg, scope))
        if node.name == "find" and types:
            self.refuse_functions(node, types[-1])
        return types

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
