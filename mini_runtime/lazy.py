"""Modules of Python that only some programs need, imported when first used so that the others start sooner."""
from importlib import import_module


class LazyModule:
    def __init__(self, name):
        self.__name__ = name

    def __getattr__(self, name):
        return getattr(import_module(self.__name__), name)
