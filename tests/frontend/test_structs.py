"""Struct values, bytecode and type errors."""
import tempfile
import unittest
from pathlib import Path

from mini_runtime.bytecode.format import load, save
from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.semantics.checker import check
from tests.support import output


class StructTests(unittest.TestCase):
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
