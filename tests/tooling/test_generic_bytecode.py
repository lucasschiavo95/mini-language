import tempfile
import unittest
from pathlib import Path

from mini_runtime.tooling.bytecode import load, save
from mini_runtime.semantics.checker import check
from mini_runtime.frontend.compiler import Compiler, parse_source
from tests.tooling.test_toolchain import output


class GenericBytecodeTests(unittest.TestCase):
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

