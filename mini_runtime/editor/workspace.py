"""Cached source indexes and module references for the language server."""
from dataclasses import dataclass
import os
from pathlib import Path

from mini_runtime.editor.symbols import Symbols, key
from mini_runtime.frontend.ast_nodes import Import
from mini_runtime.frontend.compiler import parse_source
from mini_runtime.frontend.diagnostics import lsp_range
from mini_runtime.frontend.modules import Linker, project_root
from mini_runtime.semantics.checker import Checker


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
    doubtful: bool = False  # Some token may or may not name the same thing.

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
        for path, index in indexes.items():
            for (module, name), token, call in index.qualified:
                target = self.module(path, module)
                other = indexes.get(target)
                symbol = other.root.names.get(name) if other else None
                if symbol is None or not (symbol.exported or symbol.kind in ("function", "struct", "enum")):
                    continue
                found[path, key(token)] = (target, symbol, token)
                params = other.parameters.get(symbol, {})
                for label in getattr(call, "label_tokens", ()):
                    if label and label.value in params:
                        found[path, key(label)] = (target, params[label.value], label)
        return found

    def member_uses(self, files, indexes, paths):
        """Map each token that names a field or variant to its symbol, by the types that the checker finds."""
        found = {}
        for path in paths:
            for owner, kind, names, token in recorded_members(path, files):
                symbol = indexes[owner].member(kind, names) if owner in indexes else None
                if symbol:
                    found[Path(token.source), key(token)] = (owner, symbol, token)
        return found

    def exports(self, path, module, documents):
        """Return the names that a module offers to the files that import it, or nothing if it has errors."""
        target = self.module(path, module)
        index = self.indexes({target: self.files(path, documents)[target]}).get(target) if target else None
        return [name for name, symbol in index.root.names.items() if symbol.exported or symbol.kind != "variable"] if index else []

    def members(self, source, line, owner):
        """Return the names that can follow the variable before a dot, given the match of owner.name in its line."""
        lines = source.split("\n")
        text, start = lines[line - 1], owner.start(1)
        # Without what follows the dot the line may be complete. If not, only the variable stays in it.
        for lines[line - 1], column in ((text[:owner.end(1)] + text[owner.end():], start + 1), (owner[1], 1)):
            try:
                index = Symbols("\n".join(lines))
            except ValueError:
                continue
            symbol = index.visible((line, column)).get(owner[1])
            kinds = ("variant",) if symbol and symbol.kind == "enum" else ("field", "method")
            members = index.members.get(index.root.lookup(symbol.type_name), {}) if symbol else {}
            return [name for name, member in members.items() if member.kind in kinds]
        return []

    def resolve(self, path, source, position, documents):
        """Find the symbol at a position and its uses, or None."""
        try:
            local = self.index(path, source)
        except ValueError:
            return None
        symbol = local.at(position)
        if symbol and (symbol.kind == "module" or symbol.kind == "variable" and not symbol.exported):
            return Resolved(path, symbol, [(path, t) for t in symbol.uses], {path: source}, local)
        files = {**self.files(path, documents), path: source}
        indexes = self.indexes(files)
        elsewhere = self.imported_uses(indexes)
        target = path
        if symbol is None:
            target, symbol = find(path, position, elsewhere) or find(
                path, position, self.member_uses(files, indexes, [path])) or (None, None)
            if symbol is None:
                return None
        # A text with the name of the function would keep the old one.
        doubtful = any(name == symbol.name and symbol.scope is indexes[target].root and self.module(p, module) == target
                       for p, index in indexes.items() for module, name in index.quoted)
        if symbol.member:
            members = self.member_uses(files, indexes, [p for p in indexes if symbol.name in files[p]])
            elsewhere.update(members)
            doubtful = any(t.value == symbol.name and (p, key(t)) not in elsewhere
                           for p, index in indexes.items() for t in index.doubts)
        uses = {(target, key(t)): t for t in symbol.uses}
        uses.update({place: t for place, (_, other, t) in elsewhere.items() if other is symbol})
        return Resolved(target, symbol, [(p, t) for (p, _), t in uses.items()], files, indexes[target], doubtful)


def find(path, position, uses):
    """Return the file and the symbol named at a position."""
    line, column = position
    return next(((target, symbol) for (p, _), (target, symbol, t) in uses.items()
                 if p == path and t.line == line and t.col <= column < t.col + len(t.value)), None)


class Recorder(Checker):
    """Checker that keeps the tokens of fields, variants and methods with their types."""

    def __init__(self):
        super().__init__()
        self.collect_errors = True
        self.members = []

    def used(self, kind, names, token):
        self.members.append((kind, names, token))


def recorded_members(path, files):
    """Return the file, type, names and token of each field and variant used by a program and its modules."""
    linker, checker = Linker(files), Recorder()
    try:
        checker.check(linker.link(parse_source(files[path], source_name=str(path)), path.parent))
    except (ValueError, OSError, ArithmeticError):
        pass  # A program with errors still tells the types found before them.
    return [(*linker.origins.get(kind, (path, kind)), names, token) for kind, names, token in checker.members]
