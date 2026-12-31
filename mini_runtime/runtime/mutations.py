"""Validation of changes to live collections."""
from functools import lru_cache
from itertools import islice, repeat

from mini_runtime.runtime.environment import check_type
from mini_runtime.semantics.typesystem import FunctionValue, Record, Set, Variant, matches, split_type

SCALARS = frozenset((int, float, bool, str))
SCALAR_NAMES = frozenset(("int", "float", "bool", "string"))
_NO_KEY = object()
COLLECTIONS = {list: "list", dict: "dict", Set: "set"}


def only_scalars(values):
    """Tell whether no element can hold a collection, without a Python-level loop."""
    return SCALARS.issuperset(map(type, values))


@lru_cache(maxsize=1024)
def collection_places(annotation, kind):
    """Return the element types of each nested collection of a kind, or None if unknown."""
    if annotation in SCALAR_NAMES:
        return ()
    base, args = split_type(annotation)
    if (base, len(args)) not in (("list", 1), ("dict", 2), ("set", 1), ("Option", 1), ("Result", 2)):
        return None
    places = [args] if base == COLLECTIONS[kind] else []
    for inner in args:
        nested = collection_places(inner, kind)
        if nested is None:
            return None
        places.extend(nested)
    return tuple(places)


def nested_values(value, annotation):
    """Return (value, annotation) pairs for what a value holds, or nothing if only scalars."""
    base, args = split_type(annotation) if annotation else ("", ())
    kind = type(value)
    if kind is list or kind is dict:
        elements = value if kind is list else value.values()
        inner = args[-1] if base == COLLECTIONS[kind] and len(args) == (1 if kind is list else 2) else None
        if inner in SCALAR_NAMES or only_scalars(elements):
            return ()
        return zip(elements, repeat(inner))
    if isinstance(value, FunctionValue):
        return zip(value.captures, repeat(None))
    if isinstance(value, Record):
        types = value.types(annotation)
        return [(element, types.get(name)) for name, element in value.values.items()]
    if isinstance(value, Variant):
        inner = None
        if base == "Option" and args and value.tag == "Some":
            inner = args[0]
        elif base == "Result" and len(args) == 2:
            inner = args[0 if value.tag == "Ok" else 1]
        return ((value.value, inner),)
    return ()


class ScalarUpdate:
    """Check a scalar mutation against constraints on every live alias.

    A scalar cannot introduce a cycle. Once the target is reached, checking
    its changed element is sufficient, so the rest of that collection is
    not traversed.
    """

    def __init__(self, target, item, key):
        self.target, self.item, self.key = target, item, key
        entries = target.values() if type(target) is dict else target
        self.older = [entry for entry in islice(entries, 2) if entry is not item]
        self.accepted = {}
        self.seen = set()

    def fits(self, place):
        return matches(self.item, place[-1]) and (self.key is _NO_KEY or matches(self.key, place[0]))

    def accepts(self, annotation):
        """Tell whether no place in the annotation could hold a target broken by the item.

        Either the item suits the place, or an older element shows that the
        target was never there, since every place was valid before the change.
        """
        if annotation not in self.accepted:
            places = collection_places(annotation, type(self.target))
            self.accepted[annotation] = places is not None and all(
                self.fits(place) or (self.older and not matches(self.older[0], place[-1])) for place in places)
        return self.accepted[annotation]

    def check_target(self, annotation):
        base, args = split_type(annotation)
        if base == "list" and len(args) == 1 and not matches(self.item, args[0]):
            raise ValueError(f"lista exige {annotation}, elemento recebeu {type(self.item).__name__}")
        if base == "set" and len(args) == 1 and not matches(self.item, args[0]):
            raise ValueError(f"conjunto exige {annotation}, valor recebeu {type(self.item).__name__}")
        if base == "dict" and len(args) == 2 and self.key is not _NO_KEY and not self.fits(args):
            raise ValueError(f"dicionário exige {annotation}")

    def visit(self, value, annotation):
        if type(value) in SCALARS or value is None:
            return
        if annotation and self.accepts(annotation):
            return
        if value is self.target:
            if annotation:
                self.check_target(annotation)
            return
        place = (id(value), annotation)
        if place not in self.seen:
            self.seen.add(place)
            for element, inner in nested_values(value, annotation):
                self.visit(element, inner)


def validate_scalar_update(environments, target, item, key=_NO_KEY):
    update, scopes = ScalarUpdate(target, item, key), set()
    for env in environments:
        while env is not None and id(env) not in scopes:
            scopes.add(id(env))
            for name, value in env.values.items():
                update.visit(value, env.types.get(name))
            env = env.parent


def validate_acyclic(target, item, typecheck=True):
    """Reject an item that contains its target or a cycle, checking its records."""
    visiting, visited = set(), set()
    pending = [(item, False)]  # Each value comes back after what it holds.
    while pending:
        value, finished = pending.pop()
        if value is target:
            raise ValueError("Coleções cíclicas não são permitidas")
        kind, ident = type(value), id(value)
        if finished:
            if kind is Record and typecheck:
                for name, annotation in value.types().items():
                    check_type(name, value.values[name], annotation)
            visiting.remove(ident)
            visited.add(ident)
            continue
        if kind is list:
            children = value
        elif kind is dict:
            children = value.values()
        elif kind is Record:
            children = value.values.values()
        elif kind is Variant:
            children = (value.value,)
        elif kind is FunctionValue:
            children = value.captures
        else:
            continue
        if ident in visiting:
            raise ValueError("Coleções cíclicas não são permitidas")
        if ident in visited or (kind in (list, dict) and only_scalars(children)):
            continue
        visiting.add(ident)
        pending.append((value, True))
        pending += [(child, False) for child in children if type(child) not in SCALARS]


def validate_update(environments, target, item, key=_NO_KEY):
    """Validate an item just stored in a live collection, and its type if there are scopes to respect."""
    if type(item) not in SCALARS:
        validate_acyclic(target, item, bool(environments))
    if environments:
        validate_scalar_update(environments, target, item, key)
