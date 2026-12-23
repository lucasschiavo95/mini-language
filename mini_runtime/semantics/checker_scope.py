"""Lexical scopes for the checker."""
from contextlib import contextmanager


class Scope:
    def __init__(self, parent=None):
        self.parent = parent
        self.types = {}
        self.constants = set()

    def lookup(self, name):
        if name in self.types:
            return self.types[name]
        return self.parent.lookup(name) if self.parent else None

    def is_constant(self, name):
        if name in self.types:
            return name in self.constants
        return self.parent.is_constant(name) if self.parent else False

    @contextmanager
    def holding(self, name, kind):
        """Keep an internal name in the scope for some statements."""
        self.types[name] = kind
        try:
            yield
        finally:
            del self.types[name]

    def visible(self):
        return set(self.types) | (self.parent.visible() if self.parent else set())
