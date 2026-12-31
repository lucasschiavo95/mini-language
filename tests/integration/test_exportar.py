import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from mini_runtime.frontend.compiler import parse_source
from mini_runtime.native.build import find_compiler
from mini_runtime.native.generator import build, emit_c

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "examples/integracao/exportar.mini"


class ExportIntegrationTests(unittest.TestCase):
    def check(self, command):
        with tempfile.TemporaryDirectory() as directory:
            source, target = Path(directory) / "produtos.csv", Path(directory) / "saida.json"
            source.write_text("nome,preço,estoque\ncafé,12.5,3\nchá,8,\nágua,x,1\n", encoding="utf-8")
            result = subprocess.run([*command, str(source), str(target)], capture_output=True, encoding="utf-8")
            self.assertEqual((result.returncode, result.stdout), (0, "Produtos: 2, erros: 1\n"), result.stderr)
            self.assertEqual(json.loads(target.read_text(encoding="utf-8")), {
                "total": 2, "preco_medio": 10.25, "erros": [{"linha": 4, "erro": "número inválido"}],
                "produtos": [{"nome": "café", "preco": 12.5, "estoque": 3}, {"nome": "chá", "preco": 8.0, "estoque": None}]})

    def test_export(self):
        self.check([sys.executable, "-X", "utf8", str(ROOT / "mini.py"), "--unsafe", "run", str(SCRIPT), "--"])

    @unittest.skipUnless(find_compiler(), "requer compilador C")
    def test_export_in_c(self):
        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / "exportar.exe"
            build(emit_c(parse_source(SCRIPT.read_text(encoding="utf-8"))), executable)
            self.check([str(executable)])


if __name__ == "__main__":
    unittest.main()
