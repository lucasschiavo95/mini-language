import tempfile
import unittest
from pathlib import Path

from mini_runtime.tooling.bytecode import load, save
from mini_runtime.semantics.checker import check
from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.tooling.native import emit_c
from tests.tooling.test_toolchain import output


class AdvancedTests(unittest.TestCase):
    def test_structs(self):
        nodes = parse_source('struct Pessoa { nome: string; idade: int }; '
                             'let p: Pessoa = Pessoa("Ana", 25); print(p.nome); print(p.idade)')
        check(nodes)
        code = Compiler().program(nodes)
        self.assertEqual(output(code), ["Ana", "25"])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "struct.mbc"
            save(path, code)
            self.assertEqual(output(load(path)), ["Ana", "25"])

    def test_struct_type_errors(self):
        for source in ('struct P { idade: int }; let p = P(true)',
                       'struct P { idade: int }; print(P(1).missing)',
                       'let x: Inexistente = 1'):
            with self.subTest(source=source):
                with self.assertRaises(ValueError):
                    check(parse_source(source))

    def test_native_generation(self):
        source = "fn dobro(x: int) -> int { return x * 2 }; let n = 3; print(dobro(n))"
        c = emit_c(parse_source(source))
        self.assertIn("mul_i(", c)
        self.assertIn("int main(void)", c)
        self.assertIn("fn_0(", c)

    def test_native_strings(self):
        c = emit_c(parse_source('let nome: string = "Ana"; print("Olá " + nome); print(len(nome))'))
        self.assertIn("text_add(", c)
        self.assertIn("text_len(", c)

    def test_native_rejects_unsupported_types(self):
        with self.assertRaises(ValueError):
            emit_c(parse_source('print(json_parse("{}"))'))



