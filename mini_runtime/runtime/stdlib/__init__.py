"""Dispatch built-ins to their standard-library modules."""
from mini_runtime.runtime.stdlib import chance, collections, data, dates, logging, numbers, patterns, text
from mini_runtime.semantics.type_algebra import check_signature

_MODULES = {name: module for module in (chance, collections, data, dates, logging, numbers, patterns, text)
            for name in module.NAMES}
NAMES = set(_MODULES)
SIGNATURES = {name: rule for module in _MODULES.values() for name, rule in getattr(module, "SIGNATURES", {}).items()}


def typecheck(name, types):
    """Use the module's own rule, or its table of fixed signatures."""
    if name in SIGNATURES:
        return check_signature(name, types, SIGNATURES)
    return _MODULES[name].typecheck(name, types)


def call(name, values, budget=None):
    return _MODULES[name].call(name, values, budget)
