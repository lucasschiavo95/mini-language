"""Cached source indexes and module references for the language server."""
from pathlib import Path
import os

from mini_runtime.frontend.compiler import parse_source
from mini_runtime.frontend.ast_nodes import Import
from mini_runtime.tooling.symbols import Symbols, key


def apply_changes(source, changes):
    """Apply LSP edits in order using UTF-16 offsets."""
    def offset(position):
        lines = source.splitlines(keepends=True)
        line = position["line"]
        if line == len(lines) and position["character"] == 0:
            return len(source)
        if not 0 <= line < len(lines):
            raise ValueError("Linha inválida")
        prefix = lines[line].encode("utf-16-le")[:position["character"] * 2].decode("utf-16-le")
        return sum(map(len, lines[:line])) + len(prefix)
    for change in changes:
        if "range" not in change:
            source = change["text"]
        else:
            start, end = offset(change["range"]["start"]), offset(change["range"]["end"])
            if end < start:
                raise ValueError("Intervalo inválido")
            source = source[:start] + change["text"] + source[end:]
    return source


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
        root = path.parent
        for parent in (root, *root.parents):
            if (parent / "mini.json").is_file():
                root = parent
                break
        result = dict(documents)
        for directory, dirs, names in os.walk(root):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d not in
                       ("dist", "build", "__pycache__", "node_modules", "venv")]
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
        for candidate in (path.parent / (name + ".mini"),):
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

    def resolve(self, path, source, position, documents):
        try:
            local = self.index(path, source)
            symbol = local.at(position)
            if symbol and symbol.kind in ("variable", "field", "struct"):
                return path, symbol, [(path, t) for t in symbol.uses], {path: source}, {path: local}
        except ValueError:
            return None
        files = self.files(path, documents)
        files[path] = source
        indexes = {}
        for p, text in files.items():
            try:
                indexes[p] = self.index(p, text)
            except ValueError:
                continue
        qualified = {}
        labels = {}
        for p, index in indexes.items():
            for name, token in index.qualified:
                module, member = name.split(".", 1)
                target = self.module(p, module)
                other = indexes.get(target)
                symbol = other.root.names.get(member) if other else None
                if symbol and symbol.kind == "function":
                    qualified[(p, key(token))] = (target, symbol, token)
            for call, token in index.qualified_calls:
                module, member = call.name.split(".", 1)
                target = self.module(p, module)
                other = indexes.get(target)
                fn = other.root.names.get(member) if other else None
                params = other.parameters.get(fn, {}) if other else {}
                for label in getattr(call, "label_tokens", []):
                    if label and label.value in params:
                        labels[(p, key(label))] = (target, params[label.value], label)
        index = indexes.get(path)
        if not index:
            return None
        symbol = index.at(position)
        target = path
        if symbol is None:
            for (p, _), (dest, found, token) in {**qualified, **labels}.items():
                if p == path and token.line == position[0] and token.col <= position[1] < token.col + len(token.value):
                    target, symbol = dest, found
                    break
        if symbol is None:
            return None
        uses = [(target, t) for t in symbol.uses]
        if symbol.scope is indexes[target].root and symbol.kind == "function":
            uses.extend((p, t) for (p, _), (dest, found, t) in qualified.items()
                        if dest == target and found is symbol)
        uses.extend((p, t) for (p, _), (dest, found, t) in labels.items()
                    if dest == target and found is symbol)
        return target, symbol, uses, files, indexes
