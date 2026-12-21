from mini_runtime.runtime.vm_calls import CallDispatcher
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
        budget = Budget(limits or Limits(max_steps=None if max_steps == 0 else max_steps), local=True)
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
    tick = budget.tick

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
                tick()
                instruction = code[pc]
                op, args = instruction[0], instruction[1:]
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
                    labels = args[2] if op == "CALL_NAMED" else None
                    stack.append(calls.invoke(name, values, count, labels, depth, code.locations[index]))
                elif op == "RETURN":
                    raise _ReturnSignal(stack.pop())
                elif op == "PROPAGATE":
                    from mini_runtime.semantics.typesystem import Variant
                    value = stack.pop()
                    if not isinstance(value, Variant) or value.tag not in ("Ok", "Err"):
                        raise ValueError("? exige Result")
                    if value.tag == "Err":
                        raise _ReturnSignal(value)
                    stack.append(value.value)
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

    calls = CallDispatcher(functions, structures, externals, globals_, budget, builtin_context,
                           task_runtime, run, active_envs)
    try:
        run(instructions, globals_)
        return globals_.values
    finally:
        if owner:
            budget.close()
