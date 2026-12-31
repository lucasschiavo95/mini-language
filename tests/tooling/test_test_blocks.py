"""Test blocks and the mini test command."""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from mini_runtime.bytecode.format import encode
from mini_runtime.editor.lsp import diagnostics
from mini_runtime.editor.symbols import Symbols
from mini_runtime.frontend.compiler import parse_source
from mini_runtime.frontend.modules import link
from mini_runtime.native.generator import emit_c
from mini_runtime.runtime.limits import Budget, Limits
from mini_runtime.semantics.checker import check
from mini_runtime.tooling.repl import Session
from mini_runtime.tooling.runner import prepare
from mini_runtime.tooling.testing import run_tests
from tests.support import output

LIMITS = Limits()


class TestBlockTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def report(self, path=None, limits=LIMITS):
        """Return the exit status and the lines printed, with only the name of each file."""
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            status = run_tests(path or self.root, limits)
        return status, printed.getvalue().replace(f"{self.root.resolve()}", "").replace(f"{self.root}", "").replace("\\", "/").splitlines()

    def test_each_block_has_its_own_variables(self):
        self.write("a.mini", """let xs = [1]; let n = 0; print("programa")
test "muda" { append(xs, 2); n = 5; assert(len(xs) == 2); assert(n == 5) }
test "não vê a mudança" { assert(xs == [1]); assert(n == 0) }
fn dobro(x: int) -> int { return x * 2 }
test "tarefa" { assert(join_task(spawn("dobro", 4)) == 8); return }
""")
        self.assertEqual(self.report(), (0, ["programa", 'OK /a.mini: "muda"', 'OK /a.mini: "não vê a mudança"',
                                             'OK /a.mini: "tarefa"', "3/3 testes passaram"]))

    def test_failures_show_the_place_and_the_values(self):
        path = self.write("a.mini", """fn igual(a: int, b: int) { assert(a == b) }
test "valores" { assert("a" + "b" == "ação") }
test "função" { igual(1, 2) }
test "sem comparação" { assert(1 == 1 and false) }
test "erro" { fail("motivo") }
test "saída" { exit(3) }
test "ordem" { let xs = [3]; assert(remove(xs, 0) < len(xs)) }
test "longo" { assert(repeat("a", 5000) == "b") }
test "passa" { assert(true != false); assert(1 in [1]) }""")
        status, lines = self.report(path)
        self.assertEqual(status, 1)
        self.assertEqual(lines[:5], ['FALHOU /a.mini: "valores"', "  Linha 2, coluna 18: Falha de assert",
                                     '    test "valores" { assert("a" + "b" == "ação") }', "                     ^^^^^^",
                                     "  valores: 'ab' == 'ação'"])
        text = "\n".join(lines)
        for expected in ("em igual (linha 3, coluna 17)", "valores: 1 == 2", "Linha 5, coluna 15: motivo", "  exit(3)",
                         "valores: 3 < 0", "aaa … aaa", 'OK /a.mini: "passa"', "1/8 testes passaram"):
            self.assertIn(expected, text)
        self.assertEqual(text.count("valores: "), 4)
        self.assertLess(max(map(len, lines)), 300)

    def test_files_that_have_tests(self):
        self.write("sub/util.mini", 'const n = 2; fn f() -> int { return n }\ntest "f" { assert(f() == 2) }')
        self.write("sub/usa.mini", 'import util\ntest "importa" { assert(util.f() == util.n) }')
        self.write("test_velho.mini", "assert(1 == 1)")
        self.write("programa.mini", 'print("não roda"); print("use test \\"nome\\"")')
        self.write("quebrado.mini", "let = 1")
        self.write("mini_packages/p.mini", 'test "do pacote" { fail("não") }')
        self.write("tipos.mini", 'test "a" { let x: int = "b" }\ntest "b" { }')
        self.write("sai.mini", 'exit(0)\ntest "a" { }')
        status, lines = self.report()
        self.assertEqual(status, 1)
        self.assertEqual([line for line in lines if line.startswith(("OK", "FALHOU"))],
                         ["FALHOU /sai.mini", 'OK /sub/usa.mini: "importa"', 'OK /sub/util.mini: "f"', "OK /test_velho.mini",
                          "FALHOU /tipos.mini"])
        self.assertIn("  o programa chamou exit antes dos testes", lines)
        self.assertEqual(lines[-1], "3/5 testes passaram")
        for path in (self.root / "programa.mini", self.root / "mini_packages"):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "Nenhum teste encontrado"):
                self.report(path)
        for name, message in (("nada.mini", "não encontrado"), ("a.mbc", "o bytecode não guarda os testes")):
            if name.endswith(".mbc"):
                self.write(name, "")
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, message):
                self.report(self.root / name)

    def test_limits_apply_to_each_block(self):
        self.write("a.mini", 'test "sem fim" { while true { } }\ntest "curto" { for i in range(300) { } }\ntest "outro" { for i in range(300) { } }')
        status, lines = self.report(limits=Limits(max_steps=3000))
        self.assertEqual((status, lines[-3:]), (1, ['OK /a.mini: "curto"', 'OK /a.mini: "outro"', "2/3 testes passaram"]))

    def test_programs_do_not_keep_their_tests(self):
        plain = "fn f() -> int { return 1 }\nlet test = f()\nprint(test)\n"
        source = plain + 'test "a" { assert(f() == 2) }\ntest "tipo" { let x: int = "b" }\n'
        for typed in (False, True):
            self.assertEqual(encode(prepare(source, self.root, typed=typed)), encode(prepare(plain, self.root, typed=typed)))
        self.assertEqual(output(prepare(source, self.root, typed=True)), ["1"])
        self.assertEqual(emit_c(link(parse_source(source), self.root)), emit_c(link(parse_source(plain), self.root)))
        # The message that catch receives is the same in a test and in the program.
        self.write("a.mini", 'let m = ""\ntry { assert(1 == 2) } catch e { m = e }\ntest "mensagem" { assert(m == "Linha 2, coluna 7: Falha de assert") }')
        self.assertEqual(self.report()[0], 0)

    def test_errors(self):
        cases = {'test "a" { }; test "a" { }': "já existe um teste com o nome a", 'if true { test "a" { } }': "nível principal",
                 'test "a" { test "b" { } }': "nível principal", 'test "" { }': "dê ao teste um nome", 'test $"{1}" { }': "dê ao teste um nome",
                 "test nome { }": 'use test "nome"', 'describe "x" { }': 'use test "nome"', 'test "a" { return 1 }': "um teste não retorna valor",
                 'test "a" { parse_int("1")? }': r"use unwrap\(valor\)", 'test "a" { assertEqual(1, 1) }': r"use assert\(a == b\)",
                 'test "a" { x }': "não declarada: x", 'test "a" { let f = fn() { return 1? } }': "exige Result ou Option"}
        for source, message in cases.items():
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, message):
                check(link(parse_source(source), self.root, tests=True))
        with self.assertRaisesRegex(ValueError, "rodam com mini test"):
            Session(True, False, Budget(LIMITS)).run('test "a" { }')

    def test_editor_checks_the_blocks(self):
        path = self.write("a.mini", 'fn soma(a: int) -> int { return a }\ntest "soma" { let total = 1; print(total + soma("x")) }')
        source = path.read_text(encoding="utf-8")
        self.assertEqual([item["range"]["start"] for item in diagnostics(path.as_uri(), source)], [{"line": 1, "character": 48}])
        symbols = Symbols(source)
        self.assertEqual(symbols.at((2, 44)).name, "soma")
        self.assertNotIn('"soma"', symbols.visible((1, 1)))
        self.assertIn("total", [symbol.name for symbol in symbols.references.values()])


if __name__ == "__main__":
    unittest.main()
