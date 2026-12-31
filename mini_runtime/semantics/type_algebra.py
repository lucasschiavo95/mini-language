"""Type names, runtime values and the rules that relate them."""
import json
import re
from copy import deepcopy
from dataclasses import dataclass, field
from functools import cached_property, lru_cache

from mini_runtime.runtime.display import separated, shown
from mini_runtime.runtime.equality import same
from mini_runtime.runtime.frozen import Frozen, thaw
from mini_runtime.runtime.keys import key_kind
from mini_runtime.runtime.sets import Set
from mini_runtime.runtime.tasks import Task

# How many types each generic type takes.
TYPE_ARITIES = {"list": 1, "dict": 2, "set": 1, "Option": 1, "Result": 2, "Task": 1, "Frozen": 1}
RESERVED_TYPES = {"int", "float", "bool", "string", "json", "any", *TYPE_ARITIES}

# A tuple is a value of a structure that the language declares for each size, with a type parameter for each place.
# (int, string) is how the type of the structure (2) is written, and its fields have the positions as names.
MAX_TUPLE = 8

PRIMITIVES = {"int": int, "float": float, "bool": bool, "string": str}
KEY_TYPES = ("int", "bool", "string")  # What the keys of a dictionary and the values of a set can be, besides tuples of them.
PRIMITIVE_NAMES = {kind: name for name, kind in PRIMITIVES.items()}


@dataclass(frozen=True, repr=False)
class Record:
    type_name: str
    values: dict
    field_types: dict | None = None
    variant: str | None = None  # Only the values of an enum have one.
    bindings: dict | None = field(default=None, compare=False)  # The type parameters, with "?" for unknown ones.

    @property
    def kind(self):
        return generic(self.type_name, *self.bindings.values()) if self.bindings else self.type_name

    def types(self, annotation=None):
        """Return the types of the fields, which an annotation can tell better than the value itself."""
        if not self.bindings:
            return self.field_types or {}
        bindings = self.bindings
        base, args = split_type(annotation) if annotation else ("", ())
        if base == self.type_name and len(args) == len(bindings):
            bindings = {name: merge_types(known, arg) or known for (name, known), arg in zip(bindings.items(), args)}
        return {name: substitute(kind, bindings) for name, kind in self.field_types.items()}

    def settle(self, annotation):
        """Learn from an annotation the types that the fields could not tell when the value was created."""
        for (name, known), arg in zip(list(self.bindings.items()), split_type(annotation)[1]):
            if "?" in known:
                self.bindings[name] = merge_types(known, arg) or known

    @cached_property
    def key_kind(self):
        """What a tuple must share with the other keys of a dictionary, or None if it cannot be a key."""
        kinds = tuple(map(key_kind, self.values.values())) if is_tuple(self.type_name) else (None,)
        return None if None in kinds else kinds

    def __hash__(self):
        return hash(tuple(self.values.values()))  # Only tuples of keys get here, and they never change.

    def shape(self):
        """Return what two equal values share besides what they hold."""
        return self.type_name, self.variant, len(self.values)

    def held(self):
        return self.values.values()

    def __eq__(self, other):
        return same(self, other) if type(other) is Record else NotImplemented

    def pieces(self):
        """Return the texts and values, with or without quotes, that make the text of this one."""
        if is_tuple(self.type_name):
            return ["(", *separated((value, True) for value in self.values.values()), ")"]
        name = self.variant or self.type_name.rpartition(".")[2]
        if self.variant and not self.values:
            return [name]
        parts = [f"{name}("]
        for key, value in self.values.items():
            parts += [f"{', ' if len(parts) > 1 else ''}{key}=", (value, False)]
        return [*parts, ")"]

    def __str__(self):
        return shown(self)

    __repr__ = __str__


@dataclass(frozen=True, repr=False)
class JsonValue:
    value: object
    depth = None  # How many lists and objects are one inside another, in the values that already had to tell it.

    def __str__(self):
        return json.dumps(self.value, ensure_ascii=False)

    __repr__ = __str__

    def __eq__(self, other):
        """Compare as Python does, but without taking true for 1 and false for 0."""
        if not isinstance(other, JsonValue) or self.value != other.value:
            return False
        pending = [(self.value, other.value)]
        while pending:
            left, right = pending.pop()
            if isinstance(left, bool) != isinstance(right, bool):
                return False
            if isinstance(left, list):
                pending.extend(zip(left, right))
            elif isinstance(left, dict):
                pending.extend((value, right[key]) for key, value in left.items())
        return True


@dataclass(unsafe_hash=True, repr=False, slots=True)  # Nothing changes one, and a frozen class takes twice as long to create.
class Variant:
    tag: str
    value: object

    def shape(self):
        return self.tag

    def held(self):
        return self.value,

    def __eq__(self, other):
        return same(self, other) if type(other) is Variant else NotImplemented

    def pieces(self):
        return ["Nothing"] if self.tag == "Nothing" else [f"{self.tag}(", (self.value, False), ")"]

    def __str__(self):
        return shown(self)

    __repr__ = __str__


@dataclass(frozen=True, eq=False, repr=False)
class FunctionValue:
    """A function with the values that it keeps, which it receives before the arguments."""
    name: str | None
    code: object
    type_name: str
    captures: tuple = ()
    bindings: dict = field(default_factory=dict)

    def __str__(self):
        return f"fn {self.name.rpartition('.')[2]}" if self.name else "fn"

    __repr__ = __str__
    __hash__ = None

    def __eq__(self, other):
        raise ValueError("funções não podem ser comparadas")

    def __deepcopy__(self, memo):
        return FunctionValue(self.name, self.code, self.type_name, deepcopy(self.captures, memo), self.bindings)


def short_type(kind):
    """Return a type without the names of the modules."""
    return re.sub(r"\w+\.", "", kind)


def generic(name, *args):
    """Write a type with its arguments. The last one of a function is its result, or an empty text without one."""
    if name == "fn":
        return f"fn({', '.join(args[:-1])})" + (f" -> {args[-1]}" if args[-1] else "")
    return f"({', '.join(args)})" if is_tuple(name) else f"{name}[{', '.join(args)}]"


def tuple_name(size):
    """Return the name of the structure that a tuple has inside."""
    return f"({size})"


def is_tuple(name):
    """Tell whether a type, with or without its arguments, is a tuple."""
    return name.startswith("(")


def is_key(kind, *others):
    """Tell whether the values of a type, or of one of the others, can be keys of a dictionary and values of a set."""
    return kind in KEY_TYPES or kind in others or is_tuple(kind) and all(is_key(arg, *others) for arg in split_type(kind)[1])


def is_ordered(kind):
    """Tell whether the values of a type can be compared with < and sorted."""
    return kind in ("int", "float", "string", "?") or is_tuple(kind) and all(map(is_ordered, split_type(kind)[1]))


def described_type(name):
    """Return the name of a structure or enum as messages show it."""
    return f"uma tupla de {name[1:-1]} valores" if is_tuple(name) else name


def unwrapping(kind):
    """Return a hint for a value used without opening the Option or Result that holds it."""
    return "; use match ou unwrap para obter o valor" if split_type(kind)[0] in ("Option", "Result") else ""


@lru_cache(maxsize=4096)
def split_type(name):
    """Return the outer type name and a tuple with its arguments, which for a function end with its result."""
    if name.startswith("fn("):
        end = closing(name, 2)
        params = split_arguments(name[3:end]) if end > 3 else ()
        return "fn", (*params, name[end + 1:].removeprefix(" -> "))
    if is_tuple(name):
        args = split_arguments(name[1:-1])
        return (tuple_name(len(args)), args) if len(args) > 1 else (name, ())
    if "[" not in name or not name.endswith("]"):
        return name, ()
    base, rest = name.split("[", 1)
    return base, split_arguments(rest[:-1])


def closing(text, start):
    """Return the position of the bracket that closes the one at a position."""
    depth = 0
    for i in range(start, len(text)):
        depth += (text[i] in "([") - (text[i] in ")]")
        if not depth:
            return i
    return len(text)


def split_arguments(text):
    parts, start, depth = [], 0, 0
    for i, char in enumerate(text):
        if char in "[(":
            depth += 1
        elif char in "])":
            depth -= 1
        elif char == "," and depth == 0:
            parts.append(text[start:i].strip())
            start = i + 1
    return (*parts, text[start:].strip())


def list_type(inner):
    return generic("list", inner)


def is_list(name):
    base, args = split_type(name)
    return base == "list" and len(args) == 1


def element_type(name):
    return split_type(name)[1][0]


def freezable(name):
    if name in ("int", "float", "bool", "string", "?"):
        return True
    base, args = split_type(name)
    return ((base == "list" and len(args) == 1 and freezable(args[0]))
            or (base == "dict" and len(args) == 2 and is_key(args[0], "?")
                and freezable(args[1])))


def frozen_element(name):
    return generic("Frozen", name) if split_type(name)[0] in ("list", "dict") else name


def collection(name):
    """Return the outer type of a collection and the types of what is read from it, still frozen if it is."""
    base, args = split_type(name)
    if base != "Frozen" or not args:
        return base, args
    base, args = split_type(args[0])
    return base, tuple(map(frozen_element, args))


def compatible(actual, expected):
    if actual == expected or actual == "?" or expected == "?":
        return True
    a, aa = split_type(actual)
    b, bb = split_type(expected)
    return a == b and bool(aa) and len(aa) == len(bb) and all(
        compatible(x, y) for x, y in zip(aa, bb)
    )


def merge_types(left, right):
    """Unify unknown components while preserving information from both types."""
    if left == "?":
        return right
    if right == "?" or left == right:
        return left
    a, aa = split_type(left)
    b, bb = split_type(right)
    if a != b or not aa or len(aa) != len(bb):
        return None
    merged = [merge_types(x, y) for x, y in zip(aa, bb)]
    return generic(a, *merged) if all(x is not None for x in merged) else None


def value_type(value):
    primitive = PRIMITIVE_NAMES.get(type(value))
    if primitive is not None:
        return primitive
    if isinstance(value, Frozen):
        return generic("Frozen", value.type_name)
    if isinstance(value, Task):
        return generic("Task", value.result_type)
    if isinstance(value, JsonValue):
        return "json"
    if isinstance(value, Record):
        return value.kind
    if isinstance(value, FunctionValue):
        return value.type_name
    if isinstance(value, Variant):
        inner = value_type(value.value) if value.tag != "Nothing" else "?"
        if value.tag in ("Some", "Nothing"):
            return generic("Option", inner)
        return generic("Result", inner, "?") if value.tag == "Ok" else generic("Result", "?", inner)
    if type(value) is list:
        return list_type(value_type(value[0]) if value else "?")
    if type(value) is dict:
        if not value:
            return generic("dict", "?", "?")
        key = next(iter(value))
        return generic("dict", value_type(key), value_type(value[key]))
    if type(value) is Set:
        return generic("set", value_type(next(iter(value))) if value else "?")
    return "?"


def all_match(values, annotation, bindings):
    primitive = PRIMITIVES.get(annotation)
    if primitive is not None:
        return {primitive}.issuperset(map(type, values))
    return all(matches(value, annotation, bindings) for value in values)


def matches(value, annotation, bindings=None):
    """Tell whether a value has a type."""
    if annotation is None or annotation == "?":
        return True
    primitive = PRIMITIVES.get(annotation)
    if primitive is not None:
        return type(value) is primitive
    bindings = bindings if bindings is not None else {}
    base, args = split_type(annotation)
    if annotation in bindings:
        return compatible(value_type(value), bindings[annotation])
    if base == "fn":
        return isinstance(value, FunctionValue) and compatible(value.type_name, substitute(annotation, bindings))
    count, test = MATCHES.get(base, (None, None))
    if count == len(args):
        return test(value, args, bindings)
    if isinstance(value, JsonValue):
        return annotation == "json"
    if isinstance(value, Record):
        return value.kind == annotation or bool(value.bindings) and record_matches(value, annotation)
    return value_type(value) == annotation


def frozen_matches(value, args, bindings):
    return isinstance(value, Frozen) and matches(thaw(value), args[0], bindings)


def task_matches(value, args, bindings):
    return isinstance(value, Task) and compatible(value.result_type, args[0])


def list_matches(value, args, bindings):
    return type(value) is list and all_match(value, args[0], bindings)


def dict_matches(value, args, bindings):
    return type(value) is dict and all_match(value, args[0], bindings) and all_match(value.values(), args[1], bindings)


def set_matches(value, args, bindings):
    return type(value) is Set and all_match(value, args[0], bindings)


def option_matches(value, args, bindings):
    return isinstance(value, Variant) and (
        value.tag == "Nothing" or value.tag == "Some" and matches(value.value, args[0], bindings))


def result_matches(value, args, bindings):
    return isinstance(value, Variant) and value.tag in ("Ok", "Err") and matches(
        value.value, args[0 if value.tag == "Ok" else 1], bindings)


# How many types each generic type has inside and how to check a value of it.
MATCHES = {"Frozen": (1, frozen_matches), "Task": (1, task_matches), "list": (1, list_matches),
           "dict": (2, dict_matches), "set": (1, set_matches),
           "Option": (1, option_matches), "Result": (2, result_matches)}


def record_matches(value, annotation):
    """Check a value of a generic type. What its type does not tell yet depends on its fields, which can be deep."""
    pending = [(value, annotation)]
    while pending:
        value, annotation = pending.pop()
        base, args = split_type(annotation)
        if isinstance(value, Record) and value.bindings:
            if not compatible(value.kind, annotation):
                return False
            if "?" in value.kind and value.kind != annotation:
                pending.extend(zip(value.values.values(), value.types(annotation).values()))
        elif type(value) is list and base == "list" and args and args[0] not in PRIMITIVES:
            pending.extend((item, args[0]) for item in value)
        elif isinstance(value, Variant) and value.tag == "Some" and base == "Option" and args:
            pending.append((value.value, args[0]))
        elif not matches(value, annotation):
            return False
    return True


def substitute(name, bindings):
    if name is None:
        return None
    if not bindings:
        return name
    if name in bindings:
        return bindings[name]
    base, args = split_type(name)
    return generic(base, *(substitute(a, bindings) for a in args)) if args else name


def type_variables(name, variables):
    """Return the type parameters that a type mentions."""
    if name in variables:
        return {name}
    return {found for arg in split_type(name)[1] for found in type_variables(arg, variables)}


def bind_type(actual, expected, variables, bindings):
    """Infer type arguments from a value type and a parameter type."""
    if actual == "?":
        return True
    if expected in variables:
        previous = bindings.get(expected)
        if previous is None or previous == "?":
            bindings[expected] = actual
            return True
        merged = merge_types(previous, actual)
        if merged is None:
            return False
        bindings[expected] = merged
        return True
    a, aa = split_type(actual)
    e, ee = split_type(expected)
    if a == e == "fn" and (not aa[-1]) != (not ee[-1]):
        return aa[-1] == "?" or ee[-1] == "?"
    if a == e and aa and len(aa) == len(ee):
        return all(bind_type(x, y, variables, bindings) for x, y in zip(aa, ee))
    return compatible(actual, expected)


def complete_bindings(variables, bindings):
    """Mark the type parameters that no argument determined as unknown."""
    for variable in variables:
        bindings.setdefault(variable, "?")
    return bindings


def check_signature(name, types, signatures):
    """Check a call against a table of fixed signatures and return its result type."""
    params, result = signatures[name]
    if len(types) != len(params) or not all(map(compatible, types, params)):
        raise ValueError(f"{name} exige ({', '.join(params)})")
    return result


def check_values(name, values, signatures):
    """Check runtime arguments against a table of fixed signatures."""
    params, _ = signatures[name]
    if len(values) != len(params) or not all(map(matches, values, params)):
        raise ValueError(f"{name} exige ({', '.join(params)})")
