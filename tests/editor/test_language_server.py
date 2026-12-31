"""Symbols, diagnostics and the LSP server."""
import io
import subprocess
import sys
import tempfile
import unittest
from functools import partial
from pathlib import Path
from unittest.mock import patch

from mini_runtime.editor import lsp
from mini_runtime.editor.framing import read_message
from mini_runtime.editor.lsp import diagnostics
from mini_runtime.editor.symbols import cursor_key, Symbols
from mini_runtime.editor.workspace import apply_changes
from mini_runtime.frontend.diagnostics import render
from tests.support import frame

ROOT = Path(__file__).resolve().parents[2]


def messages(data):
    return list(iter(partial(read_message, io.BytesIO(data)), None))


class LanguageServerTests(unittest.TestCase):
    source = """let value: int = 1
fn f(value: int) -> int {
    if true {
        let value: int = 2
        print(value)
    }
    return value
}
print(value)
"""

    def test_scope_resolution_and_utf16(self):
        index = Symbols(self.source)
        lines = self.source.splitlines()

        def symbol(line):
            return index.at(cursor_key(self.source, {"line": line, "character": lines[line].rindex("value")}))
        self.assertEqual(symbol(4).token.line, 4)
        self.assertEqual(symbol(6).token.line, 2)
        self.assertEqual(symbol(8).token.line, 1)
        self.assertEqual(len(symbol(4).uses), 2)
        self.assertEqual(cursor_key('"😀" value', {"line": 0, "character": 5}), (1, 5))

    def test_named_argument_refers_to_parameter(self):
        source = "fn add(value: int) -> int { return value }\nprint(add(value: 3))"
        index = Symbols(source)
        parameter = index.at((1, 8))
        label = index.at((2, 11))
        self.assertIs(parameter, label)
        self.assertEqual(len(parameter.uses), 3)

    def test_imported_diagnostic_has_related_location(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            module = root / "mod.mini"
            module.write_text("fn f() -> int { return missing }", encoding="utf-8")
            diagnostic = diagnostics((root / "main.mini").as_uri(), "import mod\nprint(mod.f())")[0]
            self.assertEqual(diagnostic["relatedInformation"][0]["location"]["uri"], module.resolve().as_uri())

    def test_name_shared_by_the_options_of_a_case(self):
        index = Symbols("enum E { A(x: int), B(x: int) }\nfn f(e: E) -> int { return match e { A(v), B(v) { v + 1 } } }\n")
        symbol = next(item for item in index.all if item.name == "v")
        self.assertEqual([token.col for token in symbol.uses], [40, 46, 51])
        self.assertNotIn(symbol, index.ambiguous)

    def test_rename_inside_cases(self):
        files = {
            "geo": "struct Ponto { x: int, y: int }\nenum Forma { Circulo(p: Ponto), Nada }\n",
            "main": "import geo\nfn f(o: Option[geo.Forma], p: geo.Ponto) -> int {\n"
                    "    match o { Some(Nada) { } Some(Circulo(geo.Ponto(1..5, y))) { return y } else { } }\n"
                    "    return copy(p, x: 2).x\n}\n",
        }
        cases = {("geo", 1, 8): {"geo": 2, "main": 2}, ("geo", 1, 16): {"geo": 1, "main": 2},
                 ("geo", 2, 14): {"geo": 1, "main": 1}, ("geo", 2, 33): {"geo": 1, "main": 1}, ("main", 3, 59): {"main": 2},
                 ("main", 3, 20): {"geo": 1, "main": 1}}
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory).resolve()
            self.assert_renames(folder, files, cases)

    def test_other_names_for_types(self):
        files = {
            "geo": "struct Ponto { x: int, fn dobro(p) -> int { return p.x * 2 } }\nenum Cor { Azul, Tom(n: int) }\n"
                   "type P = Ponto\ntype C = Cor\n",
            "main": "import geo\ntype Q = geo.P\ntype D = geo.C\ntype L = list[Q]\nlet l: L = [Q(x: 1), geo.P(2)]\n"
                    "for p in l { print(p.x + p.dobro()) }\nif let Q(x) = l[0] { print(x) }\n"
                    "let d = D.Tom(n: 3)\nif let Tom(n) = d { print(n) } else if let Azul = d { print(D.Azul) }\n",
        }
        cases = {
            ("geo", 1, 8): {"geo": 2},  # Ponto
            ("geo", 1, 16): {"geo": 2, "main": 2},  # x
            ("main", 5, 15): {"geo": 2, "main": 2},  # x, found from a name before the value
            ("geo", 1, 27): {"geo": 1, "main": 1},  # dobro
            ("geo", 3, 6): {"geo": 1, "main": 2},  # P
            ("main", 2, 6): {"main": 4},  # Q
            ("main", 4, 6): {"main": 2},  # L
            ("main", 9, 12): {"main": 2},  # n of the case
            ("geo", 2, 18): {"geo": 1, "main": 2},  # Tom
            ("geo", 2, 22): {"geo": 1, "main": 1},  # n of the variant
            ("geo", 2, 12): {"geo": 1, "main": 2},  # Azul
        }
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory).resolve()
            self.assert_renames(folder, files, cases)
            for end, names in {"geo.": ["C", "Cor", "P", "Ponto"], "D.": ["Azul", "Tom"], "geo.C.": ["Azul", "Tom"], "l[0].": ["dobro", "x"],
                               "if let Some(p) = Some(l[0]) {\n    p.": ["dobro", "x"]}.items():
                with self.subTest(end=end):
                    self.assertEqual(self.complete(folder / "main.mini", files["main"] + end), names)

    def test_lsp_rename_only_selected_scope(self):
        uri = (ROOT / "sample.mini").as_uri()
        lines = self.source.splitlines()
        position = {"line": 4, "character": lines[4].index("value")}
        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "method": "textDocument/didOpen", "params": {
                "textDocument": {"uri": uri, "text": self.source}}},
            {"jsonrpc": "2.0", "id": 2, "method": "textDocument/rename", "params": {
                "textDocument": {"uri": uri}, "position": position, "newName": "inner"}},
            {"jsonrpc": "2.0", "id": 3, "method": "textDocument/definition", "params": {
                "textDocument": {"uri": uri}, "position": position}},
            {"jsonrpc": "2.0", "method": "exit"},
        ]
        result = subprocess.run([sys.executable, str(ROOT / "mini.py"), "lsp"],
                                input=b"".join(map(frame, requests)), capture_output=True, timeout=20, check=True)
        replies = {m["id"]: m for m in messages(result.stdout) if "id" in m}
        edits = replies[2]["result"]["changes"][uri]
        self.assertEqual({e["range"]["start"]["line"] for e in edits}, {3, 4})
        self.assertEqual(replies[3]["result"]["range"]["start"]["line"], 3)

    def test_wrong_value_keeps_annotated_name(self):
        errors = diagnostics("file:///tmp/x.mini", 'let n: int = "a"\nprint(n)\nlet m: int = n')
        self.assertEqual(len(errors), 1)
        self.assertIn("esperado int", errors[0]["message"])

    def test_ignored_failure_is_a_warning(self):
        found = diagnostics("file:///tmp/x.mini", 'delete_file("a")\nlet n: int = "a"\nlet _ = delete_file("a")')
        self.assertEqual([(item["severity"], item["range"]["start"]["line"]) for item in found], [(1, 1), (2, 0)])
        self.assertIn("resultado de delete_file é ignorado", found[1]["message"])

    def test_unicode_line_separator_is_not_a_line_break(self):
        source = 'let s = "a\u2028b"\nlet n: int = s\n'
        self.assertEqual(diagnostics("file:///tmp/x.mini", source)[0]["range"],
                         {"start": {"line": 1, "character": 13}, "end": {"line": 1, "character": 14}})
        change = {"range": {"start": {"line": 1, "character": 4}, "end": {"line": 1, "character": 5}}, "text": "m"}
        self.assertEqual(apply_changes(source, [change]), source.replace("let n", "let m"))

    def test_diagnostic_span_and_render(self):
        source = 'let number: int = "wrong"'
        diagnostic = diagnostics((ROOT / "sample.mini").as_uri(), source)[0]
        self.assertGreater(diagnostic["range"]["end"]["character"], diagnostic["range"]["start"]["character"])
        from mini_runtime.tooling.runner import prepare
        with self.assertRaises(ValueError) as caught:
            prepare(source, ROOT, typed=True)
        self.assertIn("^", render(caught.exception, source))

    def test_lsp_initialize_and_diagnostics(self):
        launcher = Path(__file__).resolve().parents[2] / "mini.py"
        messages = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "method": "textDocument/didOpen", "params": {
                "textDocument": {"uri": "file:///tmp/teste.mini", "text": "let x: int = true"}}},
            {"jsonrpc": "2.0", "id": 2, "method": "shutdown"},
            {"jsonrpc": "2.0", "method": "exit"},
        ]
        result = subprocess.run([sys.executable, str(launcher), "lsp"], input=b"".join(map(frame, messages)),
                                capture_output=True, timeout=10, check=True)
        self.assertIn(b"publishDiagnostics", result.stdout)
        self.assertIn(b"esperado int", result.stdout)

    def test_match_names_belong_to_their_case(self):
        source = 'let n = 1\nmatch parse_int("2") {\n    Ok(n) { print(n) }\n    Err(e) { print(n) }\n}\nprint(n)\n'
        symbols = Symbols(source)
        lines = {position: [(token.line, token.col) for token in symbols.at(position).uses]
                 for position in ((1, 5), (3, 8))}
        self.assertEqual(lines, {(1, 5): [(1, 5), (4, 20), (6, 7)], (3, 8): [(3, 8), (3, 19)]})
        self.assertIn("e", symbols.visible((4, 20)))
        self.assertNotIn("e", symbols.visible((3, 19)))
        symbols = Symbols('let n = 1\nmatch Some(2) {\n    Some(n) if n > 1 { print(n) }\n    else { print(n) }\n}\n')
        self.assertEqual([(token.line, token.col) for token in symbols.at((3, 10)).uses], [(3, 10), (3, 16), (3, 30)])
        self.assertIn("n", symbols.visible((3, 16)))

    def test_malformed_request_does_not_end_the_session(self):
        requests = [{"id": 1, "method": "textDocument/didOpen", "params": {"textDocument": 3}},
                    {"id": 2, "method": "initialize"}]
        result = subprocess.run([sys.executable, str(ROOT / "mini.py"), "lsp"], input=b"".join(map(frame, requests)),
                                capture_output=True, timeout=30)
        first, second = messages(result.stdout)
        self.assertEqual(first["error"]["code"], -32603)
        self.assertIn("capabilities", second["result"])
        self.assertEqual((result.returncode, result.stderr), (0, b""))

    def test_unreadable_stream_ends_with_an_explanation(self):
        for data in (b"Lixo\r\n\r\n", b"Content-Length: 5\r\n\r\n{abc}", frame([1])):
            with self.subTest(data=data), self.assertRaisesRegex(ValueError, "^Mensagem"):
                read_message(io.BytesIO(data))

    def test_names_of_a_module_type_in_every_file(self):
        files = {
            "formas": "struct Ponto { x: int }\nenum Cor { Azul(tom: int); Verde }\n"
                      "fn novo() -> Ponto { return Ponto(x: 1) }\nfn cor() -> Cor { return Cor.Verde }\n",
            "main": "import formas\nstruct Outro { x: int }\nenum Fruta { Verde; Azul }\n"
                    "let ps: list[formas.Ponto] = [formas.novo(), formas.Ponto(x: 2)]\n"
                    "for p in ps { print(p.x) }\nprint(Outro(x: 1).x)\n"
                    "match formas.cor() { Azul(t) { print(t) } Verde { } }\n"
                    "match Fruta.Azul { Azul { } Verde { } }\nprint(formas.Cor.Azul(tom: 1))\n",
        }
        cases = {
            ("formas", 1, 8): {"formas": 3, "main": 2},  # Ponto
            ("formas", 1, 16): {"formas": 2, "main": 2},  # x
            ("main", 5, 23): {"formas": 2, "main": 2},  # x, found from its use
            ("main", 6, 19): {"main": 3},  # The other x
            ("formas", 2, 6): {"formas": 3, "main": 1},  # Cor
            ("formas", 2, 12): {"formas": 1, "main": 2},  # Azul
            ("main", 7, 22): {"formas": 1, "main": 2},  # Azul, found from a case
            ("formas", 2, 17): {"formas": 1, "main": 1},  # tom
            ("main", 3, 14): {"main": 2},  # The other Verde
        }
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory).resolve()
            for name, text in files.items():
                (folder / f"{name}.mini").write_text(text, encoding="utf-8")
            for (name, line, column), expected in cases.items():
                with self.subTest(file=name, line=line, column=column):
                    changes = self.rename(folder / f"{name}.mini", files[name], line, column)
                    self.assertEqual({path.stem: len(edits) for path, edits in changes.items()}, expected)
                    for path, edits in changes.items():
                        self.check_renamed(folder, files, changes)
                        self.assertEqual(len({str(edit) for edit in edits}), len(edits))

    def test_names_of_an_aliased_module_in_every_file(self):
        files = {
            "precos": "const taxa = 2\nstruct Item { valor: int }\nfn total(i: Item) -> int { return i.valor * taxa }\n"
                      "const padrao = Item(taxa)\n",
            "main": "import precos as p\nimport precos\nlet taxa = 1\nlet i: p.Item = p.Item(valor: p.taxa + taxa)\n"
                    "print(p.total(i) + precos.taxa); p.padrao.valor = 3\nlet f = p.total\n",
        }
        cases = {
            ("precos", 1, 7): {"precos": 3, "main": 2},  # taxa
            ("main", 4, 34): {"precos": 3, "main": 2},  # taxa, found from its use
            ("main", 3, 5): {"main": 2},  # The other taxa
            ("main", 1, 18): {"main": 7},  # The alias
            ("main", 4, 8): {"main": 7},  # The alias, found from a type
            ("precos", 2, 8): {"precos": 3, "main": 2},  # Item
            ("precos", 2, 15): {"precos": 2, "main": 2},  # valor
            ("main", 6, 11): {"precos": 1, "main": 2},  # total
            ("precos", 4, 7): {"precos": 1, "main": 1},  # padrao
        }
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory).resolve()
            self.assert_renames(folder, files, cases)
            for source, expected in {"import precos as p\nlet x = 1\nprint(p.ta": ["Item", "padrao", "taxa", "total"],
                                     "import precos as p\nprint(precos.": [], "let p = 1\np.": []}.items():
                with self.subTest(completion=source):
                    self.assertEqual(self.complete(folder / "main.mini", source), expected)
            self.assertIn("p", self.complete(folder / "main.mini", "import precos as p\n"))
            (folder / "main.mini").write_text('import precos as p\nprint(parallel_map("p.f", [1]))', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "com segurança"):
                self.rename(folder / "precos.mini", "fn f(x: int) -> int { return x }", 1, 4)

    def complete(self, path, source):
        """Return the names offered at the end of a source."""
        server, document = lsp.Server(), {"uri": path.as_uri()}
        with patch.object(lsp, "send"):
            server.opened({"textDocument": {**document, "text": source}})
        lines = source.split("\n")
        items = server.completion({"textDocument": document, "position": {"line": len(lines) - 1, "character": len(lines[-1])}})
        return [item["label"] for item in items]

    def test_extern_function_is_found(self):
        symbols = Symbols('extern fn soma(a: int, b: int) -> int from "x" as "y"\nprint(soma(1, 2))\n')
        self.assertEqual([(token.line, token.col) for token in symbols.at((2, 8)).uses], [(1, 11), (2, 7)])
        self.assertIsNone(symbols.at((1, 8)))

    def test_names_inside_function_values(self):
        source = ("struct P { age: int, f: fn(int) -> int }\nfn d(x: int) -> int { return x }\nfn new(n: int) -> P { return P(n, d) }\n"
                  "let g: fn(int) -> P = new\nlet base = 1\nlet ps = sort_by(map([1], g), fn(q) => q.age + base)\n"
                  "print(g(3).age)\nlet p = new(1)\nprint(p.f(2) + p.age)\n"
                  "let s = fn(a: int, b: P) { let base = a; print(base + b.age + b.f(1)) }\n")
        # The position of each name and how many times it appears.
        for name, (line, column, uses) in {
            "field": (1, 12, 5), "function field": (1, 22, 3), "function": (2, 4, 2), "type": (1, 8, 5), "global": (5, 5, 2),
            "parameter": (6, 34, 2), "hidden": (10, 32, 2), "function value": (4, 5, 3),
        }.items():
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                folder = Path(directory).resolve()
                changes = {folder / path.name: edits for path, edits in
                           self.rename(folder / "main.mini", source, line, column).items()}
                self.assertEqual(sum(map(len, changes.values())), uses)
                self.check_renamed(folder, {"main": source}, changes)

    def test_names_of_methods_in_every_file(self):
        files = {"contas": """struct Conta { dono: string; saldo: int = 0
fn mais(conta, valor: int, nota: string = "x") -> Conta { conta.saldo += valor; return conta }
fn ver(conta) -> string { return conta.mais(0).dono + conta.mais(valor: 1, nota: "k").dono }
}
enum Cor { Verde, Azul(tom: int); fn nome(cor) -> string { return "c" }; fn eu(cor) -> Cor { return cor } }
struct Outra { x: int; fn ver(o) -> int { return o.x } }
""", "main": """import contas as m
let c = m.Conta("b")
print(c.mais(1).mais(valor: 3).ver())
print(m.Cor.Verde.eu().nome() + m.Cor.Azul(1).nome())
struct O { ver: int; fn mais(o, valor: int) -> int { return o.ver + valor } }
print(O(1).mais(valor: 2))
let cs = [c, m.Conta("z")]
print(map(cs, fn(q) => q.mais(1, nota: "s").ver()))
print(m.Outra(1).ver())
"""}
        # The position of each name in the module and how many times it appears in each file.
        for name, (line, column, *uses) in {
            "method": (2, 4, 3, 3), "used once": (3, 4, 1, 2), "same name": (6, 27, 1, 1), "method of an enum": (5, 38, 1, 2),
            "argument": (2, 16, 3, 1), "optional argument": (2, 28, 2, 1), "receiver": (2, 9, 3, 0), "field": (1, 30, 2, 0),
        }.items():
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                folder = Path(directory).resolve()
                for file, text in files.items():
                    (folder / f"{file}.mini").write_text(text, encoding="utf-8")
                changes = self.rename(folder / "contas.mini", files["contas"], line, column)
                self.assertEqual([len(changes.get(folder / f"{file}.mini", ())) for file in files], uses)
                self.check_renamed(folder, files, changes)

    def test_completion_after_a_dot(self):
        source = ("struct P { x: int; fn soma(p, n: int) -> int { return p.x + n } }\nenum E { A, B; fn nome(e) -> int { return 1 } }\n"
                  "let p = P(1)\nlet e = E.A\n")
        path = Path(tempfile.gettempdir()).resolve() / "vazio-mini" / "main.mini"
        for end, names in {"p.": ["soma", "x"], "print(p.so": ["soma", "x"], "let z = E.": ["A", "B"], "e.": ["nome"],
                           "nada.": [], "P.": [], "fn f(q: P) { print(q.x) }; p.": ["soma", "x"]}.items():
            with self.subTest(end=end):
                self.assertEqual(self.complete(path, source + end), names)

    def test_completion_by_the_type_of_the_value(self):
        source = ("struct N { nome: string, v: int }\nstruct G[T] { t: T; fn eu(g) -> T { return g.t } }\n"
                  "enum E { A, B(n: int); fn txt(e) -> string { return \"\" } }\nlet ns = [N(\"a\", 1)]\nlet o = Some(ns[0])\nlet e = E.A\n")
        fields = ["nome", "v"]
        cases = {
            "for n in ns {\n    n.": fields, "for i, n in ns {\n    if n.": fields, "ns[0].": fields, "ns[0].no": fields,
            "let n = ns[0]\nprint(n.": fields, "unwrap(Some(ns[0])).": fields, "map(ns, fn(n: N) => n.": fields,
            "match o { Some(n) {\n    n.": fields, "match o { Some(n) if n.": fields, "match o { Some(n) if n.v > 1 and n.": fields, "match e { B(n) { } A {\n    e.": ["txt"], "E.A.": ["txt"], "G(ns[0]).": ["eu", "t"],
            "G(ns[0]).eu().": fields, "fn f(xs: list[N]) {\n    for x in xs {\n        let y = x.": fields, "if ns[0].v == ns[0].": fields,
            'print("("); print(ns[0].': fields, 'let x: int = "a"\nns[0].': fields, "import nada\nns[0].": fields,
            "ns.": [], "5.": [], "let y = 1.": [], "e.txt().": [], 'print("fim.': [], "ns[": None,
        }
        path = Path(tempfile.gettempdir()).resolve() / "vazio-mini" / "main.mini"
        for end, names in cases.items():
            with self.subTest(end=end):
                if names is None:
                    self.assertIn("ns", self.complete(path, source + end))
                else:
                    self.assertEqual(self.complete(path, source + end), names)

    def test_completion_with_types_of_modules(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory).resolve()
            (folder / "geo.mini").write_text("struct P { x: int; fn soma(p) -> int { return p.x } }\nenum Cor { Azul, Verde }\n"
                                             "fn novo() -> P { return P(1) }", encoding="utf-8")
            for end, names in {"geo.": ["Cor", "P", "novo"], "geo.Cor.": ["Azul", "Verde"], "geo.novo().": ["soma", "x"],
                               "let p = geo.novo()\np.": ["soma", "x"], "for p in [geo.P(1)] {\n    p.": ["soma", "x"]}.items():
                with self.subTest(end=end):
                    self.assertEqual(self.complete(folder / "main.mini", "import geo\n" + end), names)

    def test_generic_types(self):
        source = ("struct P[T] { x: T; xs: list[P[T]] = []; fn eu(p) -> P[T] { return p } }\nstruct Q { n: int }\n"
                  "let p: P[Q] = P(Q(1))\nlet y = p.eu().x\nprint(y.n)\nprint(p.eu().x.n)\nprint(p.xs[0].x.n)\n")
        path = Path(tempfile.gettempdir()).resolve() / "vazio-mini" / "main.mini"
        self.assertEqual(self.complete(path, source + "p."), ["eu", "x", "xs"])
        self.assertEqual(self.complete(path, source + "y."), ["n"])
        self.assertEqual(len(self.rename(path, source, 2, 12)[path]), 4)
        self.assertEqual(len(self.rename(path, source, 1, 8)[path]), 5)

    def test_structures_apart(self):
        source = ("struct Q { n: int }\nstruct P[T] { x: T, q: Q; fn eu(p) -> P[T] { return p } }\nlet P(a, b) = P(Q(1), Q(2))\n"
                  "for i, P(_, c) in [P(1, Q(3))] { print(c.n) }\nprint(b.n)\n")
        path = Path(tempfile.gettempdir()).resolve() / "vazio-mini" / "main.mini"
        self.assertEqual(self.complete(path, source + "b."), ["n"])
        self.assertEqual(len(self.rename(path, source, 1, 12)[path]), 3)
        self.assertEqual(len(self.rename(path, source, 2, 8)[path]), 6)
        self.assertEqual(len(self.rename(path, source, 3, 10)[path]), 2)

    def test_tuples(self):
        source = ("struct Q { n: int }\nfn f() -> (Q, int) { return (Q(1), 2) }\nlet (a, b) = f()\nlet t = (Q(1), a)\n"
                  "print(a.n + t[1].n)\nfor (x, _) in [(Q(1), 1)] { print(x.n) }\nmatch t { (y, _) { print(y.n) } }\n")
        path = Path(tempfile.gettempdir()).resolve() / "vazio-mini" / "main.mini"
        for end, names in {"a.": ["n"], "t[0].": ["n"], "f()[0].": ["n"], "t.": [], "let (c, d) = t\nd.": ["n"]}.items():
            with self.subTest(end=end):
                self.assertEqual(self.complete(path, source + end), names)
        self.assertEqual(len(self.rename(path, source, 1, 12)[path]), 5)
        self.assertEqual(len(self.rename(path, source, 1, 8)[path]), 5)
        self.assertEqual(len(self.rename(path, source, 3, 6)[path]), 3)
        self.assertEqual([symbol.name for symbol in Symbols(source).all if symbol.name.startswith("(")], [])

    def test_list_loops(self):
        source = "struct P { x: int }\nlet x = [P(1)]\nlet ys = [x.x + 1 for x in x if x.x > 0]\nlet ps = {p.x: p for p in x}\nprint(ps[1].x)\n"
        path = Path(tempfile.gettempdir()).resolve() / "vazio-mini" / "main.mini"
        for column, places in ((10, [(2, 10), (2, 22), (2, 32)]), (27, [(1, 4), (2, 27), (3, 26)]),
                               (12, [(0, 11), (2, 12), (2, 34), (3, 12), (4, 12)])):
            edits = self.rename(path, source, 3, column + 1)[path]
            self.assertEqual(sorted((e["range"]["start"]["line"], e["range"]["start"]["character"]) for e in edits), places)

    def test_rename_loop(self):
        source = "let a = 1\na: for x in [a] {\n    while true { if x == a { break a }; continue a }\n}\n"
        path = Path(tempfile.gettempdir()).resolve() / "vazio-mini" / "main.mini"
        for line, column in ((2, 1), (3, 36), (3, 50)):
            edits = self.rename(path, source, line, column)[path]
            places = sorted((e["range"]["start"]["line"], e["range"]["start"]["character"]) for e in edits)
            self.assertEqual(places, [(1, 0), (2, 35), (2, 49)])
        self.assertEqual(len(self.rename(path, source, 1, 5)[path]), 3)

    def test_uncertain_field_is_not_renamed(self):
        source = "struct P { x: int }\nlet p = nada(1)\nprint(p.x)\n"
        with self.assertRaisesRegex(ValueError, "não pode ser renomeado com segurança"):
            self.rename(Path(tempfile.gettempdir()).resolve() / "vazio-mini" / "main.mini", source, 1, 12)

    def rename(self, path, source, line, column):
        server, document = lsp.Server(), {"uri": path.as_uri()}
        with patch.object(lsp, "send"):
            server.opened({"textDocument": {**document, "text": source}})
        found = server.rename({"textDocument": document, "position": {"line": line - 1, "character": column - 1},
                               "newName": "novo_nome"})
        return {lsp.path_for(uri): edits for uri, edits in found["changes"].items()}

    def assert_renames(self, folder, files, cases):
        """Rename what is at each place and check how many edits each file gets."""
        for name, text in files.items():
            (folder / f"{name}.mini").write_text(text, encoding="utf-8")
        for (name, line, column), expected in cases.items():
            with self.subTest(file=name, line=line, column=column):
                changes = self.rename(folder / f"{name}.mini", files[name], line, column)
                self.assertEqual({path.stem: len(edits) for path, edits in changes.items()}, expected)
                self.check_renamed(folder, files, changes)

    def check_renamed(self, folder, files, changes):
        """Check that the project still has no errors after the edits."""
        with tempfile.TemporaryDirectory() as directory:
            for name, text in files.items():
                edits = changes.get(folder / f"{name}.mini", [])
                for edit in sorted(edits, key=lambda e: (e["range"]["start"]["line"], -e["range"]["start"]["character"])):
                    text = apply_changes(text, [{"range": edit["range"], "text": edit["newText"]}])
                Path(directory, f"{name}.mini").write_text(text, encoding="utf-8")
            self.assertEqual(diagnostics(Path(directory, "main.mini").as_uri(), text), [])

    def test_lsp_session_completion_rename_and_close(self):
        with tempfile.TemporaryDirectory() as directory:
            uri = (Path(directory) / "main.mini").as_uri()
            source = "let value: int = 1\nprint(value)\n"
            document = {"uri": uri}
            position = {"line": 1, "character": 7}
            messages = [
                {"id": 1, "method": "initialize"},
                {"method": "textDocument/didOpen", "params": {"textDocument": {**document, "text": source}}},
                {"id": 2, "method": "textDocument/completion", "params": {"textDocument": document, "position": position}},
                {"id": 3, "method": "textDocument/rename", "params": {"textDocument": document, "position": position, "newName": "other"}},
                {"method": "textDocument/didClose", "params": {"textDocument": document}},
                {"method": "exit"},
            ]
            with patch.object(lsp, "receive", side_effect=messages), patch.object(lsp, "send") as send:
                lsp.serve()
            responses = {call.args[0]["id"]: call.args[0] for call in send.call_args_list if "id" in call.args[0]}
            self.assertIn("value", [item["label"] for item in responses[2]["result"]])
            key = lsp.path_for(uri).resolve().as_uri()
            self.assertEqual(len(responses[3]["result"]["changes"][key]), 2)
