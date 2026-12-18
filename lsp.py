"""Minimal Language Server Protocol server using stdio and full document sync."""
import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlparse

from checker import check
from compiler import parse_source
from lexer import tokenize
from modules import link
from typesystem import BUILTINS


KEYWORDS = {"let", "fn", "return", "if", "else", "while", "struct", "import",
            "true", "false", "and", "or", "not", "print", "int", "float", "bool",
            "string", "list", "dict", "Option", "Result", "Task", "for", "in", "break", "continue"}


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


def diagnostics(uri, source):
    try:
        check(link(parse_source(source), path_for(uri).parent))
        return []
    except (ValueError, OSError, ArithmeticError) as error:
        message = str(error)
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
    while True:
        message = receive()
        if message is None:
            return
        method, params, ident = message.get("method"), message.get("params") or {}, message.get("id")
        result = None
        try:
            if method == "initialize":
                result = {"capabilities": {"textDocumentSync": 1, "completionProvider": {},
                                           "definitionProvider": True, "renameProvider": True,
                                           "documentFormattingProvider": True},
                          "serverInfo": {"name": "Mini"}}
            elif method == "exit":
                return
            elif method in ("textDocument/didOpen", "textDocument/didChange"):
                doc = params["textDocument"]
                uri = doc["uri"]
                text = doc["text"] if method.endswith("didOpen") else params["contentChanges"][-1]["text"]
                documents[uri] = text
                send({"jsonrpc": "2.0", "method": "textDocument/publishDiagnostics",
                      "params": {"uri": uri, "diagnostics": diagnostics(uri, text)}})
            elif method == "textDocument/didClose":
                uri = params["textDocument"]["uri"]
                documents.pop(uri, None)
                send({"jsonrpc": "2.0", "method": "textDocument/publishDiagnostics",
                      "params": {"uri": uri, "diagnostics": []}})
            elif method in ("textDocument/completion", "textDocument/definition",
                            "textDocument/rename", "textDocument/formatting"):
                uri = params["textDocument"]["uri"]
                source = documents.get(uri, "")
                if method.endswith("completion"):
                    _, declarations = symbols(source)
                    names = KEYWORDS | BUILTINS | {t.value for _, t in declarations}
                    result = [{"label": n} for n in sorted(names)]
                elif method.endswith("formatting"):
                    from mini import format_source
                    lines = source.split("\n")
                    end = {"line": len(lines) - 1, "character": units(lines[-1])}
                    result = [{"range": {"start": {"line": 0, "character": 0}, "end": end},
                               "newText": format_source(source)}]
                else:
                    declaration, uses = unique_symbol(source, params["position"])
                    if method.endswith("definition") and declaration:
                        result = {"uri": uri, "range": location(source, declaration)}
                    elif method.endswith("rename") and declaration:
                        name = params["newName"]
                        if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", name) or name in KEYWORDS | BUILTINS or (
                            name != declaration.value and any(t.value == name for _, t in symbols(source)[1])
                        ):
                            raise ValueError("Nome inválido")
                        result = {"changes": {uri: [{"range": location(source, t), "newText": name} for t in uses]}}
            elif method not in ("shutdown", "initialized", "$/cancelRequest") and ident is not None:
                send({"jsonrpc": "2.0", "id": ident, "error": {"code": -32601, "message": "Método desconhecido"}})
                continue
            if ident is not None:
                send({"jsonrpc": "2.0", "id": ident, "result": result})
        except (ValueError, KeyError, OSError) as error:
            if ident is not None:
                send({"jsonrpc": "2.0", "id": ident, "error": {"code": -32602, "message": str(error)}})





