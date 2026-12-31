"""Logging built-ins."""
import sys

from mini_runtime.lazy import LazyModule

dates = LazyModule("datetime")

SIGNATURES = {name: (["string"], "bool") for name in ("log_info", "log_warn", "log_error")}
NAMES = set(SIGNATURES)


def call(name, values, budget=None):
    if len(values) != 1 or type(values[0]) is not str:
        raise ValueError("Log exige uma string")
    level = name[4:].upper()
    print(f"{dates.datetime.now(dates.timezone.utc).isoformat()} {level} {values[0]}", file=sys.stderr)
    return True
