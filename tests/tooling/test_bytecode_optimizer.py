import unittest

from mini_runtime.frontend.compiler import parse_source, Compiler
from mini_runtime.tooling.bytecode_optimizer import optimize_code
from mini_runtime.tooling.bytecode_verifier import verify
from tests.tooling.test_toolchain import output


class BytecodeOptimizerTests(unittest.TestCase):
    def test_relocation_and_nested_functions(self):
        source = """
fn f(n: int) -> int {
    try {
        if n > 1 { return (2 + 3) * n }
        return 1 + 2
    } finally { print(9) }
}
for n in range(4) {
    try { if n == 2 { continue }; print(f(n)) }
    finally { print(8) }
}
"""
        original = Compiler().program(parse_source(source))
        optimized = optimize_code(original)
        verify(optimized)
        self.assertEqual(output(original), output(optimized))
        self.assertLess(len(optimized[0][2].code[0][1]), len(original[0][2].code[0][1]))

    def test_errors_remain_at_runtime(self):
        code = Compiler().program(parse_source("print(1 / 0)"))
        for variant in (code, optimize_code(code)):
            with self.assertRaisesRegex(ValueError, "divisão por zero"):
                output(variant)

    def test_jump_into_sequence_is_preserved(self):
        from mini_runtime.frontend.compiler import Code
        code = Code()
        code.extend([("PUSH", True), ("JUMP_IF_FALSE", 4), ("PUSH", 1), ("JUMP", 5),
                     ("PUSH", 2), ("PRINT",)])
        code.locations.extend([None] * len(code))
        optimized = optimize_code(code)
        verify(optimized)
        self.assertEqual(output(code), output(optimized))
