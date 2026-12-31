"""Execute Mini bytecode."""
import math

from mini_runtime.runtime.collections_ops import COLLECTION_OPS, current_item, iterate, take
from mini_runtime.runtime.depth import allow_depth
from mini_runtime.runtime.display import text_of
from mini_runtime.runtime.environment import Environment, TypedEnvironment, boolean
from mini_runtime.runtime.errors import FAILURES, MiniRuntimeError, explained
from mini_runtime.runtime.hot_code import HotCode
from mini_runtime.runtime.limits import MAX_STEPS, Budget, Limits
from mini_runtime.runtime.operations import OPERATOR_OPS, direct, execute_operator
from mini_runtime.runtime.runtime_tasks import TaskRuntime
from mini_runtime.runtime.vm_calls import CallDispatcher, Method, closure
from mini_runtime.semantics.typesystem import Variant, substitute

DECLARATIONS = {"DEF", "EXTERN", "STRUCT", "ENUM"}


def execute(instructions, max_steps=MAX_STEPS, state=None, task_depth=0, cancel_event=None, trace=None, limits=None, budget=None):
    allow_depth()
    owner = budget is None
    if owner:
        budget = Budget(limits or Limits(max_steps=None if max_steps == 0 else max_steps), local=True)
    machine = Machine({} if state is None else state, budget, instructions.typed, task_depth, cancel_event, trace)
    try:
        machine.run(instructions, machine.globals)
        return machine.globals.values
    finally:
        if owner:
            budget.close()


class Machine:
    """The interpreter, with what the functions of a program share."""

    def __init__(self, state, budget, typed, task_depth, cancel_event, trace):
        # Tasks and later entries of a session follow the program that created the state.
        self.globals = state.setdefault("globals", TypedEnvironment() if typed else Environment())
        self.scope_class = type(self.globals)
        self.functions, self.structures, self.externals = (
            state.setdefault(name, {}) for name in ("functions", "structures", "externals"))
        self.budget, self.limits = budget, budget.limits
        self.cancel_event, self.trace = cancel_event, trace
        self.active_envs = {}  # The innermost scope of each call.
        self.prepared = {}
        context = {**state, '_budget': budget, '_cancel_event': cancel_event}
        tasks = TaskRuntime(self.globals, self.functions, self.structures, self.externals, state.get("argv", []),
                            budget, task_depth, cancel_event)
        self.calls = CallDispatcher(self.functions, self.structures, self.externals, self.globals, budget, context,
                                    tasks, self.run, self.active_envs)
        # The debugger stops at every instruction, and a program that was not checked needs the checks of the interpreter.
        translates = trace is None and self.scope_class is TypedEnvironment
        self.hot = self.calls.hot = HotCode(self.calls, budget, self.globals, context, cancel_event) if translates else None

    def prepare(self, code):
        """Return the instructions of a code, with the constants within the limits checked only once."""
        if id(code) not in self.prepared:
            # The code stays with its instructions so that no other object receives its id.
            self.prepared[id(code)] = code, [
                ("CONSTANT", args[0]) if op == "PUSH" and self.budget.accepts(args[0]) else (op, *args) for op, *args in code]
        return self.prepared[id(code)][1]

    def run(self, code, env, depth=0, type_bindings=None):
        """Run a function, or the program when the depth is zero, and return its result."""
        found = self.hot.function(code, env) if self.hot and depth else None
        if found:
            signal = self.run_unit(found, depth, type_bindings or {})
            return signal[1] if signal[0] == "return" else None
        self.active_envs[depth] = env
        try:
            signal = self.run_frame(code, env, depth, type_bindings or {})
        finally:
            self.active_envs.pop(depth, None)
        if signal is None:
            return None
        kind, value = signal
        if kind != "return":
            raise MiniRuntimeError("Saída de laço sem laço correspondente")
        return value

    def run_unit(self, found, depth, type_bindings, stack=(), iterators=()):
        """Run the translation of a function or loop."""
        if depth > self.limits.max_depth:
            raise ValueError("Limite de chamadas atingido")
        unit, values, types = found
        try:
            return unit.run(values, types, type_bindings, stack, iterators, depth)
        except FAILURES as error:
            raise unit.explained(error, self.budget) from None

    def run_block(self, code, env, depth, type_bindings, caught=None):
        """Run one part of a try statement in its own scope."""
        local = self.scope_class(env)
        if caught is not None:
            local.declare(*caught, "string")
        self.active_envs[depth] = local
        try:
            return self.run_frame(code, local, depth, type_bindings)
        finally:
            self.active_envs[depth] = env

    def run_try(self, args, env, depth, type_bindings):
        body, name, handler, final = args
        signal = failure = None
        try:
            try:
                signal = self.run_block(body, env, depth, type_bindings)
            except MiniRuntimeError as error:
                if name is None:
                    raise
                signal = self.run_block(handler, env, depth, type_bindings, (name, error.reported if error.reported is not None else str(error)))
        except BaseException as error:
            failure = error
        # Leaving the finally block early replaces a pending error or exit.
        override = self.run_block(final, env, depth, type_bindings)
        if override is not None:
            return override
        if failure is not None:
            raise failure
        return signal

    def declare(self, op, name, *args):
        """Add a function or type to the program."""
        if op == "DEF":
            self.functions[name] = args[0]
        elif op == "EXTERN":
            self.externals[name] = args
        elif op == "STRUCT":
            self.structures[name] = name, None, *args
        else:
            for variant, fields in args[0]:
                self.structures[f"{name}.{variant}"] = name, variant, fields, *args[1:]

    def run_frame(self, code, env, depth, type_bindings):
        """Return None at the end of the code or an early exit as (kind, value)."""
        if depth > self.limits.max_depth:
            raise ValueError("Limite de chamadas atingido")
        # Names for what every instruction uses.
        budget, limits, calls, hot, trace, cancel_event = self.budget, self.limits, self.calls, self.hot, self.trace, self.cancel_event
        scope_class, active_envs, safe_int, max_text = self.scope_class, self.active_envs, budget.safe_int, limits.max_string_length
        max_steps = math.inf if budget.max_steps is None else budget.max_steps
        stack, iterators = [], []
        loop_signal = target = None
        pc, size, instructions = 0, len(code), self.prepare(code)
        while pc < size:
            index = pc
            op = None
            try:
                if cancel_event is not None and cancel_event.is_set():
                    raise ValueError("Tarefa cancelada")
                if budget.local and budget.steps < max_steps:
                    budget.steps += 1
                else:
                    budget.tick()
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
                    budget.check_value(instruction[1])
                    stack.append(instruction[1])
                elif op in OPERATOR_OPS:
                    result = direct(op, stack, safe_int, max_text)
                    if result is not None:
                        stack.pop()
                        stack[-1] = result
                        continue
                    budget.before_operator(op, stack)
                    execute_operator(op, stack)
                    budget.check_value(stack[-1])
                elif op == "STORE":
                    env.store(instruction[1], stack.pop())
                elif op == "JUMP":
                    pc = instruction[1]
                    if pc < index and hot and (found := hot.loop(code, pc, env, stack, iterators)):
                        place, scopes, ended = self.run_unit(found, depth, type_bindings, stack, iterators)
                        if type(place) is str:  # A return, or an exit from a loop around the try statement.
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
                # The calls stay here because another Python function would leave less room for a deep recursion.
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
                elif op == "CALL_METHOD":
                    values = take(stack, instruction[1])
                    target = stack.pop()
                    stack.append(calls.call_method(target, values, instruction[2], depth))
                elif op == "FUNCTION":
                    stack.append(calls.function_value(instruction[1]))
                elif op == "LAMBDA":
                    captures = take(stack, instruction[2])
                    stack.append(closure(instruction[1], captures, type_bindings))
                elif op == "METHOD":
                    stack.append(calls.method(stack.pop(), instruction[1]))
                elif op == "POP":
                    stack.pop()
                elif op == "PRINT":
                    print(text_of(stack.pop()))
                elif op == "ITER_VALUE":
                    stack.append(current_item(iterators[-1]))
                elif op in ("ITER_INIT", "ITER_PAIRS"):
                    iterators.append(iterate(stack.pop(), op == "ITER_PAIRS"))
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
                    signal = self.run_try(instruction[1:], env, depth, type_bindings)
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
                elif op in DECLARATIONS:
                    self.declare(*instruction)
                else:
                    raise ValueError(f"Instrução desconhecida: {op}")
            except FAILURES as error:
                called = target.name if op == "CALL_METHOD" and isinstance(target, Method) else "fn"
                raise explained(error, code, index, called) from None
        return None
