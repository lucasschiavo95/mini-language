"""Dispatch Mini calls while preserving the VM's shared execution state."""
from mini_runtime.frontend.callargs import argument_order
from mini_runtime.runtime.builtin_runtime import builtin_call
from mini_runtime.runtime.collections_ops import append, insert
from mini_runtime.runtime.runtime_tasks import task_action
from mini_runtime.runtime.environment import Environment, check_type
from mini_runtime.semantics.typesystem import BUILTINS, Record, bind_type, complete_bindings, substitute, value_type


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
        self.active_envs = active_envs

    def invoke(self, name, values, labels, depth, token):
        if labels is not None:
            values = [values[i] for i in argument_order(self.parameters(name), labels)]
        # The compiler rejects functions with the name of a built-in or structure.
        if name in self.functions:
            return self.call_function(name, values, depth)
        if name == "append":
            if len(values) != 2 or type(values[0]) is not list:
                raise ValueError("append exige lista e elemento")
            append(self.active_envs.values(), *values, self.budget.limits.max_collection_items)
            return True
        if name == "spawn":
            return self.tasks.spawn(values, token)
        if name == "parallel_map":
            return self.tasks.parallel_map(values, token)
        if name in ("join_task", "cancel_task"):
            return task_action(name, values)
        if name in self.externals:
            return self.call_external(name, values)
        if name in self.structures:
            return self.create_record(name, values)
        if name == "insert":
            if len(values) != 3 or type(values[0]) is not list or type(values[1]) is not int:
                raise ValueError("insert exige lista, posição e elemento")
            insert(self.active_envs.values(), *values, self.budget.limits.max_collection_items)
            return True
        if name in BUILTINS:
            result = builtin_call(name, values, self.context)
            self.budget.check_value(result)
            return result
        raise ValueError(f"Função não definida: {name}")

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
        type_name, variant, fields = self.structures[name]
        if len(values) != len(fields):
            raise ValueError(f"{name} espera {len(fields)} campos")
        for (field, annotation), value in zip(fields, values):
            check_type(field, value, annotation)
        return Record(type_name, {field: value for (field, _), value in zip(fields, values)}, dict(fields), variant)

    def call_function(self, name, values, depth):
        function = self.functions[name]
        if len(values) != len(function.params):
            raise ValueError(f"'{name}' espera {len(function.params)} argumentos, recebeu {len(values)}")
        bindings = {}
        for (_, annotation), value in zip(function.params, values):
            if annotation and not bind_type(value_type(value), annotation, function.type_params, bindings):
                raise ValueError(f"Argumento exige {substitute(annotation, bindings)}, recebeu {value_type(value)}")
        complete_bindings(function.type_params, bindings)
        local = Environment(self.globals)
        for (param, annotation), value in zip(function.params, values):
            local.declare(param, value, substitute(annotation, bindings))
        result = self.run(function.code, local, depth + 1, bindings)
        check_type(f"retorno de {name}", result, substitute(function.result_type, bindings))
        return result
