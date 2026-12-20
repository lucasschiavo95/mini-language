"""Runtime environments and type-safe collection mutations."""
from mini_runtime.semantics.typesystem import Record, matches, value_type


def check_type(name, value, annotation):
    from mini_runtime.runtime.numeric import check_number
    check_number(value)
    if annotation and not matches(value, annotation):
        raise ValueError(f"'{name}' exige {annotation}, recebeu {value_type(value)}")


def validate_mutation(environments):
    # Check the whole live object graph, including caller frames and aliases.
    visited, visiting, scopes = set(), set(), set()

    def visit(value):
        if type(value) not in (list, dict) and not isinstance(value, (Record,)):
            from mini_runtime.semantics.typesystem import Variant
            if not isinstance(value, Variant):
                return
        identity = id(value)
        if identity in visiting:
            raise ValueError("Coleções cíclicas não são permitidas")
        if identity in visited:
            return
        visiting.add(identity)
        if isinstance(value, Record):
            children = value.values.values()
        elif type(value) is dict:
            children = value.values()
        elif type(value) is list:
            children = value
        else:
            children = (value.value,)
        for child in children:
            visit(child)
        if isinstance(value, Record) and value.field_types:
            for name, annotation in value.field_types.items():
                check_type(name, value.values[name], annotation)
        visiting.remove(identity)
        visited.add(identity)

    for env in environments:
        while env is not None and id(env) not in scopes:
            scopes.add(id(env))
            for value in env.values.values():
                visit(value)
            for name, annotation in env.types.items():
                check_type(name, env.values[name], annotation)
            env = env.parent


_NO_KEY = object()


def validate_scalar_update(environments, target, item, key=_NO_KEY):
    """Check a scalar mutation against constraints on every live alias.

    A scalar cannot introduce a cycle. Once the target is reached, checking
    its changed element is sufficient, so the rest of that collection is
    not traversed.
    """
    from mini_runtime.semantics.typesystem import Variant, split_type
    seen, scopes = set(), set()

    def visit(value, annotation=None):
        if type(value) in (int, float, bool, str) or value is None:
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
            for child in value:
                visit(child, inner)
        elif type(value) is dict:
            inner = args[1] if base == "dict" and len(args) == 2 else None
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


def validate_append(environments, target, item):
    validate_scalar_update(environments, target, item)


def validate_collection_update(environments, target, item, key=_NO_KEY):
    """Validate the inserted graph and constraints on aliases of the target."""
    from mini_runtime.semantics.typesystem import Variant
    visiting, visited = set(), set()

    def visit(value):
        if value is target:
            raise ValueError("Coleções cíclicas não são permitidas")
        if type(value) not in (list, dict) and not isinstance(value, (Record, Variant)):
            return
        ident = id(value)
        if ident in visiting:
            raise ValueError("Coleções cíclicas não são permitidas")
        if ident in visited:
            return
        visiting.add(ident)
        if type(value) is list:
            children = value
        elif type(value) is dict:
            children = value.values()
        elif isinstance(value, Record):
            children = value.values.values()
        else:
            children = (value.value,)
        for child in children:
            visit(child)
        if isinstance(value, Record):
            for name, annotation in (value.field_types or {}).items():
                check_type(name, value.values[name], annotation)
        visiting.remove(ident)
        visited.add(ident)

    visit(item)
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
        if name in self.values:
            return self
        return self.parent.owner(name) if self.parent else None

    def load(self, name):
        owner = self.owner(name)
        if owner is None:
            raise ValueError(f"Variável não definida: {name}")
        return owner.values[name]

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
