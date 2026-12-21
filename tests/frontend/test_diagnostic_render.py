import unittest

from mini_runtime.frontend.diagnostics import SourceError, render
from mini_runtime.frontend.lexer import Token


class DiagnosticRenderTests(unittest.TestCase):
    def test_wide_characters_align_caret(self):
        error = SourceError("erro", Token("NAME", "x", 1, 3))
        self.assertTrue(render(error, "界 x").endswith("\n     ^"))

    def test_eof_after_newline_shows_empty_line(self):
        error = SourceError("fim inesperado", Token("EOF", "", 2, 1))
        self.assertTrue(render(error, "let x =\n").endswith("\n  \n  ^"))
