import unittest

from mini_runtime.frontend.compiler import parse_source
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.semantics.checker import check, diagnose


class DeclarationDiagnosticsTests(unittest.TestCase):
    def test_independent_signatures_and_fields(self):
        nodes = parse_source("""
struct Point { x: inteiro; y: booleano }
fn a(x: inexistente) -> int { return 1 }
fn b(x: desconhecido) -> int { return 2 }
""")
        errors = diagnose(nodes)
        self.assertEqual(len(errors), 4)
        self.assertTrue(all("tipo desconhecido" in str(error) for error in errors))
        with self.assertRaises(SourceError):
            check(nodes)
