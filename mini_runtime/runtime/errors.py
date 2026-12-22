"""Runtime errors with position and call stack."""
from mini_runtime.frontend.diagnostics import hide_module_prefix

FIRST_FRAMES, LAST_FRAMES = 10, 5


class ProgramFailure(ValueError):
    """An error raised by the program itself with fail."""


class MiniRuntimeError(ValueError):
    def __init__(self, message):
        super().__init__(message)
        # The text given to fail, which catch receives without a position.
        self.reported = None
        self.frames = []

    def add_frame(self, name, token):
        if token:
            self.frames.append(f"em {hide_module_prefix(name)} (linha {token.line}, coluna {token.col})")

    def __str__(self):
        frames = self.frames
        omitted = len(frames) - FIRST_FRAMES - LAST_FRAMES
        if omitted > 1:
            frames = [*frames[:FIRST_FRAMES], f"... {omitted} chamadas omitidas ...", *frames[-LAST_FRAMES:]]
        return super().__str__() + "".join("\n  " + frame for frame in frames)


def located(error, token):
    """Convert a Python error raised by an instruction to a Mini runtime error."""
    if isinstance(error, RecursionError):
        message = "Limite de recursão atingido"
    elif isinstance(error, IndexError):
        message = "Índice fora do intervalo"
    else:
        message = str(error)
    location = f"Linha {token.line}, coluna {token.col}: " if token else ""
    if token and token.source:
        location = f"{token.source}: " + location
    failure = MiniRuntimeError(location + hide_module_prefix(message))
    failure.token = token
    if isinstance(error, ProgramFailure):
        failure.reported = str(error)
    return failure
