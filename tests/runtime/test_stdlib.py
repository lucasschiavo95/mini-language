"""Standard library functions and their errors."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mini_runtime.frontend.compiler import parse_source
from mini_runtime.runtime.limits import Limits
from mini_runtime.runtime.policy.capabilities import Policy
from mini_runtime.runtime.stdlib import call
from mini_runtime.semantics.checker import check
from mini_runtime.tooling.runner import prepare
from tests.support import compile_typed, output, run, run_typed


class StandardLibraryTests(unittest.TestCase):
    def test_strings(self):
        self.assertEqual(run('let nome: string = "Ana"; print("Olá " + nome); print(nome[0])', True),
                         ["Olá Ana", "A"])
        self.assertEqual(run(r'print("a\nb")'), ["a", "b"])

    def test_lists(self):
        source = "let xs: list[int] = [2, 4]; print(xs[1]); print(len(xs))"
        self.assertEqual(run(source, True), ["4", "2"])
        self.assertEqual(run("let xs: list[list[int]] = [[], [3]]; print(xs[1][0])", True), ["3"])
        self.assertEqual(run("let xs: list[int] = []; print(len(xs))", True), ["0"])

    def test_logical_short_circuit(self):
        self.assertEqual(run("print(false and 1 / 0 > 0.0); print(true or 1 / 0 > 0.0); print(not false)", True),
                         ["false", "true", "true"])
        self.assertEqual(run("print(true or desconhecida)"), ["true"])

    def test_builtins(self):
        self.assertEqual(run('print(len("abc")); print(sqrt(9)); print(abs(-4))', True), ["3", "3.0", "4"])

    def test_static_errors(self):
        for source in ('let x: string = 1', 'let xs = [1, "a"]', 'print([1][false])',
                       'print(1 and true)', 'print(sqrt("x"))', 'let xs = []',
                       'let xs: list[int] = [true]', 'print("a" + 1)'):
            with self.subTest(source=source):
                with self.assertRaisesRegex(ValueError, "Linha 1, coluna"):
                    run(source, True)

    def test_runtime_errors_have_location(self):
        for source in ("print([1][4])", "print(sqrt(-1))", "print(1 / 0)", "print(true + 1)",
                       "let xs: list[int] = [false]"):
            with self.subTest(source=source):
                with self.assertRaisesRegex(ValueError, "Linha 1, coluna"):
                    run(source)

    def test_json(self):
        literal = json.dumps('{"n": 4}')
        source = (f'let r: Result[json, string] = json_parse({literal}); '
                  'let n: Option[int] = json_as_int(unwrap(json_get(unwrap(r), "n"))); '
                  'print(value_or(n, 0))')
        self.assertEqual(run_typed(source), ["4"])
        self.assertEqual(run_typed('print(is_ok(json_parse("invalid")))'), ["false"])

    def test_json_errors_name_the_place(self):
        for text, message in {
            "": "JSON inválido na linha 1, coluna 1: esperado um valor", "\ufeff1": "JSON inválido na linha 1, coluna 1: esperado um valor",
            "[1,\n x]": "JSON inválido na linha 2, coluna 2: esperado um valor", "[1 ,\n ]": "JSON inválido na linha 1, coluna 4: vírgula sobrando antes do fechamento",
            '{"é":1,}': "JSON inválido na linha 1, coluna 7: vírgula sobrando antes do fechamento", "{1}": "JSON inválido na linha 1, coluna 2: esperado um nome entre aspas duplas",
            '{"a"}': "JSON inválido na linha 1, coluna 5: esperado ':' depois do nome", "[1 2]": "JSON inválido na linha 1, coluna 4: esperado ',' ou o fechamento",
            "1 2": "JSON inválido na linha 1, coluna 3: texto depois do fim do valor", '["a]': "JSON inválido na linha 1, coluna 2: texto sem aspas de fechamento",
            '"\t"': "JSON inválido na linha 1, coluna 2: caractere de controle dentro de um texto", '"\\u1"': "JSON inválido na linha 1, coluna 3: \\u exige quatro dígitos hexadecimais",
            '["\\u00e9': "JSON inválido na linha 1, coluna 2: texto sem aspas de fechamento", '"\\ud83d\\u004': "JSON inválido na linha 1, coluna 9: \\u exige quatro dígitos hexadecimais",
            '"\\x"': "JSON inválido na linha 1, coluna 2: sequência de escape inválida", "NaN": "Constante JSON inválida: NaN",
            "1e999": "Número JSON fora do intervalo: 1e999", "9" * 5000: "Número JSON com dígitos demais", "[" * 501 + "]" * 501: "JSON excede a profundidade máxima",
            '"\\ud800"': "JSON com metade de um caractere Unicode", '"\\ude00\\ud83d"': "JSON com metade de um caractere Unicode",
        }.items():
            with self.subTest(text=text[:20]):
                self.assertEqual(run_typed(f"print(unwrap_err(json_parse({json.dumps(text)})))"), [message])
        for text in ("[" * 500 + "]" * 500, '"' + "[" * 501 + '"', '["\\\\ud800", "\\ud83d\\ude00"]'):
            self.assertEqual(run_typed(f"print(is_ok(json_parse({json.dumps(text)})))"), ["true"])

    def test_json_readers(self):
        source = """fn le(texto: string) -> json { return unwrap(json_parse(texto)) }
for texto in ["[1, null]", "8", "2.5", "true", "null", "\\"8\\"", "{\\"b\\": 1, \\"a\\": 2}", "1e300"] {
    let v = le(texto); print((json_as_list(v), json_as_float(v), json_as_bool(v), json_keys(v)))
}
let lista = le("[1]"); let itens = unwrap(json_as_list(lista)); append(itens, lista); print(itens); print(lista)
print(json_as_float(le(repeat("9", 400)))); print(json_as_int(le("9223372036854775808"))); print(json_as_int(le("-9223372036854775808")))"""
        self.assertEqual(run_typed(source), [
            "(Some([1, null]), Nothing, Nothing, Nothing)", "(Nothing, Some(8.0), Nothing, Nothing)", "(Nothing, Some(2.5), Nothing, Nothing)",
            "(Nothing, Nothing, Some(True), Nothing)", "(Nothing, Nothing, Nothing, Nothing)", "(Nothing, Nothing, Nothing, Nothing)",
            "(Nothing, Nothing, Nothing, Some(['b', 'a']))", "(Nothing, Some(1e+300), Nothing, Nothing)",
            "[1, [1]]", "[1]", "Nothing", "Nothing", "Some(-9223372036854775808)"])
        self.assertEqual(run_typed("fn json_keys(x: int) -> int { return x + 1 }; print(json_keys(1))"), ["2"])
        with self.assertRaisesRegex(ValueError, "json_as_list exige json"):
            run_typed("print(json_as_list([1]))")

    def test_json_inside_other_values(self):
        source = """let um = unwrap(json_parse("[1]")); let sim = unwrap(json_parse("[true]")); let real = unwrap(json_parse("[1.0]"))
print([um]); print(json_stringify({"a": [um, sim]})); print(um == sim); print(um == real); print(um in [sim]); print([um] == [real])"""
        self.assertEqual(run_typed(source), ["[[1]]", '{"a": [[1], [true]]}', "false", "true", "false", "true"])

    def test_files_and_network_errors(self):
        self.assertEqual(run_typed('print(is_ok(http_get("file:///no")))'), ["false"])
        self.assertEqual(run_typed('print(is_ok(http_get("http://127.0.0.1:1/a b")))', Limits(policy=None)), ["false"])
        with tempfile.TemporaryDirectory() as tmp:
            path = json.dumps(str(Path(tmp) / "texto.txt"))
            policy = Policy(read=(tmp,), write=(tmp,))
            self.assertEqual(run_typed(f'write_text({path}, "oi"); print(unwrap(try_read_text({path})))',
                                 Limits(policy=policy)), ["oi"])

    def test_csv_and_options(self):
        rows = call("parse_csv", ['a,"b,c"\r\n1,"x""y"\r\n'])
        self.assertEqual(rows.value, [["a", "b,c"], ["1", 'x"y']])
        self.assertEqual(call("parse_csv", [call("format_csv", [rows.value])]).value, rows.value)
        self.assertEqual(call("parse_csv", ['"unclosed']).tag, "Err")
        self.assertEqual(call("parse_options", [["--input=a", "--output", "b"], ["input", "output"]]).value,
                         {"input": "a", "output": "b"})
        self.assertEqual(call("parse_options", [["--input", "a", "--input", "b"], ["input"]]).tag, "Err")
        self.assertTrue(call("has_flag", [["--help"], "--help"]))
        self.assertIn("--input", call("options_help", ["demo", ["input"]]))

    def test_trace_and_dates(self):
        source = "fn f(x: int) -> float { return 1 / x }; print(f(0))"
        with self.assertRaisesRegex(ValueError, "em f"):
            output(compile_typed(source))
        source = 'print(unwrap(date_add_days("2026-01-01", 1)))'
        self.assertEqual(output(compile_typed(source)), ["2026-01-02T00:00:00+00:00"])

    def test_dates(self):
        invalid = 'Data inválida: "{}"; use uma como 2026-12-31 ou 2026-12-31T23:59:59Z'
        missing = 'A data não existe: "{}"'
        outside = "A data sai do intervalo de 0001-01-01 a 9999-12-31"
        for text, expected in {
            "20260131": "2026-01-31T00:00:00+00:00", "2026-W05-6": "2026-01-31T00:00:00+00:00", "2026W05": "2026-01-26T00:00:00+00:00",
            "2026-01-31 10": "2026-01-31T10:00:00+00:00", "2026-01-31T102030.5": "2026-01-31T10:20:30.500000+00:00",
            "2026-01-31T10:20:30,1234569z": "2026-01-31T10:20:30.123456+00:00", "2026-01-31T22:00-03:00": "2026-02-01T01:00:00+00:00",
            "2026-01-31T00:00 +0530": "2026-01-30T18:30:00+00:00", "0001-01-01T00:00-01": "0001-01-01T01:00:00+00:00",
            "": invalid, "2026-1-1": invalid, "2026-01-31x10:20": invalid, "2026-0131": invalid, "2026-01-31T1020:30": invalid, "2026-01-31Z": invalid,
            "2026-01-31T10:20:30.": invalid, "２０２６-01-31": invalid, "2026-02-30": missing, "2026-13-01": missing, "0000-01-01": missing, "2026-W54": missing,
            "2026-01-31T24:00": missing, "2026-01-31T10:00+24:00": missing, "9999-W52-6": missing, "0001-01-01T00:00+00:01": outside, "9999-12-31T23:59-00:01": outside,
        }.items():
            with self.subTest(text=text):
                self.assertEqual(call("date_add_days", [text, 0]).value, expected.format(text))
        for days in (2**63 - 1, -2**63, 3652059):
            self.assertEqual(call("date_add_days", ["2026-01-31", days]).value, outside)
        self.assertEqual(call("date_diff_seconds", ["0001-01-01T00:00:00.1", "9999-12-31"]).value, -315537811199.9)

    @unittest.skipUnless(os.name == "posix", "requer variáveis com bytes")
    def test_environment_outside_utf8(self):
        with mock.patch.dict(os.environ, {"MINI_RUIM": "a\udcff"}), self.assertRaisesRegex(ValueError, "env exige texto UTF-8"):
            output(compile_typed('print(env("MINI_RUIM"))'), Limits(policy=None))

    def test_frozen_snapshot_and_thaw(self):
        source = """
let xs: list[list[int]] = [[1, 2]]
let snapshot: Frozen[list[list[int]]] = freeze(xs)
xs[0][0] = 9
print(snapshot[0][0])
let copy: list[list[int]] = thaw(snapshot)
copy[0][0] = 8
print(snapshot[0][0])
for row in snapshot { print(row[1]) }
"""
        self.assertEqual(output(prepare(source, ".", typed=True)), ["1", "1", "2"])
        with self.assertRaises(ValueError):
            check(parse_source("let f = freeze([1]); f[0] = 2"))
