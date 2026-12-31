"""Minimal Language Server Protocol server over stdio with incremental sync."""
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlparse

from mini_runtime.editor.completion import member_names
from mini_runtime.editor.framing import read_message, write_message
from mini_runtime.editor.symbols import cursor_key
from mini_runtime.editor.workspace import Workspace, apply_changes
from mini_runtime.frontend.compiler import parse_source
from mini_runtime.frontend.diagnostics import SourceWarning, lsp_range, source_text, units
from mini_runtime.frontend.formatter import format_source
from mini_runtime.frontend.lexer import tokenize
from mini_runtime.frontend.modules import link
from mini_runtime.semantics.checker import diagnose
from mini_runtime.semantics.typesystem import BUILTINS

KEYWORDS = {"let", "const", "fn", "return", "if", "else", "match", "while", "struct", "enum", "type", "import", "try", "catch", "finally",
            "true", "false", "and", "or", "not", "print", "int", "float", "bool",
            "string", "list", "dict", "set", "Option", "Result", "Task", "for", "in", "break", "continue",
            "extern", "from", "as", "json", "Frozen"}
RESERVED = KEYWORDS | BUILTINS
NAME = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")
CAPABILITIES = {"textDocumentSync": 2, "completionProvider": {"triggerCharacters": ["."]}, "definitionProvider": True,
                "renameProvider": True, "referencesProvider": True, "documentFormattingProvider": True}
IGNORED = ("initialized", "shutdown", "$/cancelRequest")


def path_for(uri):
    path = unquote(urlparse(uri).path)
    if sys.platform == "win32" and re.match(r"^/[A-Za-z]:", path):
        path = path[1:]
    return Path(path)


def diagnostics(uri, source, overlays=None):
    path = path_for(uri)
    try:
        errors = diagnose(link(parse_source(source), path.parent, overlays, tests=True))
    except (ValueError, OSError, ArithmeticError) as error:
        errors = [error]
    return [{"severity": 2 if isinstance(error, SourceWarning) else 1, "source": "Mini", "message": str(error), **place(path, source, error)} for error in errors]


def place(path, source, error):
    """Locate an error in the open document, relating it to an imported file if needed."""
    token = getattr(error, "token", None)
    if token is None:
        return {"range": {"start": {"line": 0, "character": 0}, "end": {"line": 0, "character": 1}}}
    imported = Path(token.source).resolve() if token.source else None
    if imported is None or imported == path.resolve():
        return {"range": lsp_range(source, token)}
    lines = source.split("\n")
    line = next((i for i, text in enumerate(lines) if text.strip().startswith("import ")), 0)
    return {"range": {"start": {"line": line, "character": 0},
                      "end": {"line": line, "character": max(1, units(lines[line].rstrip("\r")))}},
            "relatedInformation": [{"location": {"uri": imported.as_uri(),
                                                 "range": lsp_range(source_text(token) or "", token)},
                                    "message": error.message}]}


def declared_names(source):
    """Return declared names of a source that may not parse."""
    try:
        tokens = tokenize(source)
    except ValueError:
        return set()
    return {name.value for word, name in zip(tokens, tokens[1:])
            if word.value in ("let", "const", "fn", "struct", "enum", "type", "import", "as") and name.kind == "NAME"}


def imported_modules(source):
    """Return the module of each name that the imports of a source give, even if it does not parse."""
    found = re.findall(r"(?:^|;)[ \t]*import[ \t]+(\w+)(?:[ \t]+as[ \t]+(\w+))?", source, re.MULTILINE)
    return {alias or name: name for name, alias in found}


def send(message):
    write_message(sys.stdout.buffer, {"jsonrpc": "2.0", **message})


def receive():
    return read_message(sys.stdin.buffer)


class Server:
    def __init__(self):
        self.documents = {}
        self.workspace = Workspace()
        self.methods = {
            "initialize": self.initialize,
            "textDocument/didOpen": self.opened,
            "textDocument/didChange": self.changed,
            "textDocument/didClose": self.closed,
            "textDocument/completion": self.completion,
            "textDocument/formatting": self.formatting,
            "textDocument/definition": self.definition,
            "textDocument/references": self.references,
            "textDocument/rename": self.rename,
        }

    def initialize(self, params):
        return {"capabilities": CAPABILITIES, "serverInfo": {"name": "Mini"}}

    def overlays(self):
        return {path_for(uri).resolve(): source for uri, source in self.documents.items()}

    def publish(self, uri, items):
        send({"method": "textDocument/publishDiagnostics", "params": {"uri": uri, "diagnostics": items}})

    def update(self, uri, source):
        """Store a document and check every open document that depends on it."""
        self.documents[uri] = source
        overlays = self.overlays()
        affected = self.workspace.affected(path_for(uri).resolve(), overlays)
        for name, text in self.documents.items():
            if path_for(name).resolve() in affected:
                self.publish(name, diagnostics(name, text, overlays))

    def opened(self, params):
        document = params["textDocument"]
        self.update(document["uri"], document["text"])

    def changed(self, params):
        uri = params["textDocument"]["uri"]
        self.update(uri, apply_changes(self.documents.get(uri, ""), params["contentChanges"]))

    def closed(self, params):
        uri = params["textDocument"]["uri"]
        self.documents.pop(uri, None)
        self.publish(uri, [])

    def document(self, params):
        uri = params["textDocument"]["uri"]
        return path_for(uri).resolve(), self.documents.get(uri, "")

    def completion(self, params):
        path, source = self.document(params)
        line, column = cursor_key(source, params["position"])
        before = source.split("\n")[line - 1][:column - 1]
        if re.search(r"\.\w*$", before):
            owner = re.search(r"(?<![\w.])(\w+)\.\w*$", before)
            module = owner and imported_modules(source).get(owner[1])
            names = (self.workspace.exports(path, module, self.overlays()) if module
                     else member_names(path, source, line, column, self.workspace.files(path, self.overlays())))
            return [{"label": name} for name in sorted(names)]
        try:
            names = self.workspace.index(path, source).visible((line, column))
        except ValueError:
            names = declared_names(source)
        return [{"label": name} for name in sorted(RESERVED.union(names))]

    def formatting(self, params):
        _, source = self.document(params)
        lines = source.split("\n")
        end = {"line": len(lines) - 1, "character": units(lines[-1])}
        return [{"range": {"start": {"line": 0, "character": 0}, "end": end}, "newText": format_source(source)}]

    def resolve(self, params):
        path, source = self.document(params)
        return self.workspace.resolve(path, source, cursor_key(source, params["position"]), self.overlays())

    def definition(self, params):
        if found := self.resolve(params):
            return found.location(found.path, found.symbol.token)

    def references(self, params):
        if found := self.resolve(params):
            declaration = params.get("context", {}).get("includeDeclaration", True)
            return [found.location(path, token) for path, token in found.uses
                    if declaration or token != found.symbol.token]

    def rename(self, params):
        found = self.resolve(params)
        if not found:
            return None
        name, symbol, index = params["newName"], found.symbol, found.index
        if symbol.dynamic or symbol in index.ambiguous or found.doubtful:
            raise ValueError("Símbolo não pode ser renomeado com segurança")
        if (not NAME.fullmatch(name) or name in RESERVED or name in index.modules
                or any(other.name == name and other is not symbol for other in index.all)):
            raise ValueError("Nome inválido ou já utilizado")
        changes = {}
        for path, token in found.uses:
            place = found.location(path, token)
            changes.setdefault(place["uri"], []).append({"range": place["range"], "newText": name})
        return {"changes": changes}


def serve():
    server = Server()
    while (message := receive()) is not None:
        method, ident = message.get("method"), message.get("id")
        if method == "exit":
            return
        action = server.methods.get(method)
        reply = {"result": None}
        try:
            if action:
                reply = {"result": action(message.get("params") or {})}
            elif method not in IGNORED:
                reply = {"error": {"code": -32601, "message": "Método desconhecido"}}
        except (ValueError, KeyError, OSError) as error:
            reply = {"error": {"code": -32602, "message": str(error)}}
        except Exception as error:
            # A malformed request or a defect here must not end the editing session.
            reply = {"error": {"code": -32603, "message": f"Erro interno: {type(error).__name__}: {error}"}}
        if ident is not None:
            send({"id": ident, **reply})
