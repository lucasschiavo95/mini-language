"""The Python source of each operation of a translated code, with the common case written in place and the others in a helper."""
from mini_runtime.bytecode.verifier import stack_effect
from mini_runtime.runtime.builtin_runtime import direct_handler
from mini_runtime.runtime.numeric import INT_MAX
from mini_runtime.runtime.operations import ARITHMETIC, BITS, COMPARISONS
from mini_runtime.semantics.builtin_catalog import BUILTINS, COMPARE, FORMAT, FUNCTIONAL, JSON_VALUE, TASK_ACTIONS, TASK_STARTERS
from mini_runtime.semantics.type_algebra import tuple_name

KINDS = {int: "int", float: "float", bool: "bool", str: "str", list: "list", dict: "dict"}
SYMBOLS = {"ADD": "+", "SUB": "-", "MUL": "*", "DIV": "/", "MOD": "%", "IDIV": "//", "BAND": "&", "BOR": "|", "BXOR": "^", "SHR": ">>",
           "EQ": "==", "NE": "!=", "LT": "<", "LE": "<=", "GT": ">", "GE": ">="}
# The type of the result of built-ins that always give the same one.
RESULTS = {**dict.fromkeys(("len", "floor", "ceil", "char_code", "random_int"), "int"), **dict.fromkeys(("sqrt", "as_float", "random_float"), "float"),
           **dict.fromkeys(("upper", "lower", "trim", "replace", "join_text"), "str"), "range": "list",
           **dict.fromkeys(("starts_with", "ends_with", "is_ok", "is_some", "file_exists"), "bool")}
# These may run functions of the program or need everything that it stored.
OPAQUE_BUILTINS = {*FUNCTIONAL, *TASK_ACTIONS, *TASK_STARTERS}
CONTAINERS = {"APPEND", "PUT"}  # The collection stays on the stack.


def is_builtin(name):
    return name in BUILTINS or name in (FORMAT, COMPARE, JSON_VALUE)


class Refused(Exception):
    """Only the interpreter can run this code."""


class Value:
    """An entry of the stack: a name, a constant or an operation that has no effects and cannot fail."""
    __slots__ = ("text", "kind", "uses", "atom", "constant")

    def __init__(self, text, kind=None, uses=(), atom=True, constant=False):
        self.text, self.kind, self.uses, self.atom, self.constant = text, kind, frozenset(uses), atom, constant


class Operations:
    """The part of the translator that knows what each instruction does with its values."""

    def op_PUSH(self, state, value):
        if not self.accepts(value):
            raise Refused("constante acima do limite")
        state.stack.append(Value(self.constant(value), KINDS.get(type(value)), constant=True))

    def op_POP(self, state):
        state.stack.pop()

    def op_PRINT(self, state):
        value = self.atom(state.stack.pop())
        self.line(f"print({value.text if value.kind in ('str', 'int', 'float') else f'text_of({value.text})'})")

    def operator(self, state, op):
        if op in ("NEG", "NOT", "CHECK_BOOL"):
            self.unary(state, op)
            return
        right, left = state.stack.pop(), state.stack.pop()
        if op == "IN" or left.constant and right.constant:
            state.stack.append(self.general(op, left, right))
            return
        kinds = left.kind, right.kind
        if None in kinds:
            state.stack.append(self.guarded(op, left, right))
        elif kinds[0] == kinds[1] and self.is_direct(op, kinds[0]):
            state.stack.append(self.direct(op, left, right, kinds[0]))
        else:
            state.stack.append(self.general(op, left, right))

    def is_direct(self, op, kind):
        if kind in ("int", "float"):
            return op in COMPARISONS or op in ARITHMETIC and (op != "IDIV" or kind == "int") or kind == "int" and op in BITS and op != "SHL"
        return kind == "str" and (op in COMPARISONS or op == "ADD") or kind == "bool" and op in ("EQ", "NE")

    def direct(self, op, left, right, kind):
        """Translate an operation between two values of the same basic type."""
        uses, text = left.uses | right.uses, f"({left.text} {SYMBOLS[op]} {right.text})"
        if op in COMPARISONS:
            return Value(text, "bool", uses, atom=False)
        if kind == "str":
            return self.temp(f"join({left.text}, {right.text})", "str")
        if kind == "int":
            if op in ("BAND", "BOR", "BXOR") and self.limit == INT_MAX:
                return Value(text, "int", uses, atom=False)
            positive = right.constant and not right.text.startswith("(") and right.text != "0"
            if op in ("MOD", "IDIV") and positive or op == "SHR" and right.constant and right.text.isdigit() and int(right.text) <= 63:
                return Value(text, "int", uses, atom=False)
            if op in ("ADD", "SUB", "MUL"):
                result = self.temp(text, "int")
                self.line(f"if not -{self.limit} <= {result.text} <= {self.limit}: check({result.text})")
                return result
        elif op in ("ADD", "SUB", "MUL"):
            result = self.temp(text, "float")
            self.line(f"if {result.text} - {result.text} != 0.0: check({result.text})")
            return result
        if op in ("DIV", "MOD", "IDIV"):
            left, right = self.atom(left), self.atom(right)
            quick = f"float({left.text}) / float({right.text})" if op == "DIV" else text
            result = self.temp(f'{quick} if {right.text} else operate("{op}", {left.text}, {right.text})', "float" if op == "DIV" else kind)
            if op != "MOD":
                test = f"{result.text} - {result.text} != 0.0" if op == "DIV" else f"{result.text} > {self.limit}"
                self.line(f"if {test}: check({result.text})")
            return result
        return self.general(op, left, right, kind)

    def guarded(self, op, left, right):
        """Translate an operation whose types only appear while it runs."""
        left, right = self.atom(left), self.atom(right)
        kind = left.kind or right.kind or "int"
        if not self.is_direct(op, kind):
            return self.general(op, left, right)
        tests = [f"type({value.text}) is {kind}" for value in (left, right) if value.kind is None]
        name = self.name()
        # Both sides must have the same type, so one that is known gives the type of the result.
        known = "bool" if op in COMPARISONS else "float" if op == "DIV" else left.kind or right.kind
        self.line(f"if {' and '.join(tests)}:")
        self.indent += 1
        self.line(f"{name} = {self.direct(op, left, right, kind).text}")
        self.indent -= 1
        self.line("else:")
        self.indent += 1
        self.line(f"{name} = {self.general(op, left, right).text}")
        self.indent -= 1
        return Value(name, known)

    def general(self, op, left, right, kind=None):
        kind = kind or ("bool" if op in COMPARISONS or op == "IN" else None)
        return self.temp(f'operate("{op}", {left.text}, {right.text})', kind)

    def unary(self, state, op):
        value = state.stack.pop()
        if value.kind == "bool" and op != "NEG":
            state.stack.append(value if op == "CHECK_BOOL" else Value(f"(not {value.text})", "bool", value.uses, atom=False))
            return
        value = self.atom(value)
        kind = value.kind if op == "NEG" else "bool"
        state.stack.append(self.temp(f'alone("{op}", {value.text})', kind))

    # Collections

    def collection(self, state, op, args):
        need, change = stack_effect(op, args)
        values = [self.atom(value) for value in state.stack[len(state.stack) - need:]] if need else []
        if need:
            del state.stack[-need:]
        shortcut = getattr(self, "quick_" + op, None)
        if op in CONTAINERS:
            state.stack.append(values[0])
        results = need + change - (op in CONTAINERS)
        names = [Value(self.name(), {"LIST": "list", "DICT": "dict", "IS_VARIANT": "bool"}.get(op)) for _ in range(results)]
        if op == "LIST" and not args[0] or op == "DICT" and not args[0]:
            self.line(f"{names[0].text} = {'[]' if op == 'LIST' else '{}'}")
        elif op == "LIST" and args[0] <= self.max_items:
            self.line(f"{names[0].text} = [{', '.join(value.text for value in values)}]")
        else:
            otherwise = "" if shortcut is None else shortcut(names, args, *values)
            if otherwise:
                self.line("else:")
                self.indent += 1
            texts = ", ".join(value.text for value in values)
            self.line(f"q = [{texts}]")
            self.line(f"{op}({self.constant(tuple(args))}, q, (), {self.constant(self.max_items)})")
            if names:
                self.line(f"{', '.join(value.text for value in names)}, = q")
            if otherwise:
                self.indent -= 1
        state.stack += names

    def quick_INDEX(self, names, args, container, position):
        cases = []
        if container.kind in (None, "list") and position.kind in (None, "int"):
            cases.append(self.both((container, "list"), (position, "int")))
        if container.kind in (None, "dict") and position.kind in (None, "str"):
            cases.append(self.both((container, "dict"), (position, "str"), f"{position.text} in {container.text}"))
        return self.cases([(test, f"{names[0].text} = {container.text}[{position.text}]") for test in cases])

    def quick_SET_INDEX(self, names, args, container, position, value):
        cases, scalar = [], self.scalar(value)
        store = f"{container.text}[{position.text}] = {value.text}"
        if container.kind in (None, "list") and position.kind in (None, "int"):
            cases.append((self.both((container, "list"), (position, "int"), scalar), store))
        if container.kind in (None, "dict") and position.kind in (None, "str"):
            room = f"({position.text} in {container.text} or len({container.text}) < {self.constant(self.max_items)})"
            cases.append((self.both((container, "dict"), (position, "str"), scalar, room), store))
        return self.cases(cases)

    def quick_APPEND(self, names, args, container, value):
        return self.append_case(container, value)

    def append_case(self, container, value):
        room = f"len({container.text}) < {self.constant(self.max_items)}"
        return self.cases([(self.both((container, "list"), self.scalar(value), room), f"{container.text}.append({value.text})")])

    def quick_FIELD(self, names, args, record):
        name = self.constant(args[0])
        return self.cases([(f"type({record.text}) is Record and {name} in {record.text}.values", f"{names[0].text} = {record.text}.values[{name}]")])

    def quick_SET_FIELD(self, names, args, record, value):
        name = self.constant(args[0])
        test = self.both(f"type({record.text}) is Record and {name} in {record.text}.values", self.scalar(value))
        return self.cases([(test, f"{record.text}.values[{name}] = {value.text}")])

    def quick_IS_VARIANT(self, names, args, value):
        return self.cases([(f"type({value.text}) is Record and {value.text}.variant is not None",
                            f"{names[0].text} = {value.text}.variant == {self.constant(args[0])}")])

    def scalar(self, value):
        """Return a test of a basic value, which cannot make a cycle."""
        return "" if value.kind in ("int", "float", "bool", "str") else f"type({value.text}) in SCALARS"

    def both(self, *tests):
        """Join tests, where a value with a type needs none if the type is known."""
        texts = [test if type(test) is str else "" if test[0].kind == test[1] else f"type({test[0].text}) is {test[1]}" for test in tests]
        return " and ".join(filter(None, texts)) or "True"

    def cases(self, cases):
        """Write the common cases and tell whether there is any."""
        for i, (test, text) in enumerate(cases):
            self.line(f"{'el' if i else ''}if {test}:")
            self.indent += 1
            self.line(text)
            self.indent -= 1
        return bool(cases)

    # Iterators

    def op_ITER_INIT(self, state):
        value, name = state.stack.pop(), f"i{self.pc}n"
        # The numbers of a range are integers.
        self.kinds["items", name] = "int" if value.text in self.ranges else None
        self.line(f"{name} = {'iter' if value.text in self.ranges else 'iterate'}({value.text})")
        state.iterators.append((name, False))

    def op_ITER_PAIRS(self, state):
        name = f"i{self.pc}n"
        self.line(f"{name} = iterate({state.stack.pop().text}, True)")
        state.iterators.append((name, True))

    def op_ITER_VALUE(self, state):
        name, pairs = state.iterators[-1]
        if not pairs:
            raise Refused("iterador sem par")
        state.stack.append(Value(f"{name}v"))

    def op_ITER_END(self, state):
        if not state.iterators:
            raise Refused("iterador ausente")
        state.iterators.pop()

    # Calls

    def take(self, state, count):
        values = [self.atom(value) for value in state.stack[len(state.stack) - count:]] if count else []
        if count:
            del state.stack[-count:]
        return values, f"[{', '.join(value.text for value in values)}]"

    def is_exchange(self, name, count):
        """Tell whether a tuple is taken apart just after it is made, as in (a, b) = (b, a)."""
        after = self.pc + 1
        return name == tuple_name(count) and self.code[after:after + 1] == [("UNPACK", count, name)] and after not in self.targets

    def called(self, state, text, kind=None):
        """Call something that may charge instructions of its own, so that the next iteration asks how many are left."""
        # The call must know how many instructions already ran.
        self.charge(state)
        state.stack.append(self.temp(text, kind))
        self.line("room = -1")

    def op_CALL(self, state, name, count):
        if self.is_exchange(name, count):
            state.stack[-count:] = reversed([self.atom(value) for value in state.stack[-count:]])
            self.skip = True
            return
        values, texts = self.take(state, count)
        token, shown = f"token({self.pc})", self.constant(name)
        if name in self.declared or not is_builtin(name) or name in OPAQUE_BUILTINS:
            kind = self.declared.get(name)
            if kind == "structure":
                state.stack.append(self.temp(f"record({shown}, {texts})"))
                return
            call = f"function(functions[{shown}], {shown}, {texts}, depth)" if kind == "function" else f"invoke({shown}, {texts}, None, depth, {token})"
            self.called(state, call)
            return
        if name == "append" and count == 2:
            self.append_case(*values)
            self.line(f"else: invoke({shown}, {texts}, None, depth, {token})")
            state.stack.append(Value("True", "bool", constant=True))
            return
        if name in ("insert", "add", "copy", "zip"):
            state.stack.append(self.temp(f"invoke({shown}, {texts}, None, depth, {token})"))
            return
        if name == "len" and count == 1:
            state.stack.append(self.length(values[0], texts))
            return
        if name == "to_string" and self.pc + 1 not in self.targets and self.code[self.pc + 1:self.pc + 2] == [("CALL", "unwrap", 1)]:
            # A value in the middle of a text. Only unwrap can fail.
            self.skip, self.pc, self.owed = True, self.pc + 1, self.owed + 1
            text = f"str({values[0].text})" if values[0].kind == "int" and self.accepts("0" * 20) else f"written({values[0].text})"
            state.stack.append(self.temp(text, "str"))
            return
        direct = direct_handler(name, count)
        call = f"builtin({shown}, {texts}, context)" if direct is None else f"{self.constant(direct)}({shown}, {texts}, context)"
        shortcut = self.variant_case(name, count, values, call)
        if shortcut:
            result = self.temp(shortcut, RESULTS.get(name))
            if name in ("unwrap", "value_or"):
                self.line(f"if type({result.text}) is not int or not -{self.limit} <= {result.text} <= {self.limit}: check({result.text})")
            state.stack.append(result)
            return
        result = self.temp(call, RESULTS.get(name))
        if result.kind not in ("bool", "float"):
            self.line(f"check({result.text})")
        if name == "range":
            self.ranges.add(result.text)
        if name.startswith("regex"):
            self.line("room = -1")
        state.stack.append(result)

    def variant_case(self, name, count, values, call):
        """Return an expression that makes or reads an Option or Result without the call that does the same."""
        if (name, count) in (("Some", 1), ("Ok", 1), ("Err", 1)):
            return f'Variant("{name}", {values[0].text})'
        if (name, count) == ("get", 2) and values[1].kind in (None, "str"):
            values_, key = values
            test = self.both((values_, "dict"), (key, "str"))
            found = f'Variant("Some", {values_.text}[{key.text}]) if {key.text} in {values_.text} else Variant("Nothing", None)'
            return f"({found}) if {test} else {call}"
        if (name, count) in (("unwrap", 1), ("value_or", 2)):
            given = values[0].text
            return f'{given}.value if type({given}) is Variant and ({given}.tag == "Some" or {given}.tag == "Ok") else {call}'
        if (name, count) in (("is_some", 1), ("is_ok", 1)):
            given = values[0].text
            return f'True if type({given}) is Variant and {given}.tag == "{"Some" if name == "is_some" else "Ok"}" else {call}'
        return None

    def length(self, value, texts):
        result = Value(self.name(), "int")
        test = "True" if value.kind in ("list", "str", "dict") else f"type({value.text}) in SIZED"
        self.line(f"{result.text} = len({value.text}) if {test} else builtin('len', {texts}, context)")
        self.line(f"if {result.text} > {self.limit}: check({result.text})")
        return result

    def op_CALL_NAMED(self, state, name, count, labels):
        _, texts = self.take(state, count)
        self.called(state, f"invoke({self.constant(name)}, {texts}, {self.constant(labels)}, depth, token({self.pc}))")

    def op_CALL_VARIABLE(self, state, variable, name, count):
        _, texts = self.take(state, count)
        found = self.find(state, variable)
        held = "None" if found is None else f"E[{found.scope}][{self.constant(variable)}]" if found.kept else found.local
        self.called(state, f"held({held}, {found is not None}, {self.constant(variable)}, {self.constant(name)}, {texts}, depth, token({self.pc}))")

    def op_CALL_VALUE(self, state, count):
        _, texts = self.take(state, count)
        self.called(state, f"value({self.atom(state.stack.pop()).text}, {texts}, depth)")

    def op_FUNCTION(self, state, name):
        state.stack.append(self.temp(f"named({self.constant(name)})"))

    def op_LAMBDA(self, state, code, count):
        _, texts = self.take(state, count)
        state.stack.append(self.temp(f"closure({self.constant(code)}, {texts}, B)"))
