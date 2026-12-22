"""Saving, loading and checking bytecode files."""
import tempfile
import unittest
from pathlib import Path

from mini_runtime.bytecode.format import load, save
from mini_runtime.frontend.compiler import Code, Compiler, parse_source
from mini_runtime.semantics.checker import check
from tests.support import output


class FormatTests(unittest.TestCase):
    def test_bytecode_roundtrip(self):
        nodes = parse_source("fn dobro(x: int) -> int { return x * 2 }; print(dobro(7))")
        check(nodes)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "programa.mbc"
            save(path, Compiler().program(nodes), typed=True)
            self.assertEqual(output(load(path)), ["14"])

    def test_invalid_bytecode(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.mbc"
            path.write_text('{"format":"Mini","version":999}', encoding="utf-8")
            with self.assertRaises(ValueError):
                load(path)

    def test_roundtrip(self):
        source = """
fn id[T](x: T) -> T {
    let y: T = x
    return y
}
let d: dict[string, int] = {"a": 7}
print(id(d["a"]))
"""
        nodes = parse_source(source)
        check(nodes)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "generics.mbc"
            save(path, Compiler().program(nodes), typed=True)
            self.assertEqual(output(load(path)), ["7"])

    def test_compiled_control_flow_roundtrip(self):
        source = """
fn f(n: int) -> int {
    for i in range(n) {
        if i == 2 { return i }
        if i == 1 { continue }
    }
    return 0
}
let n = 0
while n < 4 {
    n = n + 1
    if n == 3 { break }
}
print(f(n))
"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.mbc"
            save(path, Compiler().program(parse_source(source)))
            self.assertTrue(load(path))

    def test_reject_invalid_control_flow(self):
        cases = [
            [("POP",)],
            [("LEAVE",)],
            [("ITER_END",)],
            [("UNWIND", 1000000000)],
            [("PUSH", True), ("JUMP_IF_FALSE", 3), ("PUSH", 1)],
            [("RETURN",)],
            [("JUMP", 9)],
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.mbc"
            for instructions in cases:
                with self.subTest(instructions=instructions):
                    code = Code()
                    code.extend(instructions)
                    code.locations = [None] * len(code)
                    save(path, code)
                    with self.assertRaises(ValueError):
                        load(path)
