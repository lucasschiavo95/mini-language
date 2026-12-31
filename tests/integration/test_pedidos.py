from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from mini_runtime.frontend.compiler import parse_source
from mini_runtime.native.build import find_compiler
from mini_runtime.native.generator import build, emit_c

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "examples/integracao/pedidos.mini"
CASES = [
    ('{"pedidos": [{"cliente": "Ana", "total": 12.5, "pago": true}, {"cliente": "José", "total": 8},\n'
     ' {"cliente": "Ana", "total": 0.25, "pago": false}, {"cliente": 3, "total": 1}, 7]}', 0, "Ana: 12.75\nJosé: 8.00\nA receber: 8.25\n",
     'Pedido 4 ignorado: cliente: esperado string, recebido int\nPedido 5 ignorado: esperado Pedido, recebido int\n'),
    ('{"pedidos": []}', 0, "A receber: 0.00\n", ""),
    ('{"pedidos": {}}', 1, "", "pedidos: esperado list[json], recebido objeto\n"),
    ('{"pedidos": [\n1,]}', 1, "", "JSON inválido na linha 2, coluna 2: vírgula sobrando antes do fechamento\n"),
]


class OrdersIntegrationTests(unittest.TestCase):
    def check(self, command):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "pedidos.json"
            for text, code, output, errors in CASES:
                with self.subTest(text=text):
                    source.write_text(text, encoding="utf-8")
                    result = subprocess.run([*command, str(source)], capture_output=True, encoding="utf-8")
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (code, output, errors))

    def test_orders(self):
        self.check([sys.executable, "-X", "utf8", str(ROOT / "mini.py"), "--unsafe", "run", str(SCRIPT), "--"])

    @unittest.skipUnless(find_compiler(), "requer compilador C")
    def test_orders_in_c(self):
        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / "pedidos.exe"
            build(emit_c(parse_source(SCRIPT.read_text(encoding="utf-8"))), executable)
            self.check([str(executable)])
