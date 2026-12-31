"""Generated C source."""
import unittest

from mini_runtime.frontend.compiler import parse_source
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.native.generator import emit_c


class GenerationTests(unittest.TestCase):
    def test_native_generation(self):
        source = "fn dobro(x: int) -> int { return x * 2 }; let n = 3; print(dobro(n))"
        c = emit_c(parse_source(source))
        self.assertIn("mul_i(", c)
        self.assertIn("int main(", c)
        self.assertIn("fn_0(", c)

    def test_native_strings(self):
        c = emit_c(parse_source('let nome: string = "Ana"; print("Olá " + nome); print(len(nome))'))
        self.assertIn("text_add(", c)
        self.assertIn("text_len(", c)

    def test_native_rejects_unsupported_types(self):
        with self.assertRaises(ValueError):
            emit_c(parse_source('print(http_get("a"))'))

    def test_task_and_endless_types_are_refused(self):
        for source, message in {
            "fn f(x: int) -> int { return x }; fn g(t: Task[int]) { print(1) }; g(spawn(\"f\", 1))": r"Task\[int\]",
            "fn f[T](x: T, n: int) -> int { return if n == 0 { 0 } else { f([x], n - 1) } }; print(f(1, 2))": "tipos cada vez maiores",
            "fn f[T]() -> fn(T) -> T { return fn(x: T) => x }; f()": "Tipo genérico não inferido em f: T",
        }.items():
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, message):
                emit_c(parse_source(source))

    def test_generic_types_share_one_structure(self):
        code = emit_c(parse_source("struct P[T] { x: T }; print(P(1)); print(P(\"a\")); print(P(1) == P(2))"))
        self.assertEqual(code.count("struct type_P {"), 1)
        self.assertIn("MiniValue f_x;", code)

    def test_loops_and_named_arguments(self):
        code = emit_c(parse_source("fn f(a: int, b: int) -> int { return a + b }; "
                                   "for n in range(3) { if n == 1 { continue }; print(f(b: n, a: 1)) }"))
        self.assertIn("for (volatile int64_t", code)
        self.assertIn("continue;", code)

    def test_what_c_cannot_do_has_a_position(self):
        task = "fn f(x: int) -> int { return x }\n"
        for source, place in {task + 'print(parallel_map("f", [1]))': "Linha 2, coluna 7: Função não suportada",
                              task + 'let t = spawn("f", 1)': "Linha 2, coluna 1: Tipo não suportado",
                              "print(1)\nfn g(t: Task[int]) { print(1) }": "Linha 2, coluna 1: Tipo não suportado"}.items():
            with self.subTest(source=source), self.assertRaisesRegex(SourceError, place):
                emit_c(parse_source(source))

    def test_optional_parts_of_the_runtime(self):
        plain = emit_c(parse_source("print(1)"))
        for part, sources in {"regex_search": ('print(regex_test("a", "a"))', 'print(map(["a"], fn(s) => regex_find_all(s, "a")))'),
                              "program_arguments": ("print(args())", 'eprint("a")'), "option_valid": ('print(has_flag(["a"], "a"))',),
                              "folder_names": ('print(list_dir("a"))', 'print(map(["a"], path_name))'),
                              "json_read": ('print(json_parse("1"))', 'let xs: list[json] = []; print(xs)', 'let xs: list[json] = []; print(xs == xs)', 'let j: json = {"a": 1}', 'print(map([1], to_json))'),
                              "date_text": ("print(now_utc())", 'log_info("a")', 'print(map(["a"], fn(d) => date_add_days(d, 1)))'),
                              "process_run": ('print(run_process(["a"]))', 'print(map([["a"]], run_process))'),
                              "environment_value": ('print(env("A"))',),
                              "text_case": ('print(upper("a"))', 'print(map(["a"], lower))'),
                              "errno.h": ('print(file_exists("a"))', 'fn f() { print(read_text("a")) }; f()')}.items():
            self.assertNotIn(part, plain)
            for source in sources:
                with self.subTest(source=source):
                    self.assertIn(part, emit_c(parse_source(source)))
