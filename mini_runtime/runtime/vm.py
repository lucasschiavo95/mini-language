from mini_runtime.runtime.operations import BINARY, OPERATOR_OPS, execute_operator
from mini_runtime.runtime.collections_ops import COLLECTION_OPS, execute_collection
from mini_runtime.semantics.typesystem import BUILTINS, Record, builtin_call, bind_type, substitute, value_type
from mini_runtime.runtime.runtime_values import Environment, boolean, check_type, validate_append, validate_collection_update
from mini_runtime.runtime.runtime_tasks import TaskRuntime, task_action




class MiniRuntimeError(ValueError):
    def __init__(self, message):
        super().__init__(message)
        self.frames = []

    def add_frame(self, name, token):
        if token:
            self.frames.append(f"em {name} (linha {token.line}, coluna {token.col})")

    def __str__(self):
        return super().__str__() + "".join("\n  " + frame for frame in self.frames)


class _ReturnSignal(BaseException):
    def __init__(self, value):
        self.value = value


class _LoopSignal(BaseException):
    def __init__(self, kind):
        self.kind = kind


def execute(instructions, max_steps=100_000, state=None, task_depth=0, cancel_event=None, trace=None, limits=None, budget=None):
    from mini_runtime.runtime.limits import Budget, Limits
    owner = budget is None
    if owner:
        budget = Budget(limits or Limits(max_steps=None if max_steps == 0 else max_steps))
    if state is None:
        state = {}
    globals_ = state.setdefault("globals", Environment())
    functions = state.setdefault("functions", {})
    structures = state.setdefault("structures", {})
    externals = state.setdefault("externals", {})
    builtin_context = {**state, '_budget': budget, '_cancel_event': cancel_event}
    task_runtime = TaskRuntime(globals_, functions, structures, externals, state.get("argv", []),
                               budget, task_depth, cancel_event)
    active_envs = {}

    def run(code, env, depth=0, type_bindings=None):
        active_envs[depth] = env
        try:
            try:
                return run_frame(code, env, depth, type_bindings)
            except _ReturnSignal as signal:
                return signal.value
            except _LoopSignal:
                raise MiniRuntimeError("Saída de laço sem laço correspondente") from None
        finally:
            active_envs.pop(depth, None)

    def run_frame(code, env, depth, type_bindings):
        type_bindings = type_bindings or {}
        if depth > budget.limits.max_depth:
            raise ValueError("Limite de chamadas atingido")
        stack = []
        iterators = []
        loop_signal = None
        pc = 0
        while pc < len(code):
            index = pc
            op = None
            args = []
            try:
                if cancel_event is not None and cancel_event.is_set():
                    raise ValueError("Tarefa cancelada")
                budget.tick()
                op, *args = code[pc]
                if trace is not None:
                    trace(code.locations[index], op, env, depth, id(code), index)
                pc += 1
                if op == "PUSH":
                    budget.check_value(args[0])
                    stack.append(args[0])
                elif op == "LOAD":
                    stack.append(env.load(args[0]))
                elif op in ("DECLARE", "CONST"):
                    env.declare(args[0], stack.pop(), substitute(args[1], type_bindings), constant=op == "CONST")
                elif op == "STORE":
                    env.store(args[0], stack.pop())
                elif op == "ENTER":
                    env = Environment(env)
                    active_envs[depth] = env
                elif op == "LEAVE":
                    env = env.parent
                    active_envs[depth] = env
                elif op == "UNWIND":
                    for _ in range(args[0]):
                        if env.parent is None:
                            raise ValueError("Escopo inválido")
                        env = env.parent
                    active_envs[depth] = env
                elif op == "ITER_INIT":
                    value = stack.pop()
                    from mini_runtime.runtime.frozen import Frozen
                    if type(value) not in (list, dict, str) and not isinstance(value, Frozen):
                        raise ValueError("for exige lista, dicionário ou string")
                    iterators.append(iter(list(value)))
                elif op == "ITER_NEXT":
                    try:
                        stack.append(next(iterators[-1]))
                    except StopIteration:
                        pc = args[0]
                elif op == "ITER_END":
                    iterators.pop()
                elif op in COLLECTION_OPS:
                    if op in ("LIST", "DICT") and args[0] > budget.limits.max_collection_items:
                        raise ValueError("Limite de tamanho de coleção atingido")
                    if (op == "SET_INDEX" and len(stack) >= 3 and type(stack[-3]) is dict
                            and type(stack[-2]) in (str, int, bool)
                            and stack[-2] not in stack[-3]
                            and len(stack[-3]) >= budget.limits.max_collection_items):
                        raise ValueError("Limite de tamanho de coleção atingido")
                    execute_collection(op, args, stack, active_envs.values())
                elif op == "DEF":
                    functions[args[0]] = args[1]
                elif op == "EXTERN":
                    externals[args[0]] = args[1:]
                elif op == "STRUCT":
                    structures[args[0]] = args[1]
                elif op in ("CALL", "CALL_NAMED"):
                    name, count = args[:2]
                    values = stack[-count:] if count else []
                    if count:
                        del stack[-count:]
                    if op == "CALL_NAMED":
                        from mini_runtime.frontend.callargs import argument_order
                        if name in functions:
                            params = functions[name].params
                        elif name in externals:
                            params = externals[name][0]
                        elif name in structures:
                            params = structures[name]
                        else:
                            raise ValueError("Argumentos nomeados exigem função ou estrutura declarada")
                        values = [values[i] for i in argument_order(params, args[2])]
                    if name == "spawn":
                        stack.append(task_runtime.spawn(values, code.locations[index]))
                        continue
                    if name in ("join_task", "cancel_task"):
                        stack.append(task_action(name, values))
                        continue
                    if name == "append":
                        if len(values) != 2 or type(values[0]) is not list:
                            raise ValueError("append exige lista e elemento")
                        if len(values[0]) >= budget.limits.max_collection_items:
                            raise ValueError("Limite de tamanho de coleção atingido")
                        values[0].append(values[1])
                        try:
                            if type(values[1]) in (int, float, bool, str):
                                validate_append(active_envs.values(), values[0], values[1])
                            else:
                                validate_collection_update(active_envs.values(), values[0], values[1])
                        except ValueError:
                            values[0].pop()
                            raise
                        stack.append(True)
                        continue
                    if name == "parallel_map":
                        stack.append(task_runtime.parallel_map(values, code.locations[index]))
                        continue
                    if name in externals:
                        from mini_runtime.runtime.ffi import invoke
                        if budget.limits.policy:
                            budget.limits.policy.library(externals[name][2])
                        result = invoke(externals[name], values)
                        budget.check_value(result)
                        stack.append(result)
                        continue
                    if name in structures:
                        fields = structures[name]
                        if count != len(fields):
                            raise ValueError(f"{name} espera {len(fields)} campos")
                        for (field, annotation), value in zip(fields, values):
                            check_type(field, value, annotation)
                        stack.append(Record(name, dict(zip((f for f, _ in fields), values)), dict(fields)))
                        continue
                    if name in BUILTINS:
                        result = builtin_call(name, values, builtin_context)
                        budget.check_value(result)
                        stack.append(result)
                        continue
                    if name not in functions:
                        raise ValueError(f"Função não definida: {name}")
                    function = functions[name]
                    if count != len(function.params):
                        raise ValueError(f"'{name}' espera {len(function.params)} argumentos, recebeu {count}")
                    bindings = {}
                    for (_, annotation), value in zip(function.params, values):
                        if annotation and not bind_type(value_type(value), annotation, function.type_params, bindings):
                            raise ValueError(f"Argumento exige {substitute(annotation, bindings)}, recebeu {value_type(value)}")
                    for variable in function.type_params:
                        bindings.setdefault(variable, "?")
                    local = Environment(globals_)
                    for (param, annotation), value in zip(function.params, values):
                        local.declare(param, value, substitute(annotation, bindings))
                    result = run(function.code, local, depth + 1, bindings)
                    check_type(f"retorno de {name}", result, substitute(function.result_type, bindings))
                    stack.append(result)
                elif op == "RETURN":
                    raise _ReturnSignal(stack.pop())
                elif op == "ESCAPE":
                    raise _LoopSignal(args[0])
                elif op == "LOOP_DISPATCH":
                    if loop_signal:
                        target = args[0] if loop_signal.kind == "break" else args[1]
                        for _ in range(args[2]):
                            env = env.parent
                        active_envs[depth] = env
                        pc = target
                        loop_signal = None
                elif op == "TRY":
                    body, name, handler, final = args
                    try:
                        try:
                            local = Environment(env)
                            active_envs[depth] = local
                            run_frame(body, local, depth, type_bindings)
                        except MiniRuntimeError as error:
                            if name is None:
                                raise
                            local = Environment(env)
                            local.declare(name, str(error), "string")
                            active_envs[depth] = local
                            run_frame(handler, local, depth, type_bindings)
                    finally:
                        try:
                            local = Environment(env)
                            active_envs[depth] = local
                            run_frame(final, local, depth, type_bindings)
                        finally:
                            active_envs[depth] = env
                elif op in OPERATOR_OPS:
                    budget.before_operator(op, stack)
                    execute_operator(op, stack)
                    budget.check_value(stack[-1])
                elif op == "POP":
                    stack.pop()
                elif op == "PRINT":
                    value = stack.pop()
                    print(str(value).lower() if type(value) is bool else value)
                elif op == "JUMP":
                    pc = args[0]
                elif op == "JUMP_IF_FALSE":
                    if not boolean(stack.pop()):
                        pc = args[0]
                else:
                    raise ValueError(f"Instrução desconhecida: {op}")
            except _LoopSignal as signal:
                if op == "TRY" and pc < len(code) and code[pc][0] == "LOOP_DISPATCH":
                    loop_signal = signal
                else:
                    raise
            except MiniRuntimeError as error:
                if op in ("CALL", "CALL_NAMED"):
                    error.add_frame(args[0], code.locations[index])
                raise
            except (ValueError, ZeroDivisionError, OverflowError, IndexError) as error:
                token = code.locations[index]
                location = f"Linha {token.line}, coluna {token.col}: " if token else ""
                if token and token.source:
                    location = f"{token.source}: " + location
                failure = MiniRuntimeError(location + str(error))
                failure.token = token
                raise failure from None
        return None

    try:
        run(instructions, globals_)
        return globals_.values
    finally:
        if owner:
            budget.close()
