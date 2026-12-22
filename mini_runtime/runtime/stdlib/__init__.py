"""Dispatch built-ins to their standard-library modules."""
from mini_runtime.runtime.stdlib import collections, data, dates, logging, numbers, text
from mini_runtime.semantics.type_algebra import check_signature

_MODULES = {name: module for module in (collections, data, dates, logging, numbers, text) for name in module.NAMES}
NAMES = set(_MODULES)


def typecheck(name, types):
    """Use the module's own rule, or its table of fixed signatures."""
    module = _MODULES[name]
    if name in getattr(module, "SIGNATURES", ()):
        return check_signature(name, types, module.SIGNATURES)
    return module.typecheck(name, types)


def call(name, values, budget=None):
    return _MODULES[name].call(name, values, budget)
