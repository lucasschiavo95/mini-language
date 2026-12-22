"""Error positions, suggestions and rendering."""
import tempfile
import unittest
from pathlib import Path

from mini_runtime.frontend.compiler import parse_source
from mini_runtime.frontend.diagnostics import render, SourceError
from mini_runtime.frontend.lexer import Token
from mini_runtime.semantics.checker import check, diagnose
from mini_runtime.tooling.runner import prepare


class DiagnosticTests(unittest.TestCase):
    def test_builtin_typo(self):
        with self.assertRaisesRegex(ValueError, "starts_with"):
            prepare('print(starts_wth("abc", "a"))', ".", typed=True)

    def test_field_typo(self):
        with self.assertRaisesRegex(ValueError, "nome"):
            prepare('struct Pessoa { nome: string }; let p = Pessoa("Ana"); print(p.nmoe)', ".", typed=True)

    def test_type_typo(self):
        with self.assertRaisesRegex(ValueError, "string"):
            prepare('let nome: strng = "Ana"', ".", typed=True)

    def test_wide_characters_align_caret(self):
        error = SourceError("erro", Token("NAME", "x", 1, 3))
        self.assertTrue(render(error, "界 x").endswith("\n     ^"))

    def test_declarations_inside_blocks_are_rejected(self):
        for declaration in ("import m", "struct Q { a: int }", "fn g() -> int { return 1 }",
                            'extern fn h(x: int) -> int from "x"'):
            for block in ("if true { %s }", "fn f() -> int { %s; return 1 }", "try { %s } catch e { }"):
                with self.subTest(declaration=declaration, block=block), \
                        self.assertRaisesRegex(SourceError, "nível principal"):
                    parse_source(block % declaration)

    def test_operator_errors_name_the_types(self):
        for source, message in (('print(1 < "a")', "< não aceita int e string"),
                                ('print("a" * 2)', r"\* não aceita string e int")):
            with self.subTest(source=source), self.assertRaisesRegex(SourceError, message):
                check(parse_source(source))

    def test_incomplete_types_do_not_stop_the_diagnosis(self):
        errors = diagnose(parse_source("struct Box { items: list }; let b = Box([1]); print(ausente)"))
        self.assertIn("quantidade incorreta de tipos em list", str(errors[0]))

    def test_long_lines_are_cut_around_the_error(self):
        line = "a" * 500 + "ERRO" + "b" * 500
        for column, value in ((501, "ERRO"), (1, "aaaa"), (1001, "bbbb")):
            with self.subTest(column=column):
                _, text, caret = render(SourceError("erro", Token("NAME", value, 1, column)), line).split("\n")
                self.assertLess(len(text), 130)
                self.assertEqual(text[caret.index("^"):caret.rindex("^") + 1], value)

    def test_eof_after_newline_shows_empty_line(self):
        error = SourceError("fim inesperado", Token("EOF", "", 2, 1))
        self.assertTrue(render(error, "let x =\n").endswith("\n  \n  ^"))

    def test_independent_signatures_and_fields(self):
        nodes = parse_source("""
struct Point { x: inteiro; y: booleano }
fn a(x: inexistente) -> int { return 1 }
fn b(x: desconhecido) -> int { return 2 }
""")
        errors = diagnose(nodes)
        self.assertEqual(len(errors), 4)
        self.assertTrue(all("tipo desconhecido" in str(error) for error in errors))
        with self.assertRaises(SourceError):
            check(nodes)

    def test_diagnostic_source_and_suggestion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            module = root / "mathmod.mini"
            module.write_text("fn f() -> int { let total = 2; return totla }", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "total") as error:
                prepare("import mathmod; print(mathmod.f())", root, typed=True)
            import os
            self.assertIn(os.path.normcase(str(module.resolve())), os.path.normcase(str(error.exception)))

    def test_multiple_diagnostics(self):
        source = 'let a: int = "x"\nlet b: bool = 4\n'
        errors = diagnose(parse_source(source))
        self.assertEqual(len(errors), 2)
        self.assertIn("parse_int", str(errors[0]))
        from mini_runtime.editor.lsp import diagnostics
        with tempfile.TemporaryDirectory() as tmp:
            uri = (Path(tmp) / "test.mini").resolve().as_uri()
            self.assertEqual(len(diagnostics(uri, source)), 2)
