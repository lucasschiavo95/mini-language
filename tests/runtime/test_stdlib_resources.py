import unittest

from tests.frontend.test_basics import run


class ResourceTests(unittest.TestCase):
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

