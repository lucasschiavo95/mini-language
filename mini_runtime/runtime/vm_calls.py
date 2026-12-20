"""Dispatch Mini calls while preserving the VM's shared execution state."""
from mini_runtime.runtime.runtime_tasks import task_action
from mini_runtime.runtime.runtime_values import Environment, check_type, validate_append, validate_collection_update
from mini_runtime.semantics.typesystem import BUILTINS, Record, bind_type, builtin_call, substitute, value_type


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

    def invoke(self, name, values, count, labels, depth, token):
        if labels is not None:
            from mini_runtime.frontend.callargs import argument_order
            if name in self.functions:
                params = self.functions[name].params
            elif name in self.externals:
                params = self.externals[name][0]
            elif name in self.structures:
                params = self.structures[name]
            else:
                raise ValueError("Argumentos nomeados exigem função ou estrutura declarada")
            values = [values[i] for i in argument_order(params, labels)]
        if name == "spawn":
            return self.tasks.spawn(values, token)
        if name in ("join_task", "cancel_task"):
            return task_action(name, values)
        if name == "append":
            if len(values) != 2 or type(values[0]) is not list:
                raise ValueError("append exige lista e elemento")
            if len(values[0]) >= self.budget.limits.max_collection_items:
                raise ValueError("Limite de tamanho de coleção atingido")
            values[0].append(values[1])
            try:
                if type(values[1]) in (int, float, bool, str):
                    validate_append(self.active_envs.values(), values[0], values[1])
                else:
                    validate_collection_update(self.active_envs.values(), values[0], values[1])
            except ValueError:
                values[0].pop()
                raise
            return True
        if name == "parallel_map":
            return self.tasks.parallel_map(values, token)
        if name in self.externals:
            from mini_runtime.runtime.ffi import invoke
            if self.budget.limits.policy:
                self.budget.limits.policy.library(self.externals[name][2])
            result = invoke(self.externals[name], values)
            self.budget.check_value(result)
            return result
        if name in self.structures:
            fields = self.structures[name]
            if count != len(fields):
                raise ValueError(f"{name} espera {len(fields)} campos")
            for (field, annotation), value in zip(fields, values):
                check_type(field, value, annotation)
            return Record(name, dict(zip((f for f, _ in fields), values)), dict(fields))
        if name in BUILTINS:
            result = builtin_call(name, values, self.context)
            self.budget.check_value(result)
            return result
        if name not in self.functions:
            raise ValueError(f"Função não definida: {name}")
        function = self.functions[name]
        if count != len(function.params):
            raise ValueError(f"'{name}' espera {len(function.params)} argumentos, recebeu {count}")
        bindings = {}
        for (_, annotation), value in zip(function.params, values):
            if annotation and not bind_type(value_type(value), annotation, function.type_params, bindings):
                raise ValueError(f"Argumento exige {substitute(annotation, bindings)}, recebeu {value_type(value)}")
        for variable in function.type_params:
            bindings.setdefault(variable, "?")
        local = Environment(self.globals)
        for (param, annotation), value in zip(function.params, values):
            local.declare(param, value, substitute(annotation, bindings))
        result = self.run(function.code, local, depth + 1, bindings)
        check_type(f"retorno de {name}", result, substitute(function.result_type, bindings))
        return result
