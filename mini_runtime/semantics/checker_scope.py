"""Scopes and diagnostic suggestions for the checker."""
from difflib import get_close_matches


def suggestion(name, candidates):
    matches = get_close_matches(name, candidates, n=1, cutoff=0.65)
    return f"; você quis dizer '{matches[0]}'?" if matches else ""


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

    def visible(self):
        return set(self.types) | (self.parent.visible() if self.parent else set())
