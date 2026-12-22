"""Cached source indexes and module references for the language server."""
from dataclasses import dataclass
import os
from pathlib import Path

from mini_runtime.editor.symbols import Symbols, key
from mini_runtime.frontend.ast_nodes import Import
from mini_runtime.frontend.compiler import parse_source
from mini_runtime.frontend.diagnostics import lsp_range
from mini_runtime.frontend.modules import project_root


SKIPPED_DIRECTORIES = ("dist", "build", "__pycache__", "node_modules", "venv")


def offset(source, position):
    """Convert an LSP position, in UTF-16 units, to an index of the text."""
    lines = source.split("\n")
    line = position["line"]
    if not 0 <= line < len(lines):
        raise ValueError("Linha inválida")
    prefix = lines[line].encode("utf-16-le")[:position["character"] * 2].decode("utf-16-le")
    return sum(len(text) + 1 for text in lines[:line]) + len(prefix)


def apply_changes(source, changes):
    """Apply LSP edits in order."""
    for change in changes:
        if "range" not in change:
            source = change["text"]
            continue
        start, end = offset(source, change["range"]["start"]), offset(source, change["range"]["end"])
        if end < start:
            raise ValueError("Intervalo inválido")
        source = source[:start] + change["text"] + source[end:]
    return source


@dataclass
class Resolved:
    """A symbol with its uses in every indexed file."""
    path: Path
    symbol: object
    uses: list
    files: dict
    index: Symbols

    def location(self, path, token):
        return {"uri": path.as_uri(), "range": lsp_range(self.files[path], token)}


class Workspace:
    def __init__(self):
        self.cache = {}
        self.disk_cache = {}
        self.import_cache = {}

    def index(self, path, source):
        entry = self.cache.get(path)
        if entry is None or entry[0] != source:
            entry = (source, Symbols(source))
            self.cache[path] = entry
        return entry[1]

    def files(self, path, documents):
        root = project_root(path.parent)
        result = dict(documents)
        for directory, dirs, names in os.walk(root):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d not in SKIPPED_DIRECTORIES]
            for name in names:
                if not name.endswith(".mini"):
                    continue
                p = Path(directory) / name
                if p in result:
                    continue
                try:
                    stat = p.stat()
                    stamp = (stat.st_mtime_ns, stat.st_size)
                    entry = self.disk_cache.get(p)
                    if entry is None or entry[0] != stamp:
                        entry = (stamp, p.read_text(encoding="utf-8-sig"))
                        self.disk_cache[p] = entry
                    result[p] = entry[1]
                except (OSError, UnicodeError):
                    continue
        return result

    def module(self, path, name):
        candidate = path.parent / (name + ".mini")
        if candidate.is_file():
            return candidate.resolve()
        for parent in (path.parent, *path.parent.parents):
            candidate = parent / "mini_packages" / name / (name + ".mini")
            if candidate.is_file():
                return candidate.resolve()
            if (parent / "mini.json").is_file():
                break
        return None

    def affected(self, changed, documents):
        """Find open documents that transitively import the changed document."""
        dependencies = {}
        for path, source in documents.items():
            try:
                entry = self.import_cache.get(path)
                if entry is None or entry[0] != source:
                    entry = (source, [n.name for n in parse_source(source) if isinstance(n, Import)])
                    self.import_cache[path] = entry
                dependencies[path] = {self.module(path, name) for name in entry[1]}
            except ValueError:
                dependencies[path] = set()
        found = {changed}
        while True:
            expanded = found | {p for p, deps in dependencies.items() if deps & found}
            if expanded == found:
                return found
            found = expanded

    def indexes(self, files):
        result = {}
        for path, source in files.items():
            try:
                result[path] = self.index(path, source)
            except ValueError:
                continue
        return result

    def imported_uses(self, indexes):
        """Map each token that names something of another module to its symbol."""
        found = {}

        def function(path, name):
            module, member = name.split(".", 1)
            target = self.module(path, module)
            other = indexes.get(target)
            symbol = other.root.names.get(member) if other else None
            return target, symbol if symbol and symbol.kind == "function" else None

        for path, index in indexes.items():
            for call, token in index.qualified:
                target, symbol = function(path, call.name)
                if symbol is None:
                    continue
                found[path, key(token)] = (target, symbol, token)
                params = indexes[target].parameters.get(symbol, {})
                for label in getattr(call, "label_tokens", ()):
                    if label and label.value in params:
                        found[path, key(label)] = (target, params[label.value], label)
        return found

    def resolve(self, path, source, position, documents):
        """Find the symbol at a position and its uses, or None."""
        try:
            local = self.index(path, source)
        except ValueError:
            return None
        symbol = local.at(position)
        if symbol and symbol.kind in ("variable", "field", "struct", "enum", "variant"):
            return Resolved(path, symbol, [(path, t) for t in symbol.uses], {path: source}, local)
        files = {**self.files(path, documents), path: source}
        indexes = self.indexes(files)
        imported = self.imported_uses(indexes)
        target = path
        if symbol is None:
            line, column = position
            target, symbol = next(((target, symbol) for (p, _), (target, symbol, t) in imported.items()
                                   if p == path and t.line == line and t.col <= column < t.col + len(t.value)),
                                  (None, None))
            if symbol is None:
                return None
        uses = [(target, t) for t in symbol.uses]
        uses += [(p, t) for (p, _), (_, other, t) in imported.items() if other is symbol]
        return Resolved(target, symbol, uses, files, indexes[target])
