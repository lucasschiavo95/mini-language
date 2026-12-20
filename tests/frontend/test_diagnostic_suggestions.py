import unittest

from mini_runtime.tooling.runner import prepare


class DiagnosticSuggestionTests(unittest.TestCase):
    def test_builtin_typo(self):
        with self.assertRaisesRegex(ValueError, "starts_with"):
            prepare('print(starts_wth("abc", "a"))', ".", typed=True)

    def test_field_typo(self):
        with self.assertRaisesRegex(ValueError, "nome"):
            prepare('struct Pessoa { nome: string }; let p = Pessoa("Ana"); print(p.nmoe)', ".", typed=True)

    def test_type_typo(self):
        with self.assertRaisesRegex(ValueError, "string"):
            prepare('let nome: strng = "Ana"', ".", typed=True)
