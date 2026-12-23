"""Scopes with typed variables and constants."""
from mini_runtime.semantics.typesystem import Record, matches, value_type


def check_type(name, value, annotation):
    """Refuse a value of another type. Its numbers were already checked where they appeared."""
    if annotation and not matches(value, annotation):
        raise ValueError(f"'{name}' exige {annotation}, recebeu {received(value)}")
    if annotation and type(value) is Record and value.bindings:
        value.settle(annotation)


def received(value):
    """Return the type of a value, or those of the elements of a list that mixes them."""
    kinds = list(dict.fromkeys(map(value_type, value))) if type(value) is list else ()
    return f"lista com elementos {' e '.join(kinds)}" if len(kinds) > 1 else value_type(value)


def boolean(value):
    if type(value) is not bool:
        raise ValueError("Condição exige bool")
    return value


class Environment:
    constants = frozenset()

    def __init__(self, parent=None):
        self.parent = parent
        self.values = {}
        self.types = {}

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
        """Return every reachable name of the program, with inner scopes first."""
        result, env = {}, self
        while env is not None:
            # The compiler keeps values of its own under names that start with a bracket.
            result = {**result, **{name: value for name, value in env.values.items()
                                   if name not in result and not name.startswith("(")}}
            env = env.parent
        return result

    def declare(self, name, value, annotation, constant=False):
        if name in self.values:
            raise ValueError(f"Variável já declarada: {name}")
        check_type(name, value, annotation)
        self.values[name] = value
        self.types[name] = annotation
        if constant:
            self.constants = self.constants | {name}

    def store(self, name, value):
        owner = self
        while name not in owner.values:
            owner = owner.parent
            if owner is None:
                self.declare(name, value, None)
                return
        if name in owner.constants:
            raise ValueError(f"constante não pode ser reatribuída: {name}")
        annotation = owner.types[name]
        check_type(name, value, annotation)
        owner.values[name] = value
