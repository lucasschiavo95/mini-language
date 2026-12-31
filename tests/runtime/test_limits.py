"""Limits on work, depth and value sizes."""
import contextlib
import io
import unittest

from mini_runtime.runtime.depth import MAX_DEPTH
from mini_runtime.runtime.limits import Limits
from mini_runtime.runtime.vm import execute
from mini_runtime.tooling.runner import guarded, prepare
from tests.support import capture


class LimitTests(unittest.TestCase):
    def test_limits_apply_to_range_and_total_work(self):
        with self.assertRaisesRegex(ValueError, "range excede"):
            execute(prepare("print(range(4))", ".", typed=True), limits=Limits(max_range=3))
        source = 'fn f(x: int) -> int { return x + 1 }; let t = spawn("f", 2); print(join_task(t))'
        with self.assertRaisesRegex(ValueError, "Limite de instruções"):
            execute(prepare(source, ".", typed=True), limits=Limits(max_steps=12))
        self.assertEqual(capture(prepare(source, ".", typed=True), limits=Limits(max_steps=100)), "3\n")

    def test_default_allows_ordinary_work(self):
        source = "let n = 0; for i in range(30000) { n += i }; print(n)"  # More than 100 thousand instructions.
        self.assertEqual(capture(prepare(source, ".", typed=True)), "449985000\n")

    def test_exhausted_memory_is_an_error(self):
        def exhaust():
            raise MemoryError

        with contextlib.redirect_stderr(io.StringIO()) as errors:
            self.assertEqual(guarded(exhaust), 1)
        self.assertEqual(errors.getvalue(), "Erro: memória insuficiente\n")

    def test_depth_and_invalid_limits(self):
        source = "fn f(n: int) -> int { if n == 0 { return 0 }; return f(n - 1) }; print(f(8))"
        with self.assertRaisesRegex(ValueError, "Limite de chamadas"):
            execute(prepare(source, ".", typed=True), limits=Limits(max_depth=3))
        for options in ({"max_steps": 0}, {"max_depth": MAX_DEPTH + 1}, {"max_tasks": 0},
                        {"max_workers": 0}, {"max_range": 0}, {"shutdown_timeout": -1}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                Limits(**options)

    def test_large_products_are_out_of_range(self):
        for source in ("9223372036854775807 * 2", "9223372036854775807 * 9223372036854775807"):
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, "inteiro fora do intervalo de 64 bits"):
                execute(prepare(f"let n = 1; print(n * {source})", ".", typed=True))

    def test_runtime_value_limits(self):
        cases = [
            ('let s = "abcd"; print(s + s)', Limits(max_string_length=6)),
            ("let n = 15; print(n * n)", Limits(max_int_bits=6)),
            ("let xs = [1, 2]; append(xs, 3)", Limits(max_collection_items=2)),
            ('let d = {"a": 1}; d["b"] = 2', Limits(max_collection_items=1)),
        ]
        for source, limits in cases:
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, "Limite de tamanho"):
                execute(prepare(source, ".", typed=True), limits=limits)
