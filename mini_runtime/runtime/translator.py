"""Translate a loop or a function of bytecode to the source of a Python function.

The interpreter in vm.py says what each instruction does, and the translation only does the same with less work. It keeps
variables in local names, joins the operations of a line and leaves to the general helpers whatever is not the common case.
A code with something else is refused, and the interpreter goes on running it. The source has no text of the program: names,
strings and other constants reach it as values.
"""
from mini_runtime.bytecode.verifier import jump_targets
from mini_runtime.frontend.compiler import Code
from mini_runtime.runtime.collections_ops import COLLECTION_OPS
from mini_runtime.runtime.translated_operations import KINDS, OPAQUE_BUILTINS, Operations, Refused, Value, is_builtin

MAX_INSTRUCTIONS = 3000
MAX_PASSES = 20
UNSUPPORTED = {"DEF", "EXTERN", "STRUCT", "ENUM", "METHOD", "CALL_METHOD"}


class Variable:
    __slots__ = ("name", "key", "local", "scope", "annotation", "kept", "stored", "constant")

    def __init__(self, name, key, local, annotation=None, scope=None, kept=False):
        # A kept variable stays in its scope, because the functions that the loop calls may use it too.
        self.name, self.key, self.local, self.annotation, self.scope, self.kept = name, key, local, annotation, scope, kept
        self.stored = self.constant = False


class State:
    """What is known before an instruction: the stack, the scopes and iterators, and the instructions not charged yet."""

    def __init__(self, stack, scopes, iterators, pending=0):
        self.stack, self.scopes, self.iterators, self.pending = stack, scopes, iterators, pending

    def copy(self):
        return State(list(self.stack), [dict(scope) for scope in self.scopes], list(self.iterators), self.pending)

    def shape(self):
        return [value.text for value in self.stack], len(self.scopes), self.iterators


class Loop:
    def __init__(self, start, end, state, parent):
        self.start, self.end, self.state, self.parent = start, end, state, parent
        self.left = False  # Whether something leaves it to the instruction after it.
        self.exits = set()  # Positions around it where something inside it goes.


class Part:
    """The body, the handler or the end of a try statement."""

    def __init__(self, start, end, final, after, state, parent):
        self.start, self.end, self.final, self.after, self.state, self.parent = start, end, final, after, state, parent


class Translator(Operations):
    def __init__(self, code, start, end, scopes, globals_, declared, accepts, safe_int, max_items, stack=(), iterators=()):
        """The scopes go from the outermost to the one of the code, and the iterators tell whether each one has pairs."""
        self.start, self.end = start, end
        self.scopes, self.globals, self.declared, self.accepts = scopes, globals_, declared, accepts
        self.limit, self.max_items = safe_int, max_items
        self.entry_stack, self.entry_iterators = stack, iterators
        self.constants, self.kinds, self.joins = {}, {}, {}
        self.code, self.size, self.parts = Code(), len(code), {}
        self.code += code
        self.code.locations += code.locations
        self.add_parts(start, end)
        body = self.code[start:end] + self.code[self.size:]
        if len(body) > MAX_INSTRUCTIONS:
            raise Refused("código longo demais")
        if any(op in UNSUPPORTED for op, *_ in body):
            raise Refused("instrução sem tradução")
        self.opaque = any(map(self.is_opaque, body))
        self.targets, self.skip = {target for op, *args in body for target in jump_targets(op, args)}, False
        self.ends = {}  # The position after each loop, by the position where it starts.
        for pc in (*range(start, end), *range(self.size, len(self.code))):
            if self.code[pc][0] == "JUMP" and self.code[pc][1] <= pc:
                self.ends[self.code[pc][1]] = pc + 1

    def add_parts(self, start, end):
        """Put the parts of each try statement after the code, where every instruction has a position of its own."""
        for pc in range(start, end):
            if self.code[pc][0] != "TRY":
                continue
            _, body, _, handler, final = self.code[pc]
            self.parts[pc] = []
            for part in (body, handler, final):
                first = len(self.code)
                self.code += [(op, args[0] + first, *args[1:]) if op in ("JUMP", "JUMP_IF_FALSE", "ITER_NEXT") else
                              (op, args[0] + first, args[1] + first, args[2]) if op == "LOOP_DISPATCH" else (op, *args) for op, *args in part]
                self.code.locations += part.locations
                self.parts[pc].append((first, len(self.code)))
                self.add_parts(first, len(self.code))

    def is_opaque(self, instruction):
        op = instruction[0]
        if op == "CALL":
            name = instruction[1]
            return self.declared.get(name, "structure") != "structure" or name in OPAQUE_BUILTINS or not is_builtin(name) and name not in self.declared
        return op in ("CALL_NAMED", "CALL_VARIABLE", "CALL_VALUE")

    # Output

    def source(self):
        """Return the source, the instruction and the count to charge of each line, and the variables that it reads from the scopes."""
        for _ in range(MAX_PASSES):
            self.lines, self.indent, self.pc, self.owed = [], 2, self.start, 0
            self.count, self.outer, self.visited, self.changed = 0, {}, 0, False
            self.loop = self.part = self.region = None  # The region is the innermost loop or part.
            self.ranges = set()
            state = State([Value(f"s{i}", kind) for i, kind in enumerate(self.entry_stack)],
                          [{} for _ in self.scopes], [(f"i{i}", pairs) for i, pairs in enumerate(self.entry_iterators)])
            self.base = state.copy()
            if self.start in self.ends and self.ends[self.start] == self.end:
                state = self.run_loop(self.start, state)
                if state:
                    self.leave(self.end, state)
            elif self.sequence(self.start, self.end, state):
                self.leave(self.end, state)
            if not self.changed:
                return self.finish()
        raise Refused("tipos instáveis")

    def finish(self):
        start = self.start, 0
        head = [(0, "def unit(E, T, B, S, I, depth):", start), (1, "n = 0", start), (1, "room = 0", start)]
        head += [(1, f"s{i} = S[{i}]", start) for i in range(len(self.entry_stack))]
        head += [(1, f"i{i} = I[{i}]", start) for i in range(len(self.entry_iterators))]
        cached = [variable for variable in self.outer.values() if not variable.kept]
        head += [(1, f"{v.local} = E[{v.scope}][{self.constant(v.name)}]", start) for v in cached]
        tail = [(1, "finally:", start)]
        tail += [(2, f"E[{v.scope}][{self.constant(v.name)}] = {v.local}", start) for v in cached if v.stored]
        tail += [(2, "if n: add(n)", start)]
        lines = [*head, (1, "try:", start), *self.lines, *tail]
        needed = [(v.scope, v.name, self.kinds[v.key]) for v in cached]
        return "\n".join(" " * indent + text for indent, text, _ in lines), [place for _, _, place in lines], needed

    def line(self, text):
        self.lines.append((self.indent, text, (self.pc, self.owed)))

    def name(self, prefix="t"):
        self.count += 1
        return f"{prefix}{self.count}"

    def temp(self, text, kind=None):
        """Give a name to the result of an expression."""
        name = self.name()
        self.line(f"{name} = {text}")
        return Value(name, kind)

    def constant(self, value):
        kind = type(value)
        if value is None or kind is bool or kind is int and value.bit_length() < 64:
            return repr(value) if kind is not int or value >= 0 else f"({value})"
        return self.constants.setdefault((kind, id(value)), (f"K{len(self.constants)}", value))[0]

    def atom(self, value):
        return value if value.atom else self.temp(value.text, value.kind)

    def flush(self, state):
        """Count the instructions since the last time."""
        if state.pending:
            self.line(f"n += {state.pending}")
            state.pending = self.owed = 0

    # Control flow

    def join_of(self, pc):
        """Return the first position where every path of a branch meets inside the current region, or None."""
        first, end = (self.region.start, self.region.end) if self.region else (self.start, self.end)
        loops = isinstance(self.region, Loop)
        if (first, end) not in self.joins:
            leaves = end + 1
            after, tail = {end: end, leaves: leaves}, {end}  # The tail has what leads to the last instruction.
            for at in range(end - 1, first - 1, -1):
                paths = [end] if at == end - 1 else []
                for target in self.successors(at):
                    if first < target <= at:
                        target = self.ends[target]  # Whatever happens in an inner loop, it ends after it.
                    if first < target < end or target == end and not loops:
                        paths.append(target)
                # A side that leaves early does not count, as long as the other one goes on.
                paths = [path for path in paths if path in tail] or paths or [leaves]
                if paths[0] in tail:
                    tail.add(at)
                place = paths[0]
                for other in paths[1:]:
                    while place != other:
                        place, other = (after[place], other) if place < other else (place, after[other])
                after[at] = place
            self.joins[first, end] = after
        join = self.joins[first, end][pc]
        return join if join <= end else None

    def successors(self, pc):
        op, *args = self.code[pc]
        if op == "JUMP":
            return args[0],
        if op in ("RETURN", "RETURN_NOTHING", "ESCAPE"):
            return ()
        return (pc + 1, args[0]) if op in ("JUMP_IF_FALSE", "ITER_NEXT") else (pc + 1,)

    def sequence(self, pc, stop, state):
        """Translate from a position to another one. Return whether the end can be reached."""
        while pc != stop:
            if pc in self.ends and not (self.loop and self.loop.start == pc):
                end = self.ends[pc]
                after = self.run_loop(pc, state)
                if after is None:
                    return False
                state.stack[:], state.scopes[:], state.iterators[:] = after.stack, after.scopes, after.iterators
                state.pending = after.pending
                pc = end
                continue
            self.visited += 1  # What two paths share may appear in both, if it is short.
            if self.visited > 2 * len(self.code) + 100 or not (self.start <= pc < self.end or self.size <= pc < len(self.code)):
                raise Refused("desvio desconhecido")
            self.pc = pc
            op, *args = self.code[pc]
            state.pending += 1
            self.owed = state.pending  # What an error in a line of this instruction leaves to charge.
            if op == "JUMP":
                if args[0] == stop:
                    return True
                if self.is_exit(args[0]):
                    self.jump(args[0], state)
                    return False
                pc = args[0]
                continue
            if op == "JUMP_IF_FALSE":
                pc = self.branch(pc, args[0], stop, state)
                if pc is None:
                    return False
                continue
            if op == "ESCAPE":
                self.escape(state, *args)
                return False
            if op == "TRY":
                if not self.run_try(pc, args[1], state):
                    return False
            elif op in ("RETURN", "RETURN_NOTHING", "PROPAGATE"):
                if self.give_back(op, state):
                    return False
            else:
                method = getattr(self, "op_" + op, None)
                if method:
                    method(state, *args)
                elif op in COLLECTION_OPS:
                    self.collection(state, op, args)
                else:
                    self.operator(state, op)
            pc += 1
            if self.skip:
                self.skip = False
                state.pending += 1
                pc += 1
        return True

    def is_exit(self, target):
        """Tell whether a jump starts another iteration or leaves the loop."""
        if isinstance(self.region, Loop):
            return not self.region.start < target < self.region.end
        return self.region is None and target >= self.end

    def jump(self, target, state):
        self.flush(state)
        loop = self.loop
        while loop and target not in (loop.start, loop.end):
            loop = loop.parent
        if loop is None:
            if self.start <= target < self.end or target >= self.size:
                raise Refused("desvio desconhecido")
            self.leave(target, state)
            return
        if state.shape() != loop.state.shape():
            raise Refused("pilha diferente na volta do laço")
        if loop is self.loop:
            loop.left = loop.left or target == loop.end
            self.line("break" if target == loop.end else "continue")
            return
        self.loop.exits.add(target)
        self.line(f"x{self.loop.start} = {target}")
        self.line("break")

    def leave(self, target, state):
        """Go back to the interpreter at another position, or end the function."""
        scopes, iterators = len(self.base.scopes) - len(state.scopes), len(self.base.iterators) - len(state.iterators)
        if state.shape()[0] != self.base.shape()[0] or scopes < 0 or iterators < 0:
            raise Refused("saída desconhecida")
        self.charge(state)
        self.line(f"return {target}, {scopes}, {iterators}")

    def charge(self, state):
        self.flush(state)
        self.line("pay(n); n = 0")

    def give_back(self, op, state):
        """Translate a return and tell whether it always happens."""
        part = self.part
        while part:
            if part.final:
                raise Refused("saída de finally")
            part = part.parent
        value = self.atom(state.stack.pop()) if op != "RETURN_NOTHING" else Value("None")
        if op == "PROPAGATE":
            self.line(f"if type({value.text}) is not Variant: refuse()")
            self.line(f'if {value.text}.tag == "Err" or {value.text}.tag == "Nothing":')
            self.indent += 1
            self.charge(state.copy())
        else:
            self.charge(state)
        self.line(f'return "return", {value.text}, 0')
        if op != "PROPAGATE":
            return True
        self.indent -= 1
        state.stack.append(self.temp(f"{value.text}.value"))
        return False

    def settle(self, state):
        """Give a name to what waits on the stack, so that it does not change in the code that follows."""
        state.stack[:] = [value if value.constant or value.atom and not value.uses else self.temp(value.text, value.kind) for value in state.stack]
        self.flush(state)

    def run_try(self, pc, name, state):
        """Translate a try statement and return whether something goes to the instruction after it."""
        body, handler, final = self.parts[pc]
        catches, ends = name is not None, final[0] < final[1]
        self.settle(state)
        place = len(self.lines)
        self.indent += ends
        self.line("try:")
        self.indent += 1
        falls = self.run_part(pc, body, state)
        self.indent -= 1
        if catches:
            falls = self.run_handler(pc, handler, name, state) or falls
        else:
            self.line("finally: pass")
        if ends:
            self.indent -= 1
            self.lines.insert(place, (self.indent, "try:", (pc, 0)))
            self.pc, self.owed = final[0], 0
            self.line("except FAILURES as error: n += owed(error); raise")  # The end may replace the error.
            self.line("finally:")
            self.indent += 1
            self.line("room = pay(n + 1); n = -1")
            falls = self.run_part(pc, final, state, final=True) and falls
            self.indent -= 1
        return falls

    def run_handler(self, pc, handler, name, state):
        runs = handler[0] < handler[1]
        self.pc, self.owed = handler[0] if runs else pc, 0
        self.line("except FAILURES as error:")
        self.indent += 1
        message = Variable(name, handler, f"d{pc}m")
        self.kinds.setdefault(handler, "str")
        self.line(f"{message.local}, m = caught(error)")
        if self.loop:
            self.line(f"x{self.loop.start} = -1")  # The error replaces an exit from the loop that was on its way.
        # The error may be the lack of instructions, and then the handler has none either.
        self.line("room = pay(n + m + 1); n = -1" if runs else "n += m; room = -1")
        falls = self.run_part(pc, handler, state, {name: message})
        self.indent -= 1
        return falls

    def run_part(self, pc, place, state, names=(), final=False):
        """Translate a part of a try statement in a scope of its own and return whether its end can be reached."""
        region, inside = self.region, state.copy()
        inside.stack, inside.iterators = [], []
        inside.scopes.append(dict(names))
        self.part = self.region = Part(*place, final, pc + 1, state, self.part)
        size = len(self.lines)
        falls = self.sequence(*place, inside)
        self.part, self.region = self.part.parent, region
        if falls:
            self.flush(inside)
        if len(self.lines) == size:
            self.line("pass")
        return falls

    def escape(self, state, kind, level=0):
        """Translate a break or continue of a loop around the try statement."""
        part, count = self.part, state.pending
        while part:
            if part.final:
                raise Refused("saída de finally")
            pc, state = part.after, part.state.copy()
            while pc < len(self.code) and self.code[pc][0] == "LOOP_DISPATCH":
                count += 1
                if not level:
                    state.pending = count
                    self.op_UNWIND(state, self.code[pc][3])
                    self.go(self.code[pc][1 if kind == "break" else 2], state)
                    return
                level, pc = level - 1, pc + 1
            part = part.parent
        # The loop is in the code that has the statement around this one.
        state.pending = count
        self.charge(state)
        self.line(f'return "{kind}", {level}, 0')

    def go(self, target, state):
        """Leave the loops between a try statement and the one that ends or starts another iteration."""
        loop = self.loop
        while loop and target not in (loop.start, loop.end):
            loop = loop.parent
        while loop is None and (self.start <= target < self.end or target >= self.size):
            op, *args = self.code[target]
            state.pending += 1
            if op == "JUMP":
                self.go(args[0], state)
                return
            if op not in ("UNWIND", "ITER_END"):
                raise Refused("saída desconhecida")
            getattr(self, "op_" + op)(state, *args)
            target += 1
        self.jump(target, state)

    def op_LOOP_DISPATCH(self, state, *_):
        """Only an exit from the try statement before it uses this instruction."""

    def run_loop(self, start, state):
        """Translate a loop and return the state after it, or None if nothing goes there."""
        end = self.ends[start]
        if end > (self.region.end if self.region else self.end):
            raise Refused("laços cruzados")
        self.pc = start
        self.settle(state)
        loop, region = Loop(start, end, state.copy(), self.loop), self.region
        self.loop = self.region = loop
        outside, self.lines = self.lines, []
        inside, iterates = state.copy(), self.code[start][0] == "ITER_NEXT"
        self.indent += 1
        self.line("if n > room: room = pay(n); n = 0")
        first = start
        if iterates:
            name, pairs = inside.iterators[-1]
            item, inside.pending, first = Value(self.name(), None if pairs else self.kinds.get(("items", name))), 1, start + 1
            inside.stack.append(item)
        if self.sequence(first, None, inside):
            raise Refused("laço sem volta")
        self.indent -= 1
        body, self.lines, self.loop, self.region, self.pc = self.lines, outside, loop.parent, region, start
        if loop.exits:
            self.line(f"x{start} = -1")
        if iterates:
            self.line(f"for {item.text}, {name}v in {name}.pairs:" if pairs else f"for {item.text} in {name}:")
        else:
            self.line("while True:")
        self.lines += body
        if iterates:
            self.line("else: n += 1")
        for target in sorted(loop.exits):
            self.line(f"if x{start} == {target}:")
            self.indent += 1
            self.jump(target, self.state_at(target))
            self.indent -= 1
        return loop.state if loop.left or iterates else None

    def state_at(self, target):
        loop = self.loop
        while target not in (loop.start, loop.end):
            loop = loop.parent
        return loop.state.copy()

    def branch(self, pc, target, stop, state):
        """Translate both sides of a branch and return where they meet, or None if they do not."""
        condition = state.stack.pop()
        if condition.constant:
            if condition.kind != "bool":
                raise Refused("condição inválida")
            return pc + 1 if condition.text == "True" else self.follow(target, state)
        if condition.kind != "bool":
            condition = self.atom(condition)
            self.line(f"if type({condition.text}) is not bool: boolean({condition.text})")
        if target != stop and self.is_exit(target):
            self.line(f"if not {condition.text}:")
            self.indent += 1
            self.jump(target, state.copy())
            self.indent -= 1
            return pc + 1
        join = self.join_of(pc)
        sides = []
        for first in (pc + 1, target):
            side, outside = state.copy(), self.lines
            self.lines = []
            self.indent += 1
            falls = first == join or self.sequence(first, join, side)
            sides.append((side, falls, self.lines))
            self.indent -= 1
            self.lines = outside
        self.pc = pc
        (yes, yes_falls, yes_lines), (no, no_falls, no_lines) = sides
        if yes_falls and no_falls:
            self.merge(yes, yes_lines, no, no_lines)
        if yes_lines:
            self.line(f"if {condition.text}:")
            self.lines += yes_lines
            if no_lines and yes_falls:
                self.line("else:")
                self.lines += no_lines
            else:
                self.lines += [(indent - 1, text, at) for indent, text, at in no_lines]
        elif no_lines:
            self.line(f"if not {condition.text}:")
            self.lines += no_lines
        if not yes_falls and not no_falls:
            return None
        after = yes if yes_falls else no
        state.stack[:], state.scopes[:], state.iterators[:], state.pending = after.stack, after.scopes, after.iterators, after.pending
        return join

    def follow(self, target, state):
        if self.is_exit(target):
            self.jump(target, state)
            return None
        return target

    def merge(self, yes, yes_lines, no, no_lines):
        """Make both sides of a branch end with the same state."""
        if len(yes.stack) != len(no.stack) or [*map(set, yes.scopes)] != [*map(set, no.scopes)] or yes.iterators != no.iterators:
            raise Refused("lados diferentes")
        for first, second in zip(yes.scopes, no.scopes):
            if any(first[name].key != second[name].key for name in first):
                raise Refused("variável em dois lados")
        for i, (first, second) in enumerate(zip(yes.stack, no.stack)):
            if first.text != second.text:
                name = self.name("j")
                yes_lines.append((self.indent + 1, f"{name} = {first.text}", (self.pc, 0)))
                no_lines.append((self.indent + 1, f"{name} = {second.text}", (self.pc, 0)))
                yes.stack[i] = Value(name, first.kind if first.kind == second.kind else None)
        least = min(yes.pending, no.pending)
        for side, lines in ((yes, yes_lines), (no, no_lines)):
            if side.pending > least:
                lines.append((self.indent + 1, f"n += {side.pending - least}", (self.pc, 0)))
        yes.pending = least

    # Variables

    def find(self, state, name):
        for scope in range(len(state.scopes) - 1, -1, -1):
            if name in state.scopes[scope]:
                return state.scopes[scope][name]
            if scope < len(self.scopes) and name in self.scopes[scope].values:
                return self.outer_variable(scope, name)
        return None

    def outer_variable(self, scope, name):
        key = scope, name
        if key not in self.outer:
            env = self.scopes[scope]
            kept = self.opaque and env is self.globals and name not in env.constants
            self.kinds.setdefault(key, None if kept else KINDS.get(type(env.values[name])))
            annotation = f"T[{scope}][{self.constant(name)}]" if env.types.get(name) else None
            self.outer[key] = Variable(name, key, f"v{len(self.outer)}", annotation, scope, kept)
        return self.outer[key]

    def op_LOAD(self, state, name, *_):
        variable = self.find(state, name)
        if variable is None:
            raise Refused("variável desconhecida")
        if variable.kept:
            state.stack.append(self.temp(f"E[{variable.scope}][{self.constant(name)}]"))
        else:
            state.stack.append(Value(variable.local, self.kinds.get(variable.key), (variable.local,)))

    def assign(self, state, variable, value):
        """Store a value, whose generic types a declaration may complete."""
        if variable.kept:
            value = self.atom(value)
            self.learn(value, variable.annotation)
            self.line(f"E[{variable.scope}][{self.constant(variable.name)}] = {value.text}")
            return
        for i, waiting in enumerate(state.stack):
            if variable.local in waiting.uses:
                state.stack[i] = self.temp(waiting.text, waiting.kind)
        known = self.kinds.setdefault(variable.key, value.kind)
        if known != value.kind and known is not None:
            self.kinds[variable.key], self.changed = None, True
        self.line(f"{variable.local} = {value.text}")
        self.learn(Value(variable.local, value.kind), variable.annotation)

    def learn(self, value, annotation):
        if annotation and value.kind is None:
            self.line(f"if type({value.text}) is Record and {value.text}.bindings: learn('', {value.text}, {annotation})")

    def op_STORE(self, state, name, *_):
        variable = self.find(state, name)
        if variable is None:
            raise Refused("variável desconhecida")
        if variable.constant or variable.scope is not None and name in self.scopes[variable.scope].constants:
            raise Refused("constante")
        variable.stored = True
        self.assign(state, variable, state.stack.pop())

    def op_DECLARE(self, state, name, annotation=None, *_):
        place = len(state.scopes) - 1
        fixed = len(self.loop.state.scopes) if self.loop else 0  # Another iteration would declare it again.
        if place < fixed or name in state.scopes[place] or place < len(self.scopes) and name in self.scopes[place].values:
            raise Refused("declaração repetida")
        variable = Variable(name, self.pc, f"d{self.pc}", f"substitute({self.constant(annotation)}, B)" if annotation else None)
        self.assign(state, variable, state.stack.pop())
        state.scopes[place][name] = variable

    def op_CONST(self, state, name, *rest):
        self.op_DECLARE(state, name, *rest)
        state.scopes[-1][name].constant = True

    def op_ENTER(self, state):
        state.scopes.append({})

    def op_LEAVE(self, state):
        self.op_UNWIND(state, 1)

    def op_UNWIND(self, state, count):
        if count > len(state.scopes):
            raise Refused("escopo inválido")
        if count:
            del state.scopes[-count:]
