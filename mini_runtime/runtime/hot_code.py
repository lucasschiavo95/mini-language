"""Find the loops and functions that run the most, and run their translation in the place of the interpreter."""
from mini_runtime.runtime.builtin_runtime import builtin_call
from mini_runtime.runtime.collections_ops import COLLECTION_OPS, Pairs, iterate
from mini_runtime.runtime.display import text_of
from mini_runtime.runtime.environment import boolean, learn_type
from mini_runtime.runtime.errors import FAILURES, explained
from mini_runtime.runtime.limits import UNLIMITED
from mini_runtime.runtime.mutations import SCALARS
from mini_runtime.runtime.operations import direct, execute_operator
from mini_runtime.runtime.translated_operations import KINDS, Refused
from mini_runtime.runtime.translator import Translator
from mini_runtime.runtime.vm_calls import closure
from mini_runtime.semantics.typesystem import PRIMITIVES, Record, Variant, substitute

HOT = 200  # Iterations or calls before a translation, which costs about as much as this many of them.
MAX_VERSIONS = 4  # Translations of the same code for variables of other types.
TYPES = {name: kind for kind, name in KINDS.items()}


class Unit:
    """A translated function, with the position of the instruction of each line."""

    def __init__(self, function, code, places, needed, waiting):
        self.run, self.places = function, places
        self.code = code
        self.needed = [(scope, name, TYPES.get(kind)) for scope, name, kind in needed]
        self.waiting = waiting  # The types of what is on the stack.

    def fits(self, values, stack=()):
        """Tell whether the variables have the types that the translation expects."""
        for scope, name, kind in self.needed:
            if name not in values[scope] or kind and type(values[scope][name]) is not kind:
                return False
        return [*map(type, stack)] == self.waiting

    def place(self, error):
        """Return the position of the instruction that failed and how many were not charged yet."""
        trace = error.__traceback__
        while trace and trace.tb_frame.f_code is not self.run.__code__:
            trace = trace.tb_next
        if trace is None:
            return self.places[0]  # There was no room for the call.
        while trace.tb_next and trace.tb_next.tb_frame is trace.tb_frame:
            trace = trace.tb_next
        position, owed = self.places[trace.tb_lineno - 1]
        return position, 0 if getattr(error, "charged", False) else owed

    def explained(self, error, budget):
        """Charge the instructions that ran before an error and return it with the place where it happened."""
        position, owed = self.place(error)
        budget.add(owed)
        return explained(error, self.code, position)


class Entry:
    """What a call of a translated function needs, when the type checker already proved its arguments."""

    def __init__(self, function, globals_):
        self.function = function  # It stays here so that no other one receives its id.
        self.key, self.names = id(function.code), [name for name, _ in function.params]
        self.types = [globals_.types, dict(function.params)]
        self.records = [item for item in function.params if item[1] not in PRIMITIVES]
        self.result = PRIMITIVES.get(function.result_type)


def refuse():
    raise ValueError("? exige Result ou Option")


class HotCode:
    def __init__(self, calls, budget, globals_, context, cancel_event):
        self.calls, self.budget, self.globals = calls, budget, globals_
        self.counts, self.units, self.entries = {}, {}, {}
        self.kept = []  # The codes of the translations, so that no other one receives their id.
        limits = budget.limits
        most_steps = budget.max_steps or UNLIMITED
        safe_int, max_text, check_value = budget.safe_int, limits.max_string_length, budget.check_value

        def operate(op, left, right):
            stack = [left, right]
            result = direct(op, stack, safe_int, max_text)
            if result is None:
                budget.before_operator(op, stack)
                execute_operator(op, stack)
                result = stack[-1]
                check_value(result)
            return result

        def alone(op, value):
            stack = [value]
            execute_operator(op, stack)
            check_value(stack[-1])
            return stack[-1]

        def join(left, right):
            return left + right if len(left) + len(right) <= max_text else operate("ADD", left, right)

        def written(value):
            """Return the text of a value in the middle of another one."""
            if type(value) is str and len(value) <= max_text:
                return value
            return builtin_call("unwrap", [builtin_call("to_string", [value], context)], context)

        def pay(steps):
            total = budget.steps + steps
            if budget.local and cancel_event is None and total <= most_steps:
                budget.steps = total
                return most_steps - total
            return budget.pay(steps, cancel_event)

        # The names that a translation uses.
        self.names = {
            **COLLECTION_OPS, "operate": operate, "alone": alone, "join": join, "check": check_value, "boolean": boolean,
            "learn": learn_type, "substitute": substitute, "Record": Record, "Variant": Variant, "refuse": refuse, "iterate": iterate,
            "SCALARS": SCALARS, "SIZED": frozenset((list, dict, str)), "builtin": builtin_call, "context": context, "closure": closure, "text_of": text_of,
            "invoke": calls.invoke, "function": calls.run_function, "functions": calls.functions, "record": calls.create_record,
            "value": calls.call_value, "named": calls.function_value, "held": calls.call_held,
            "written": written, "pay": pay, "add": budget.add,
        }

    def is_hot(self, key):
        """Count one more iteration or call."""
        count = self.counts[key] = self.counts.get(key, 0) + 1
        return count >= HOT

    def loop(self, code, start, env, stack, iterators):
        """Return the translation of the loop that starts at a position with the values and types of its scopes, or None."""
        key = id(code), start
        units = self.units.get(key, ())
        if units is None or not units and not self.is_hot(key):
            return None
        scopes = [env]
        while scopes[-1].parent is not None:
            scopes.append(scopes[-1].parent)
        return self.choose(key, units, code, scopes[::-1], start, stack, iterators)

    def function(self, code, env):
        """Return the translation of a whole function with the values and types of its scopes, or None."""
        key = id(code)
        units = self.units.get(key, ())
        if units is None or not units and not self.is_hot(key):
            return None
        return self.choose(key, units, code, (self.globals, env))

    def ready(self, function, arguments, depth):
        """Return the translation of a function for these arguments, with its scopes, or None if the usual way has to find it."""
        entry = self.entries.get(id(function))
        if entry is None:
            if not self.units.get(id(function.code)) or function.type_params:
                return None
            entry = self.entries[id(function)] = Entry(function, self.globals)
        values = dict(zip(entry.names, arguments))
        for name, annotation in entry.records:
            if type(values[name]) is Record:
                learn_type(name, values[name], annotation)
        scopes = [self.globals.values, values]
        for unit in self.units[entry.key] or ():
            if unit.fits(scopes) and depth <= self.budget.limits.max_depth:
                return unit, scopes, entry
        return None

    def choose(self, key, units, code, scopes, start=None, stack=(), iterators=()):
        """Return the translation for the types that the variables have now."""
        values = [scope.values for scope in scopes]
        for unit in units:
            if unit.fits(values, stack):
                return unit, values, [scope.types for scope in scopes]
        try:
            if len(units) == MAX_VERSIONS:
                raise Refused("tipos demais")
            unit = self.translate(code, start, scopes, stack, iterators)
        except (Refused, SyntaxError, RecursionError, MemoryError):
            self.units[key] = None
            return None
        self.units[key] = [*units, unit]
        return unit, values, [scope.types for scope in scopes]

    def translate(self, code, start, scopes, stack, iterators):
        # A loop goes to the last jump to its start.
        end = len(code) if start is None else 1 + max(at for at, (op, *args) in enumerate(code) if op == "JUMP" and args[0] == start)
        calls, limits = self.calls, self.budget.limits
        declared = {**dict.fromkeys(calls.structures, "structure"), **dict.fromkeys(calls.externals, "external"), **dict.fromkeys(calls.functions, "function")}
        translator = Translator(code, start or 0, end, scopes, self.globals, declared, self.budget.accepts, self.budget.safe_int, limits.max_collection_items,
                                [KINDS.get(type(value)) for value in stack], [type(iterator) is Pairs for iterator in iterators])
        source, places, needed = translator.source()
        whole = translator.code

        def owed(error):
            count = unit.place(error)[1]
            error.charged = True
            return count

        def caught(error):
            """Return the text that catch receives and how many instructions were not charged yet."""
            position, count = unit.place(error)
            failure = explained(error, whole, position)
            return failure.reported if failure.reported is not None else str(failure), count

        names = {**self.names, "FAILURES": FAILURES, "caught": caught, "owed": owed, "token": whole.locations.__getitem__, **dict(translator.constants.values())}
        exec(compile(source, "<mini>", "exec"), names)
        unit = Unit(names["unit"], whole, places, needed, [*map(type, stack)])
        self.kept.append(code)
        return unit
