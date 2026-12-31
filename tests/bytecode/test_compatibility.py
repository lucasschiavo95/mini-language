"""Bytecode written by earlier versions."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from mini_runtime.bytecode.format import VERSION, decode, encode, load, save
from mini_runtime.runtime.vm import execute
from tests.support import compile_typed, output

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures/bytecode"


class CompatibilityTests(unittest.TestCase):
    def test_bytecode_from_released_versions(self):
        cases = {"mini-1.2.0": (2, ["42"]), "mini-2.7.1": (4, ["20.0", "fora do intervalo", "3"]),
                 "mini-2.9.0": (5, ["2", "vazio"]),
                 "mini-2.10.0": (6, ["só há 3", "true"]),
                 "mini-2.11.0": (7, ["aberto com 3", "fechado", "Aberto(itens=1)"]),
                 "mini-2.14.0": (8, ["5", "9", "x"]),
                 "mini-2.15.0": (9, ["['n1b', 'n2c']", "4", "4"]),
                 "mini-2.17.1": (10, ["42", "[2, 4]", "Linha 1, coluna 47: Índice fora do intervalo",
                                      "  em quinto (linha 4, coluna 13)"]),
                 "mini-2.19.0": (10, ["Ana  |  2.50", "  fim", "003"]),
                 "mini-2.22.0": (11, ["6", "[2, 1, 3]", "alto"]),
                 "mini-2.23.0": (12, ["15", "Ana tem R$ 15", "aberto"]),
                 "mini-2.26.0": (13, ["[1, 2]", "0 x", "Some(2)"]),
                 "mini-2.27.1": (14, ["Ok(16)", "false"]),
                 "mini-2.31.0": (15, ["Ana: 9", "Rui: 5", "16"]),
                 "mini-2.33.0": (16, ["{'Rui'}", "21"]),
                 "mini-2.34.0": (17, ["(3, 2)", "0 Ana 7.5", "1 Rui 4.0", "x"]),
                 "mini-2.35.0": (18, ["0", "fim 0", "fim 1", "2", "fim 2", "fim 3", "[(1, 'z'), (2, 'a'), (2, 'b')]"]),
                 "mini-2.36.0": (19, ["a", "fim 0", "b", "fim 0", "fim 1", "fim 2"]),
                 "mini-2.37.0": (20, ["['0Ana', '2Bia']", "[(1, 0), (2, 0), (2, 1)]", "Ok([1, 2])"]),
                 "mini-2.38.0": (21, ["{'Ana': '  1234.50', 'Rui': '     7.00'}", "007|  chá|"]),
                 "mini-2.39.0": (22, ["1.234.567,50|  1,234,567.50|1.234.567", "['1,000', '25']"]),
                 "mini-2.40.0": (23, ["f5 111101010001 003E"]),
                 "mini-2.41.0": (23, ["[Ok(16746496), Ok(255), Err(inteiro inválido na base 16)]", "[Err(inteiro inválido na base 16), Ok(30), Ok(144)]"]),
                 "mini-2.42.0": (23, ["['10:ação', 'b']", "['SS', 'É', '1']"]),
                 "mini-2.43.0": (23, ["n=0", "n=1", "n=2", "[0, 1, 6]", "Ok({'nome': 'ação', 'v': '1'})", "true"]),
                 "mini-2.44.0": (23, ["['b|.txt', 'ç|']", "b", "0", "antes", "fim"]),
                 "mini-2.45.0": (23, ["{\"nome\": \"Ana\", \"idade\": 30, \"notas\": [1, 2.5, null]}", "Ana", "Some(30)", "a", "true"]),
                 "mini-2.46.0": (23, ["[{\"a\": [1, 2.0], \"b\": true}]", "{\"x\": [{\"a\": [1, 2.0], \"b\": true}]}", "Err(JSON inválido na linha 1, coluna 3: vírgula sobrando antes do fechamento)", "false", "42"]),
                 "mini-2.47.0": (23, ["Some(1.0)", "Some(2.5)", "Nothing", "Some(['a'])", "Ok(2026-02-01T00:00:00+00:00)", "Ok(86400.0)", "false"]),
                 "mini-2.48.0": (23, ["Err(Comando vazio)", "Ok(2026-02-01T00:00:00+00:00)", "Err(A data não existe: \"2026-02-30\")"]),
                 "mini-2.49.0": (23, ["[1.0, 2.5, 3.0]", "3.25", "true", "Err(Comando vazio)"]),
                 "mini-2.49.1": (23, ["a 2.00", "b 6.00", "4.0"]),
                 "mini-2.50.0": (23, ["[{\"b\": [1, 2.0], \"a\": null}, {\"b\": [1, 2.0], \"a\": null}]", "JSON inválido na linha 1, coluna 3: vírgula sobrando antes do fechamento",
                                      "Some(3)", "Some([true, \"é\"])", "{\"a\": [1.5], \"b\": []}"]),
                 "mini-2.51.0": (23, ['[{"nome": "café", "preco": 1.5, "nota": null}, {"nome": "chá", "preco": 2.0, "nota": "quente"}]',
                                      '{"total": 2, "ok": true, "itens": [{"nome": "café", "preco": 1.5, "nota": null}, {"nome": "chá", "preco": 2.0, "nota": "quente"}], "xs": [1, "a"]}', "5"]),
                 "mini-2.52.0": (23, ["Ok(Pedido(cliente=Ana, itens=[Item(nome=chá, preco=8.0, nota=Nothing)], pago=false))",
                                      "Err(itens[0].preco: esperado float, recebido string)", "[1, 2]"]),
                 "mini-2.53.0": (23, ["249500", "111"]),
                 "mini-2.54.0": (23, ["7", "Conta(nome=Ana, ativa=true, itens=[5])", "[false, true, true]"]),
                 "mini-2.55.0": (23, ["3", "{'a': true}"]),
                 "mini-2.56.0": (23, ["{'b', 'a'}", "3"])}
        for name, (version, expected) in cases.items():
            with self.subTest(name=name):
                fixture = FIXTURES / f"{name}.mbc"
                self.assertEqual(json.loads(fixture.read_text(encoding="utf-8"))["version"], version)
                self.assertEqual(output(load(fixture)), expected)

    def test_supported_bytecode_versions(self):
        # Minimal synthetic files in the common subset of every version.
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.mbc"
            for version in range(1, VERSION + 1):
                with self.subTest(version=version):
                    path.write_text(json.dumps({
                        "format": "Mini", "version": version,
                        "code": {"instructions": [["PUSH", 42], ["PRINT"]],
                                 "locations": [None, None]},
                    }), encoding="utf-8")
                    output = io.StringIO()
                    with contextlib.redirect_stdout(output):
                        execute(load(path))
                    self.assertEqual(output.getvalue().strip(), "42")

    def test_structure_of_another_size_is_refused(self):
        source = "struct P { x: int, y: int }; let P(a, b) = P(1, 2); print(a + b)"
        code = json.loads(json.dumps(encode(compile_typed(source))))
        self.assertEqual(output(decode(code)), ["3"])
        for item in code["instructions"]:
            if item[0] == "UNPACK":
                self.assertEqual(item, ["UNPACK", 2, "P"])
                item[1:] = [2, "Q"]
        with self.assertRaisesRegex(ValueError, "esperado Q, recebido P"):
            output(decode(code))

    def test_unknown_version_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "future.mbc"
            path.write_text(json.dumps({"format": "Mini", "version": 999}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "versão"):
                load(path)

    def test_bytecode_v1_and_v2(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "old.mbc"
            old = {"format": "Mini", "version": 1, "typed": True, "optimized": False,
                   "code": {"instructions": [["PUSH", 42], ["PRINT"]], "locations": [None, None]}}
            path.write_text(json.dumps(old), encoding="utf-8")
            self.assertEqual(output(load(path)), ["42"])
            new = Path(tmp) / "new.mbc"
            save(new, compile_typed("for n in range(2) { print(n) }"), typed=True)
            self.assertEqual(output(load(new)), ["0", "1"])
