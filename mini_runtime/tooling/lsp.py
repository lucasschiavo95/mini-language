"""Minimal Language Server Protocol server using stdio and full document sync."""
import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlparse

from mini_runtime.semantics.checker import check
from mini_runtime.frontend.compiler import parse_source
from mini_runtime.frontend.lexer import tokenize
from mini_runtime.frontend.modules import link
from mini_runtime.semantics.typesystem import BUILTINS
from mini_runtime.frontend.diagnostics import lsp_range, source_text
from mini_runtime.tooling.symbols import Symbols, cursor_key
from mini_runtime.tooling.workspace import Workspace, apply_changes


KEYWORDS = {"let", "const", "fn", "return", "if", "else", "while", "struct", "import", "try", "catch", "finally",
            "true", "false", "and", "or", "not", "print", "int", "float", "bool",
            "string", "list", "dict", "Option", "Result", "Task", "for", "in", "break", "continue",
            "extern", "from", "as", "json", "Frozen"}


def path_for(uri):
    path = unquote(urlparse(uri).path)
    if sys.platform == "win32" and re.match(r"^/[A-Za-z]:", path):
        path = path[1:]
    return Path(path)


def units(text):
    return len(text.encode("utf-16-le")) // 2


def location(source, token):
    lines = source.splitlines()
    line = max(0, token.line - 1)
    prefix = lines[line][:token.col - 1] if line < len(lines) else ""
    start = units(prefix)
    return {"start": {"line": line, "character": start},
            "end": {"line": line, "character": start + units(token.value)}}


def diagnostics(uri, source, overlays=None):
    try:
        from mini_runtime.semantics.checker import diagnose
        errors = diagnose(link(parse_source(source), path_for(uri).parent, overlays))
    except (ValueError, OSError, ArithmeticError) as error:
        errors = [error]
    return [item for error in errors for item in _diagnostic(uri, source, error)]


def _diagnostic(uri, source, error):
    message = str(error)
    token = getattr(error, "token", None)
    if token:
        if token.source and Path(token.source).resolve() != path_for(uri).resolve():
            imported = Path(token.source).resolve()
            lines = source.splitlines()
            line = next((i for i, text in enumerate(lines) if text.strip().startswith("import ")), 0)
            return [{"range": {"start": {"line": line, "character": 0},
                               "end": {"line": line, "character": max(1, units(lines[line]) if lines else 1)}},
                     "severity": 1, "source": "Mini", "message": message,
                     "relatedInformation": [{"location": {"uri": imported.as_uri(),
                         "range": lsp_range(source_text(token) or "", token)}, "message": error.message
                         if hasattr(error, "message") else message}]}]
        return [{"range": lsp_range(source, token), "severity": 1, "source": "Mini", "message": message}]
    match = re.search(r"Linha (\d+), coluna (\d+)", message)
    line, col = (int(match[1]) - 1, int(match[2]) - 1) if match else (0, 0)
    lines = source.splitlines()
    line = max(0, min(line, max(0, len(lines) - 1)))
    start = units(lines[line][:col]) if lines else 0
    return [{"range": {"start": {"line": line, "character": start},
                       "end": {"line": line, "character": start + 1}},
             "severity": 1, "source": "Mini", "message": message}]


def symbols(source):
    try:
        tokens = tokenize(source)
    except ValueError:
        return [], []
    declarations = []
    for i, token in enumerate(tokens[:-1]):
        if token.value in ("let", "fn", "struct") and tokens[i + 1].kind == "NAME":
            declarations.append((token.value, tokens[i + 1]))
    return tokens, declarations


def token_at(source, position, tokens):
    for token in tokens:
        if token.kind == "NAME":
            span = location(source, token)
            p = span["start"]
            if p["line"] == position["line"] and p["character"] <= position["character"] < span["end"]["character"]:
                return token
    return None


def unique_symbol(source, position):
    tokens, declarations = symbols(source)
    token = token_at(source, position, tokens)
    if not token:
        return None, []
    matches = [t for _, t in declarations if t.value == token.value]
    if len(matches) != 1:
        return None, []
    for i, t in enumerate(tokens):
        if t.kind == "NAME" and t.value == token.value and i + 1 < len(tokens) and tokens[i + 1].value == ":":
            if i == 0 or tokens[i - 1].value != "let":
                return None, []
    uses = [t for i, t in enumerate(tokens) if t.kind == "NAME" and t.value == token.value
            and (i == 0 or tokens[i - 1].value != ".")]
    return matches[0], uses


def send(message):
    body = json.dumps(message, ensure_ascii=False).encode("utf-8")
    sys.stdout.buffer.write(f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body)
    sys.stdout.buffer.flush()


def receive():
    headers = {}
    while True:
        line = sys.stdin.buffer.readline()
        if not line:
            return None
        if line in (b"\r\n", b"\n"):
            break
        key, value = line.decode("ascii").split(":", 1)
        headers[key.lower().strip()] = value.strip()
    length = int(headers["content-length"])
    return json.loads(sys.stdin.buffer.read(length))


def serve():
    documents = {}
    workspace = Workspace()
    while True:
        message = receive()
        if message is None:
            return
        method, params, ident = message.get("method"), message.get("params") or {}, message.get("id")
        result = None
        try:
            if method == "initialize":
                result = {"capabilities": {"textDocumentSync": 2, "completionProvider": {},
                                           "definitionProvider": True, "renameProvider": True,
                                           "referencesProvider": True,
                                           "documentFormattingProvider": True},
                          "serverInfo": {"name": "Mini"}}
            elif method == "exit":
                return
            elif method in ("textDocument/didOpen", "textDocument/didChange"):
                doc = params["textDocument"]
                uri = doc["uri"]
                text = doc["text"] if method.endswith("didOpen") else apply_changes(documents.get(uri, ""), params["contentChanges"])
                documents[uri] = text
                overlays = {path_for(u).resolve(): s for u, s in documents.items()}
                affected = workspace.affected(path_for(uri).resolve(), overlays)
                for opened_uri, opened_text in documents.items():
                    if path_for(opened_uri).resolve() not in affected:
                        continue
                    send({"jsonrpc": "2.0", "method": "textDocument/publishDiagnostics",
                          "params": {"uri": opened_uri, "diagnostics": diagnostics(opened_uri, opened_text, overlays)}})
            elif method == "textDocument/didClose":
                uri = params["textDocument"]["uri"]
                documents.pop(uri, None)
                send({"jsonrpc": "2.0", "method": "textDocument/publishDiagnostics",
                      "params": {"uri": uri, "diagnostics": []}})
            elif method in ("textDocument/completion", "textDocument/definition", "textDocument/references",
                            "textDocument/rename", "textDocument/formatting"):
                uri = params["textDocument"]["uri"]
                source = documents.get(uri, "")
                if method.endswith("completion"):
                    try:
                        index = workspace.index(path_for(uri).resolve(), source)
                        names = KEYWORDS | BUILTINS | set(index.visible(cursor_key(source, params["position"])))
                    except ValueError:
                        _, declarations = symbols(source)
                        names = KEYWORDS | BUILTINS | {t.value for _, t in declarations}
                    result = [{"label": n} for n in sorted(names)]
                elif method.endswith("formatting"):
                    from mini_runtime.cli import format_source
                    lines = source.split("\n")
                    end = {"line": len(lines) - 1, "character": units(lines[-1])}
                    result = [{"range": {"start": {"line": 0, "character": 0}, "end": end},
                               "newText": format_source(source)}]
                else:
                    path = path_for(uri).resolve()
                    opened = {path_for(u).resolve(): s for u, s in documents.items()}
                    resolved = workspace.resolve(path, source, cursor_key(source, params["position"]), opened)
                    target, symbol, uses, files, indexes = resolved if resolved else (None, None, [], {}, {})
                    index = indexes.get(target)
                    if method.endswith("definition") and symbol:
                        result = {"uri": target.as_uri(), "range": location(files[target], symbol.token)}
                    elif method.endswith("references") and symbol:
                        include = params.get("context", {}).get("includeDeclaration", True)
                        result = [{"uri": p.as_uri(), "range": location(files[p], t)} for p, t in uses
                                  if include or t != symbol.token]
                    elif method.endswith("rename") and symbol:
                        name = params["newName"]
                        if symbol.dynamic or symbol in index.ambiguous:
                            raise ValueError("Símbolo não pode ser renomeado com segurança")
                        if (not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", name) or name in KEYWORDS | BUILTINS
                                or any(s.name == name and s is not symbol for s in index.all)):
                            raise ValueError("Nome inválido ou já utilizado")
                        changes = {}
                        for p, t in uses:
                            changes.setdefault(p.as_uri(), []).append({"range": location(files[p], t), "newText": name})
                        result = {"changes": changes}
            elif method not in ("shutdown", "initialized", "$/cancelRequest") and ident is not None:
                send({"jsonrpc": "2.0", "id": ident, "error": {"code": -32601, "message": "Método desconhecido"}})
                continue
            if ident is not None:
                send({"jsonrpc": "2.0", "id": ident, "result": result})
        except (ValueError, KeyError, OSError) as error:
            if ident is not None:
                send({"jsonrpc": "2.0", "id": ident, "error": {"code": -32602, "message": str(error)}})





