"""Source locations shared by the CLI and language server."""
import os
from pathlib import Path
import unicodedata

from mini_runtime.lazy import LazyModule

difflib = LazyModule("difflib")

MAX_EXCERPT = 120


class SourceError(ValueError):
    def __init__(self, message, token):
        self.message = message
        self.token = token
        prefix = f"{token.source}: " if token.source else ""
        super().__init__(f"{prefix}Linha {token.line}, coluna {token.col}: {message}")


class SourceWarning(SourceError):
    """Something allowed that is probably a mistake."""


def counted(count, noun):
    return f"{count} {noun}{'s' * (count != 1)}"


def suggestion(name, candidates):
    words = sorted(name.split("_"))
    # The same words in another order, as in text_split, or else the most similar name.
    matches = sorted(item for item in candidates if len(words) > 1 and sorted(item.split("_")) == words) \
        or difflib.get_close_matches(name, candidates, n=1, cutoff=0.65)
    return f"; você quis dizer '{matches[0]}'?" if matches else ""


def source_text(token, fallback=None):
    if token and token.source:
        try:
            from mini_runtime.frontend.source import read_source
            return read_source(Path(token.source))
        except (OSError, ValueError):
            return None
    return fallback


def width_of(char):
    """Return how many terminal columns a character takes."""
    if unicodedata.combining(char):
        return 0
    return 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1


def excerpt(line, start):
    """Cut a very long line around a position and return the text and the new position."""
    if len(line) <= MAX_EXCERPT:
        return line, start
    first = max(0, min(start - MAX_EXCERPT // 3, len(line) - MAX_EXCERPT))
    text = line[first:first + MAX_EXCERPT]
    before, after = "…" if first else "", "…" if first + MAX_EXCERPT < len(line) else ""
    return before + text + after, start - first + len(before)


def first_line(text):
    return text.partition("\n")[0].rstrip("\r")


def render(error, source=None):
    token = getattr(error, "token", None)
    text = source_text(token, source)
    if not token or text is None:
        return str(error)
    lines = text.split("\n")
    if not 1 <= token.line <= len(lines):
        return str(error)
    line = lines[token.line - 1].rstrip("\r")
    line, start = excerpt(line, max(0, token.col - 1))
    width = max(1, sum(width_of(c) for c in line[start:start + len(first_line(token.value))]))
    padding = "".join("\t" if c == "\t" else " " * width_of(c) for c in line[:start])
    return f"{error}\n  {line}\n  {padding}{'^' * width}"


def describe(error, source=None):
    """Explain an error, without the operating system's wording for the common file errors."""
    if isinstance(error, OSError) and error.filename is not None:
        if isinstance(error, FileNotFoundError):
            return f"Arquivo ou diretório não encontrado: {error.filename}"
        if isinstance(error, IsADirectoryError) or os.path.isdir(error.filename):
            return f"Informe um arquivo, não um diretório: {error.filename}"
        if isinstance(error, PermissionError):
            return f"O sistema negou o acesso a {error.filename}"
    return render(error, source)


def units(text):
    """Return the length of a text in UTF-16 units, as the LSP counts it."""
    return len(text.encode("utf-16-le")) // 2


def lsp_range(source, token):
    lines = source.split("\n")
    line = max(0, token.line - 1)
    prefix = lines[line][:max(0, token.col - 1)] if line < len(lines) else ""
    text = "" if token.kind in ("EOF", "NEWLINE") else first_line(token.value)
    start = units(prefix)
    return {"start": {"line": line, "character": start},
            "end": {"line": line, "character": start + max(1, units(text))}}
