"""Generated C source."""
import unittest

from mini_runtime.frontend.compiler import parse_source
from mini_runtime.native.generator import emit_c


class GenerationTests(unittest.TestCase):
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

    def test_loops_and_named_arguments(self):
        code = emit_c(parse_source("fn f(a: int, b: int) -> int { return a + b }; "
                                   "for n in range(3) { if n == 1 { continue }; print(f(b: n, a: 1)) }"))
        self.assertIn("for (volatile int64_t", code)
        self.assertIn("continue;", code)
