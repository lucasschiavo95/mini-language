"""Execute Mini bytecode."""
import math

from mini_runtime.runtime.collections_ops import COLLECTION_OPS, Pairs, current_item, take
from mini_runtime.runtime.environment import Environment, TypedEnvironment, boolean
from mini_runtime.runtime.errors import MiniRuntimeError, located
from mini_runtime.runtime.frozen import Frozen
from mini_runtime.runtime.hot_code import HotCode
from mini_runtime.runtime.limits import MAX_STEPS, Budget, Limits
from mini_runtime.runtime.operations import OPERATOR_OPS, direct, execute_operator
from mini_runtime.runtime.sets import Set
from mini_runtime.runtime.runtime_tasks import TaskRuntime
from mini_runtime.runtime.vm_calls import CallDispatcher, Method, closure
from mini_runtime.semantics.typesystem import Variant, substitute


def execute(instructions, max_steps=MAX_STEPS, state=None, task_depth=0, cancel_event=None, trace=None, limits=None, budget=None):
    owner = budget is None
    if owner:
        budget = Budget(limits or Limits(max_steps=None if max_steps == 0 else max_steps), local=True)
    if state is None:
        state = {}
    globals_ = state.setdefault("globals", TypedEnvironment() if instructions.typed else Environment())
    # Tasks and later entries of a session follow the program that created the state.
    scope_class = type(globals_)
    functions = state.setdefault("functions", {})
    structures = state.setdefault("structures", {})
    externals = state.setdefault("externals", {})
    builtin_context = {**state, '_budget': budget, '_cancel_event': cancel_event}
    task_runtime = TaskRuntime(globals_, functions, structures, externals, state.get("argv", []),
                               budget, task_depth, cancel_event)
    active_envs = {}
    # Bind the names used by every instruction once.
    limits = budget.limits
    tick, check_value, before_operator = budget.tick, budget.check_value, budget.before_operator
    max_steps = math.inf if budget.max_steps is None else budget.max_steps
    safe_int, max_text = budget.safe_int, limits.max_string_length

    prepared = {}

    def prepare(code):
        """Return the instructions of a code, with the constants within the limits checked only once."""
        if id(code) not in prepared:
            # The code stays with its instructions so that no other object receives its id.
            prepared[id(code)] = code, [
                ("CONSTANT", args[0]) if op == "PUSH" and budget.accepts(args[0]) else (op, *args) for op, *args in code]
        return prepared[id(code)][1]

    def run(code, env, depth=0, type_bindings=None):
        found = hot.function(code, env) if hot and depth else None
        if found:
            signal = run_unit(found, code, depth, type_bindings or {})
            return signal[1] if signal[0] == "return" else None
        active_envs[depth] = env
        try:
            signal = run_frame(code, env, depth, type_bindings or {})
        finally:
            active_envs.pop(depth, None)
        if signal is None:
            return None
        kind, value = signal
        if kind != "return":
            raise MiniRuntimeError("Saída de laço sem laço correspondente")
        return value

    def run_unit(found, code, depth, type_bindings):
        """Run the translation of a function."""
        if depth > limits.max_depth:
            raise ValueError("Limite de chamadas atingido")
        unit, values, types = found
        try:
            return unit.run(values, types, type_bindings, (), (), depth)
        except (ValueError, ArithmeticError, IndexError, RecursionError) as error:
            raise explained(error, code, failed_at(unit, error)) from None

    def failed_at(unit, error):
        position, owed = unit.place(error)
        budget.add(owed)
        return position

    def explained(error, code, index, target=None):
        """Tell where an instruction failed, or add the call to an error that already knows it."""
        if not isinstance(error, MiniRuntimeError):
            return located(error, code.locations[index])
        op, *args = code[index]
        if op in ("CALL", "CALL_NAMED", "CALL_VARIABLE"):
            error.add_frame(args[0], code.locations[index])
        elif op in ("CALL_VALUE", "CALL_METHOD"):
            method = op == "CALL_METHOD" and isinstance(target, Method)
            error.add_frame(target.name if method else "fn", code.locations[index])
        return error

    def run_block(code, env, depth, type_bindings, caught=None):
        """Run one part of a try statement in its own scope."""
        local = scope_class(env)
        if caught is not None:
            local.declare(*caught, "string")
        active_envs[depth] = local
        try:
            return run_frame(code, local, depth, type_bindings)
        finally:
            active_envs[depth] = env

    def run_try(args, env, depth, type_bindings):
        body, name, handler, final = args
        signal = failure = None
        try:
            try:
                signal = run_block(body, env, depth, type_bindings)
            except MiniRuntimeError as error:
                if name is None:
                    raise
                signal = run_block(handler, env, depth, type_bindings, (name, error.reported or str(error)))
        except BaseException as error:
            failure = error
        # Leaving the finally block early replaces a pending error or exit.
        override = run_block(final, env, depth, type_bindings)
        if override is not None:
            return override
        if failure is not None:
            raise failure
        return signal

    def run_frame(code, env, depth, type_bindings):
        """Return None at the end of the code or an early exit as (kind, value)."""
        if depth > limits.max_depth:
            raise ValueError("Limite de chamadas atingido")
        stack = []
        iterators = []
        loop_signal = None
        target = unit = None
        pc = 0
        size = len(code)
        instructions = prepare(code)
        while pc < size:
            index = pc
            op = None
            try:
                if cancel_event is not None and cancel_event.is_set():
                    raise ValueError("Tarefa cancelada")
                if budget.local and budget.steps < max_steps:
                    budget.steps += 1
                else:
                    tick()
                instruction = instructions[pc]
                op = instruction[0]
                if trace is not None:
                    trace(code.locations[index], op, env, depth, id(code), index)
                pc += 1
                # The most frequent instructions come first.
                if op == "LOAD":
                    name, scope = instruction[1], env
                    while name not in scope.values:
                        scope = scope.parent
                        if scope is None:
                            raise ValueError(f"Variável não definida: {name}")
                    stack.append(scope.values[name])
                elif op == "CONSTANT":
                    stack.append(instruction[1])
                elif op == "PUSH":
                    check_value(instruction[1])
                    stack.append(instruction[1])
                elif op in OPERATOR_OPS:
                    result = direct(op, stack, safe_int, max_text)
                    if result is not None:
                        stack.pop()
                        stack[-1] = result
                        continue
                    before_operator(op, stack)
                    execute_operator(op, stack)
                    check_value(stack[-1])
                elif op == "STORE":
                    env.store(instruction[1], stack.pop())
                elif op == "JUMP":
                    pc = instruction[1]
                    if pc < index and hot and (found := hot.loop(code, pc, env, stack, iterators)):
                        unit, values, types = found
                        place, scopes, ended = unit.run(values, types, type_bindings, stack, iterators, depth)
                        unit = None
                        if place == "return":
                            return place, scopes
                        pc = place
                        for _ in range(scopes):
                            env = env.parent
                        active_envs[depth] = env
                        del iterators[len(iterators) - ended:]
                elif op == "JUMP_IF_FALSE":
                    if not boolean(stack.pop()):
                        pc = instruction[1]
                elif op == "ENTER":
                    env = scope_class(env)
                    active_envs[depth] = env
                elif op == "LEAVE":
                    env = env.parent
                    active_envs[depth] = env
                elif op in ("CALL", "CALL_NAMED"):
                    values = take(stack, instruction[2])
                    labels = instruction[3] if op == "CALL_NAMED" else None
                    stack.append(calls.invoke(instruction[1], values, labels, depth, code.locations[index]))
                elif op == "CALL_VARIABLE":
                    values = take(stack, instruction[3])
                    stack.append(calls.call_variable(env, *instruction[1:3], values, depth, code.locations[index]))
                elif op == "CALL_VALUE":
                    values = take(stack, instruction[1])
                    stack.append(calls.call_value(stack.pop(), values, depth))
                elif op == "RETURN":
                    return "return", stack.pop()
                elif op == "RETURN_NOTHING":
                    return "return", None
                elif op in ("DECLARE", "CONST"):
                    env.declare(instruction[1], stack.pop(), substitute(instruction[2], type_bindings),
                                constant=op == "CONST")
                elif op in COLLECTION_OPS:
                    COLLECTION_OPS[op](instruction[1:], stack, calls.checked_scopes, limits.max_collection_items)
                elif op == "ITER_NEXT":
                    try:
                        stack.append(next(iterators[-1]))
                    except StopIteration:
                        pc = instruction[1]
                elif op == "FUNCTION":
                    stack.append(calls.function_value(instruction[1]))
                elif op == "LAMBDA":
                    captures = take(stack, instruction[2])
                    stack.append(closure(instruction[1], captures, type_bindings))
                elif op == "METHOD":
                    stack.append(calls.method(stack.pop(), instruction[1]))
                elif op == "CALL_METHOD":
                    values = take(stack, instruction[1])
                    target = stack.pop()
                    stack.append(calls.call_method(target, values, instruction[2], depth))
                elif op == "POP":
                    stack.pop()
                elif op == "PRINT":
                    value = stack.pop()
                    print(str(value).lower() if type(value) is bool else value)
                elif op == "ITER_VALUE":
                    stack.append(current_item(iterators[-1]))
                elif op in ("ITER_INIT", "ITER_PAIRS"):
                    value = stack.pop()
                    if type(value) not in (list, dict, str, Set, Frozen):
                        raise ValueError("for exige lista, dicionário, conjunto ou string")
                    iterators.append(iter(list(value)) if op == "ITER_INIT" else Pairs(value))
                elif op == "ITER_END":
                    iterators.pop()
                elif op == "UNWIND":
                    for _ in range(instruction[1]):
                        if env.parent is None:
                            raise ValueError("Escopo inválido")
                        env = env.parent
                    active_envs[depth] = env
                elif op == "PROPAGATE":
                    value = stack.pop()
                    if not isinstance(value, Variant):
                        raise ValueError("? exige Result ou Option")
                    if value.tag in ("Err", "Nothing"):
                        return "return", value
                    stack.append(value.value)
                elif op == "TRY":
                    signal = run_try(instruction[1:], env, depth, type_bindings)
                    if signal is not None:
                        if signal[0] == "return" or pc >= size or code[pc][0] != "LOOP_DISPATCH":
                            return signal
                        loop_signal = signal
                elif op == "ESCAPE":
                    return instruction[1], instruction[2] if len(instruction) > 2 else 0
                elif op == "LOOP_DISPATCH":
                    if loop_signal is not None and loop_signal[1]:
                        # It leaves this loop too, and the next instruction may know the one around it.
                        loop_signal = loop_signal[0], loop_signal[1] - 1
                        if pc >= size or code[pc][0] != "LOOP_DISPATCH":
                            return loop_signal
                    elif loop_signal is not None:
                        pc = instruction[1] if loop_signal[0] == "break" else instruction[2]
                        for _ in range(instruction[3]):
                            env = env.parent
                        active_envs[depth] = env
                        loop_signal = None
                elif op == "DEF":
                    functions[instruction[1]] = instruction[2]
                elif op == "EXTERN":
                    externals[instruction[1]] = instruction[2:]
                elif op == "STRUCT":
                    structures[instruction[1]] = instruction[1], None, *instruction[2:]
                elif op == "ENUM":
                    for variant, fields in instruction[2]:
                        structures[f"{instruction[1]}.{variant}"] = instruction[1], variant, fields, *instruction[3:]
                else:
                    raise ValueError(f"Instrução desconhecida: {op}")
            except (ValueError, ArithmeticError, IndexError, RecursionError) as error:
                raise explained(error, code, failed_at(unit, error) if unit else index, target) from None
        return None

    calls = CallDispatcher(functions, structures, externals, globals_, budget, builtin_context,
                           task_runtime, run, active_envs)
    # The debugger stops at every instruction, and a program that was not checked needs the checks of the interpreter.
    translates = trace is None and scope_class is TypedEnvironment
    hot = HotCode(calls, budget, globals_, builtin_context, cancel_event) if translates else None
    try:
        run(instructions, globals_)
        return globals_.values
    finally:
        if owner:
            budget.close()
