"""Dispatch built-ins to their standard-library modules."""
from mini_runtime.runtime.stdlib import collections, dates, logging, text, data

_MODULES = {name: module for module in (collections, dates, logging, text, data) for name in module.NAMES}
NAMES = set(_MODULES)


def typecheck(name, types):
    return _MODULES[name].typecheck(name, types)


def call(name, values, budget=None):
    return _MODULES[name].call(name, values, budget)
