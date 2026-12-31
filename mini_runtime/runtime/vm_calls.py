"""Dispatch Mini calls while preserving the VM's shared execution state."""
from collections import namedtuple

from mini_runtime.frontend.callargs import COPY_FORM, argument_order, changed_fields
from mini_runtime.frontend.defaults import missing_arguments
from mini_runtime.frontend.diagnostics import counted
from mini_runtime.frontend.methods import default_function
from mini_runtime.runtime.builtin_runtime import builtin_call
from mini_runtime.runtime.collections_ops import add, append, insert
from mini_runtime.runtime.json_reader import JsonReader
from mini_runtime.runtime.order import arranged, order_keys
from mini_runtime.runtime.runtime_tasks import task_action
from mini_runtime.runtime.stdlib.collections import SORTABLE
from mini_runtime.runtime.environment import TypedEnvironment, learn_type
from mini_runtime.runtime.errors import FAILURES
from mini_runtime.semantics.builtin_catalog import COMPARE, COPY, FORMAT, JSON_READ, JSON_VALUE, ZIP
from mini_runtime.semantics.typesystem import (
    BUILTINS, FUNCTIONAL, PRIMITIVES, FunctionValue, Record, Set, bind_type, complete_bindings, generic, substitute, tuple_name,
    value_type,
)


Method = namedtuple("Method", "name value")


def function_type(params, result, bindings):
    """Return the type of a function at run time, where a missing annotation accepts any value."""
    return generic("fn", *(substitute(kind, bindings) or "?" for _, kind in params), substitute(result, bindings) or "?")


def closure(code, captures, bindings):
    """Create an anonymous function that keeps the values of variables around it."""
    kind = function_type(code.params[len(captures):], code.result_type, bindings)
    return FunctionValue(None, code, kind, tuple(captures), bindings)


class CallDispatcher:
    def __init__(self, functions, structures, externals, globals_, budget, context, tasks, run, active_envs):
        self.functions = functions
        self.structures = structures
        self.externals = externals
        self.globals = globals_
        self.budget = budget
        self.context = context
        self.tasks = tasks
        self.run = run
        self.hot = None  # The translations, if the machine makes them.
        self.scope_class = type(globals_)
        self.check = self.scope_class.check
        # The scopes with the types that a change must respect, or none if the type checker already proved them.
        self.checked_scopes = () if self.scope_class is TypedEnvironment else active_envs.values()
        # Built-ins that need the state of the program.
        self.actions = {
            "append": self.append, "insert": self.insert, "add": self.add, ZIP: self.zip,
            JSON_READ: self.from_json,
            "spawn": lambda name, values, depth, token: tasks.spawn(values, token),
            "parallel_map": lambda name, values, depth, token: tasks.parallel_map(values, token),
            **dict.fromkeys(("join_task", "cancel_task"), lambda name, values, depth, token: task_action(name, values)),
            **dict.fromkeys(FUNCTIONAL, self.call_functional),
        }

    def invoke(self, name, values, labels, depth, token):
        declared = name in self.functions or name in self.externals or name in self.structures
        if name == COPY and not declared:
            return self.copy(values, labels or [])
        if labels is not None:
            values = [values[i] for i in argument_order(self.parameters(name), labels)]
        # The compiler rejects functions with the name of a built-in or structure.
        if name in self.functions:
            return self.run_function(self.functions[name], name, values, depth)
        if name in self.externals:
            return self.call_external(name, values)
        if name in self.structures:
            return self.create_record(name, values)
        if name in self.actions:
            return self.actions[name](name, values, depth, token)
        if name in BUILTINS or name in (FORMAT, COMPARE, JSON_VALUE):
            result = builtin_call(name, values, self.context)
            self.budget.check_value(result)
            return result
        raise ValueError(f"Função não definida: {name}")

    def append(self, name, values, depth, token):
        if len(values) != 2 or type(values[0]) is not list:
            raise ValueError("append exige lista e elemento")
        append(self.checked_scopes, *values, self.budget.limits.max_collection_items)
        return True

    def insert(self, name, values, depth, token):
        if len(values) != 3 or type(values[0]) is not list or type(values[1]) is not int:
            raise ValueError("insert exige lista, posição e elemento")
        insert(self.checked_scopes, *values, self.budget.limits.max_collection_items)
        return True

    def add(self, name, values, depth, token):
        if len(values) != 2:
            raise ValueError("add exige conjunto e valor")
        return add(self.checked_scopes, *values, self.budget.limits.max_collection_items)

    def zip(self, name, values, depth, token):
        if len(values) != 2 or type(values[0]) is not list or type(values[1]) is not list:
            raise ValueError("zip exige duas listas")
        return [self.create_record(tuple_name(2), pair) for pair in zip(*values)]

    def from_json(self, name, values, depth, token):
        if len(values) != 2:
            raise ValueError("from_json exige um valor e o tipo que vai ler")

        def default(function):
            return self.run_function(self.functions[function], function, [], depth) if function in self.functions else None
        result = JsonReader(self.structures, default).result(*values)
        self.budget.check_value(result)
        return result

    def copy(self, values, labels):
        """Return a list, dictionary or structure with the same elements or fields, except for the ones that change."""
        names = changed_fields(labels, len(values))
        value = values[0]
        if type(value) in (list, dict, Set) and not names:
            return value.copy()
        if not isinstance(value, Record) or value.variant is not None:
            raise ValueError(COPY_FORM)
        unknown = next((name for name in names if name not in value.values), None)
        if unknown:
            raise ValueError(f"campo {unknown} não existe em {value.type_name}")
        return self.create_record(value.type_name, [*{**value.values, **dict(zip(names, values[1:]))}.values()])

    def parameters(self, name):
        if name in self.functions:
            return self.functions[name].params
        if name in self.externals:
            return self.externals[name][0]
        if name in self.structures:
            return self.structures[name][2]
        raise ValueError("Argumentos nomeados exigem função ou estrutura declarada")

    def call_external(self, name, values):
        from mini_runtime.runtime.ffi import invoke
        if self.budget.limits.policy:
            self.budget.limits.policy.library(self.externals[name][2])
        result = invoke(self.externals[name], values)
        self.budget.check_value(result)
        return result

    def create_record(self, name, values):
        type_name, variant, fields, *type_params = self.structures[name]
        if len(values) != len(fields):
            raise ValueError(f"{name} espera {counted(len(fields), 'campo')}")
        if type_params:
            return self.create_generic(name, type_name, variant, dict(fields), type_params[0], values)
        for (field, annotation), value in zip(fields, values):
            self.check(field, value, annotation)
        return Record(type_name, {field: value for (field, _), value in zip(fields, values)}, dict(fields), variant)

    def create_generic(self, name, type_name, variant, fields, type_params, values):
        """Create a value of a generic type, whose type arguments come from the fields."""
        bindings = {}
        for (field, annotation), value in zip(fields.items(), values):
            if not bind_type(value_type(value), annotation, type_params, bindings):
                self.check(field, value, substitute(annotation, bindings))
        bindings = {param: bindings.get(param, "?") for param in type_params}
        record = Record(type_name, dict(zip(fields, values)), fields, variant, bindings)
        for field, annotation in record.types().items():
            self.check(field, record.values[field], annotation)
        return record

    def function_value(self, name):
        function = self.functions.get(name)
        if function is None:
            raise ValueError(f"Função não definida: {name}")
        unknown = dict.fromkeys(function.type_params, "?")
        return FunctionValue(name, function, function_type(function.params, function.result_type, unknown))

    def call_variable(self, env, variable, name, values, depth, token):
        """Call the function in a variable, which does not hide a declared function if it holds anything else."""
        owner = env.owner(variable)
        return self.call_held(owner.values[variable] if owner else None, owner is not None, variable, name, values, depth, token)

    def call_held(self, value, exists, variable, name, values, depth, token):
        if isinstance(value, FunctionValue):
            return self.run_function(value.code, value, values, depth, value.captures, value.bindings)
        if not exists or name in self.functions or name in BUILTINS or name in self.externals or name in self.structures:
            return self.invoke(name, values, None, depth, token)
        raise ValueError(f"{variable} não é uma função, é {value_type(value)}")

    def call_value(self, value, values, depth):
        if not isinstance(value, FunctionValue):
            raise ValueError(f"A chamada exige uma função, recebeu {value_type(value)}")
        return self.run_function(value.code, value, values, depth, value.captures, value.bindings)

    def method(self, value, name):
        """Return a method with the value that it receives, or the function in a field with this name."""
        if not isinstance(value, Record):
            raise ValueError(f"{value_type(value)} não tem o método {name}")
        if f"{value.type_name}.{name}" in self.functions:
            return Method(f"{value.type_name}.{name}", value)
        if name not in value.values:
            raise ValueError(f"{value.type_name} não tem o método {name}")
        return value.values[name]

    def call_method(self, target, values, labels, depth):
        """Call what the method above returned, with the defaults of the arguments that are missing."""
        if not isinstance(target, Method):
            if labels:
                raise ValueError("Argumentos nomeados exigem função ou estrutura declarada")
            return self.call_value(target, values, depth)
        name, function = target.name, self.functions[target.name]
        params = function.params[1:]
        missing = missing_arguments(len(values), labels, params)
        defaults = [self.functions.get(default_function(name, item)) for item in missing]
        if missing and all(defaults) and len(values) + len(missing) == len(params):
            values = values + [self.run_function(code, name, [], depth) for code in defaults]
            labels = [*labels, *missing] if labels else labels
        if labels:
            values = [values[i] for i in argument_order(params, labels)]
        return self.run_function(function, name, [target.value, *values], depth)

    def call_functional(self, name, values, depth, token):
        """Run a built-in that calls a function for each element of a list."""
        if len(values) != FUNCTIONAL[name] or type(values[0]) is not list or not isinstance(values[-1], FunctionValue):
            raise ValueError(f"{name} exige {'lista, valor inicial e função' if name == 'reduce' else 'lista e função'}")
        items, function = list(values[0]), values[-1]
        if name == "reduce":
            result = values[1]
            for item in items:
                result = self.call_value(function, [result, item], depth)
            return result
        if name in ("any", "all"):
            return self.search(name, items, function, depth)
        results = [self.call_value(function, [item], depth) for item in items]
        if name == "map":
            return results
        if name in ("filter", "count"):
            if not set(map(type, results)) <= {bool}:
                raise ValueError(f"{name} exige função que retorne bool")
            return sum(results) if name == "count" else [item for item, kept in zip(items, results) if kept]
        keys = order_keys(results)
        if keys is None:
            raise ValueError(f"sort_by exige função que retorne {SORTABLE}")
        return arranged(items, keys)

    def search(self, name, items, function, depth):
        """Call the function until an element decides the result of any or all."""
        for item in items:
            result = self.call_value(function, [item], depth)
            if type(result) is not bool:
                raise ValueError(f"{name} exige função que retorne bool")
            if result == (name == "any"):
                return result
        return name == "all"

    def run_function(self, function, name, values, depth, captures=(), outer=None):
        """Run a function with the values that it keeps and the types that the function around it already knows."""
        expected = len(function.params) - len(captures)
        if len(values) != expected:
            raise ValueError(f"'{name}' espera {counted(expected, 'argumento')}, recebeu {len(values)}")
        values, kind = [*captures, *values], function.result_type
        if not outer and self.hot and (found := self.hot.ready(function, values, depth + 1)):
            unit, scopes, entry = found
            try:
                signal = unit.run(scopes, entry.types, {}, (), (), depth + 1)
            except FAILURES as error:
                raise unit.explained(error, self.budget) from None
            result = signal[1] if signal[0] == "return" else None
            if type(result) is not entry.result:
                self.check(f"retorno de {name}", result, kind)
            return result
        if self.scope_class is TypedEnvironment and not function.type_params and not outer:
            local, bindings = self.proven_scope(function, values), {}
        else:
            local, bindings = self.checked_scope(function, values, dict(outer or ()))
            kind = substitute(kind, bindings)
        result = self.run(function.code, local, depth + 1, bindings)
        if type(result) is not PRIMITIVES.get(kind):
            self.check(f"retorno de {name}", result, kind)
        return result

    def proven_scope(self, function, values):
        """Return the scope of a function whose arguments the type checker already proved."""
        local = TypedEnvironment(self.globals)
        local.types = dict(function.params)
        local.values = dict(zip(local.types, values))
        for name, value in local.values.items():
            if type(value) is Record:
                learn_type(name, value, local.types[name])
        return local

    def checked_scope(self, function, values, bindings):
        """Return the scope of a function and the types that its arguments give to its type parameters."""
        local, outer = self.scope_class(self.globals), dict(bindings)
        for (param, annotation), value in zip(function.params, values):
            if type(value) is PRIMITIVES.get(annotation):
                local.values[param], local.types[param] = value, annotation
                continue
            annotation = substitute(annotation, outer)
            if annotation and not bind_type(value_type(value), annotation, function.type_params, bindings):
                raise ValueError(f"Argumento exige {substitute(annotation, bindings)}, recebeu {value_type(value)}")
        complete_bindings(function.type_params, bindings)
        for (param, annotation), value in zip(function.params, values):
            if param not in local.values:
                local.declare(param, value, substitute(annotation, bindings))
        return local, bindings
