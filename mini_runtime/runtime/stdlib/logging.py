"""Logging built-ins."""
from datetime import datetime, timezone
import sys

NAMES = {"log_info", "log_warn", "log_error"}


def typecheck(name, types):
    if types != ["string"]:
        raise ValueError(f"{name} exige (string)")
    return "bool"


def call(name, values, budget=None):
    if len(values) != 1 or type(values[0]) is not str:
        raise ValueError("Log exige uma string")
    level = name[4:].upper()
    print(f"{datetime.now(timezone.utc).isoformat()} {level} {values[0]}", file=sys.stderr)
    return True
