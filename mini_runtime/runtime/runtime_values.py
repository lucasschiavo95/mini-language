"""Runtime environments and type-safe collection mutations."""
from functools import lru_cache
from itertools import islice

from mini_runtime.runtime.numeric import check_number
from mini_runtime.semantics.typesystem import Record, Variant, matches, split_type, value_type

SCALARS = frozenset((int, float, bool, str))
SCALAR_NAMES = frozenset(("int", "float", "bool", "string"))


def only_scalars(values):
    """Tell whether no element can hold a collection, without a Python-level loop."""
    return SCALARS.issuperset(map(type, values))


def check_type(name, value, annotation):
    check_number(value)
    if annotation and not matches(value, annotation):
        raise ValueError(f"'{name}' exige {annotation}, recebeu {value_type(value)}")


_NO_KEY = object()


@lru_cache(maxsize=1024)
def collection_places(annotation, kind):
    """Return the element types of each nested list or dict, or None if unknown."""
    if annotation in SCALAR_NAMES:
        return ()
    base, args = split_type(annotation)
    if (base, len(args)) not in (("list", 1), ("dict", 2), ("Option", 1), ("Result", 2)):
        return None
    places = [args] if base == kind.__name__ else []
    for inner in args:
        nested = collection_places(inner, kind)
        if nested is None:
            return None
        places.extend(nested)
    return tuple(places)


def validate_scalar_update(environments, target, item, key=_NO_KEY):
    """Check a scalar mutation against constraints on every live alias.

    A scalar cannot introduce a cycle. Once the target is reached, checking
    its changed element is sufficient, so the rest of that collection is
    not traversed.
    """
    seen, scopes, accepted = set(), set(), {}
    entries = target.values() if type(target) is dict else target
    older = [entry for entry in islice(entries, 2) if entry is not item]

    def accepts(annotation):
        """Tell whether no place in the annotation could hold a target broken by the item.

        Either the item suits the place, or an older element shows that the
        target was never there, since every place was valid before the change.
        """
        if annotation not in accepted:
            places = collection_places(annotation, type(target))
            accepted[annotation] = places is not None and all(
                fits(place) or (older and not matches(older[0], place[-1])) for place in places)
        return accepted[annotation]

    def fits(place):
        return matches(item, place[-1]) and (key is _NO_KEY or matches(key, place[0]))

    def visit(value, annotation=None):
        if type(value) in SCALARS or value is None:
            return
        if annotation and accepts(annotation):
            return
        if value is target:
            if annotation:
                base, args = split_type(annotation)
                if base == "list" and len(args) == 1:
                    if not matches(item, args[0]):
                        raise ValueError(f"lista exige {annotation}, elemento recebeu {type(item).__name__}")
                elif base == "dict" and len(args) == 2 and key is not _NO_KEY:
                    if not matches(key, args[0]) or not matches(item, args[1]):
                        raise ValueError(f"dicionário exige {annotation}")
            return
        seen_key = (id(value), annotation)
        if seen_key in seen:
            return
        seen.add(seen_key)
        base, args = split_type(annotation) if annotation else ("", [])
        if type(value) is list:
            inner = args[0] if base == "list" and len(args) == 1 else None
            if inner in SCALAR_NAMES or only_scalars(value):
                return
            for child in value:
                visit(child, inner)
        elif type(value) is dict:
            inner = args[1] if base == "dict" and len(args) == 2 else None
            if inner in SCALAR_NAMES or only_scalars(value.values()):
                return
            for child in value.values():
                visit(child, inner)
        elif isinstance(value, Record):
            for name, child in value.values.items():
                visit(child, (value.field_types or {}).get(name))
        elif isinstance(value, Variant):
            inner = None
            if base == "Option" and args and value.tag == "Some":
                inner = args[0]
            elif base == "Result" and len(args) == 2:
                inner = args[0 if value.tag == "Ok" else 1]
            visit(value.value, inner)

    for env in environments:
        while env is not None and id(env) not in scopes:
            scopes.add(id(env))
            for name, value in env.values.items():
                visit(value, env.types.get(name))
            env = env.parent


def validate_acyclic(target, item):
    """Reject an item that contains its target or a cycle, checking its records."""
    visiting, visited = set(), set()

    def visit(value):
        if value is target:
            raise ValueError("Coleções cíclicas não são permitidas")
        kind = type(value)
        if kind is list:
            children = value
        elif kind is dict:
            children = value.values()
        elif kind is Record:
            children = value.values.values()
        elif kind is Variant:
            children = (value.value,)
        else:
            return
        ident = id(value)
        if ident in visiting:
            raise ValueError("Coleções cíclicas não são permitidas")
        if ident in visited or (kind in (list, dict) and only_scalars(children)):
            return
        visiting.add(ident)
        for child in children:
            visit(child)
        if kind is Record:
            for name, annotation in (value.field_types or {}).items():
                check_type(name, value.values[name], annotation)
        visiting.remove(ident)
        visited.add(ident)

    visit(item)


def validate_update(environments, target, item, key=_NO_KEY):
    """Validate an item just stored in a live collection."""
    if type(item) not in SCALARS:
        validate_acyclic(target, item)
    validate_scalar_update(environments, target, item, key)


def boolean(value):
    if type(value) is not bool:
        raise ValueError("Condição exige bool")
    return value


class Environment:
    def __init__(self, parent=None):
        self.parent = parent
        self.values = {}
        self.types = {}
        self.constants = set()

    def owner(self, name):
        env = self
        while env is not None and name not in env.values:
            env = env.parent
        return env

    def load(self, name):
        env = self
        while env is not None:
            if name in env.values:
                return env.values[name]
            env = env.parent
        raise ValueError(f"Variável não definida: {name}")

    def visible(self):
        """Return every reachable name, with inner scopes first."""
        result, env = {}, self
        while env is not None:
            result = {**result, **{name: value for name, value in env.values.items() if name not in result}}
            env = env.parent
        return result

    def declare(self, name, value, annotation, constant=False):
        if name in self.values:
            raise ValueError(f"Variável já declarada: {name}")
        check_type(name, value, annotation)
        self.values[name] = value
        self.types[name] = annotation
        if constant:
            self.constants.add(name)

    def store(self, name, value):
        owner = self.owner(name)
        if owner is None:
            self.declare(name, value, None)
        else:
            if name in owner.constants:
                raise ValueError(f"constante não pode ser reatribuída: {name}")
            check_type(name, value, owner.types[name])
            owner.values[name] = value
