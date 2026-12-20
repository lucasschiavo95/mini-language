import unittest
from tests.test_mini import run


class ArgumentTests(unittest.TestCase):
    def test_multiple_arguments(self):
        source = "fn soma(a: int, b: int) -> int { return a + b }; print(soma(10, 20))"
        self.assertEqual(run(source, True), ["30"])
