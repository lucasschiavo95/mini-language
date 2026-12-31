"""Runtime errors with position and call stack."""
import re

from mini_runtime.runtime.display import shown
from mini_runtime.semantics.builtin_catalog import FROM_JSON, JSON_READ

FAILURES = ValueError, ArithmeticError, IndexError, RecursionError  # What a program can catch.
FIRST_FRAMES, LAST_FRAMES = 10, 5
MAX_VALUE = 200
SHOWN_NAMES = {JSON_READ: FROM_JSON}
# The functions of modules had this prefix in the bytecode of versions before 2.18.
OLD_MODULE_PREFIX = re.compile(r"__m[0-9a-f]{16}\.")


def hide_module_prefix(text):
    return OLD_MODULE_PREFIX.sub("", text)


class ProgramFailure(ValueError):
    """An error raised by the program itself with fail."""


class FailedComparison(ValueError):
    """An assert that failed while comparing two values."""

    def __init__(self, details):
        super().__init__("Falha de assert")
        self.details = details


def brief(value):
    """Return a value as part of a message, without the middle of a very long text."""
    text = shown(value)
    return text if len(text) <= MAX_VALUE else f"{text[:MAX_VALUE // 2]} … {text[-MAX_VALUE // 2:]}"


class MiniRuntimeError(ValueError):
    def __init__(self, message):
        super().__init__(message)
        # The text given to fail, which catch receives without a position.
        self.reported = None
        self.details = None  # The values that an assert compared.
        self.frames = []

    def add_frame(self, name, token):
        if token:
            self.frames.append(f"em {SHOWN_NAMES.get(name) or hide_module_prefix(name)} (linha {token.line}, coluna {token.col})")

    def __str__(self):
        frames = self.frames
        omitted = len(frames) - FIRST_FRAMES - LAST_FRAMES
        if omitted > 1:
            frames = [*frames[:FIRST_FRAMES], f"... {omitted} chamadas omitidas ...", *frames[-LAST_FRAMES:]]
        return super().__str__() + "".join("\n  " + frame for frame in frames)


def explained(error, code, index, called="fn"):
    """Tell where an instruction failed, or add the call to an error that already knows it."""
    if not isinstance(error, MiniRuntimeError):
        return located(error, code.locations[index])
    op, *args = code[index]
    if op in ("CALL", "CALL_NAMED", "CALL_VARIABLE"):
        error.add_frame(args[0], code.locations[index])
    elif op in ("CALL_VALUE", "CALL_METHOD"):
        error.add_frame(called, code.locations[index])
    return error


def located(error, token):
    """Convert a Python error raised by an instruction to a Mini runtime error."""
    if isinstance(error, RecursionError):
        message = "Limite de chamadas atingido"
    elif isinstance(error, IndexError):
        message = "Índice fora do intervalo"
    else:
        message = str(error)
    location = f"Linha {token.line}, coluna {token.col}: " if token else ""
    if token and token.source:
        location = f"{token.source}: " + location
    failure = MiniRuntimeError(location + hide_module_prefix(message))
    failure.token, failure.details = token, getattr(error, "details", None)
    if isinstance(error, ProgramFailure):
        failure.reported = str(error)
    return failure
