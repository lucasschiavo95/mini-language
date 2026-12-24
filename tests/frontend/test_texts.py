"""Formats of values in $"..." strings and strings of several lines."""
import unittest

from mini_runtime.editor.symbols import Symbols
from mini_runtime.frontend.compiler import parse_source
from mini_runtime.frontend.diagnostics import lsp_range, render
from mini_runtime.frontend.formatter import format_source
from mini_runtime.runtime.conversions import format_value
from tests.support import MiniTestCase, compile_typed

BLOCK = '''let nome = "Ana"
fn f(a: float) -> string {
    return $"""
        <{nome:>5}> {a:.1} {[1, 2][0:1][0]:02}

          "aspas", ""duas"", \\""" e \\u00e9\\t{{x:.2}}
        {{{len("""
        """ + "."
}
'''


class TextTests(MiniTestCase):
    def test_formats(self):
        for text, expected in {
            "12.5:.2": "12.50", "12.5:.0": "12", "2.5:8.2": "    2.50", "2.5:<8.2": "2.50    ", "2.5:.15": "2.500000000000000",
            "0.0 - 2.5:08.2": "-0002.50", "-0.001:.2": "0.00", "-0.001:06.1": "0000.0", "7:5": "    7", "7:<5": "7    ", "7:^5": "  7  ",
            "7:^4": " 7  ", "7:05": "00007", "-7:05": "-0007", "-12345:03": "-12345", '"ação":6': "ação  ", '"ação":>6': "  ação",
            '"ação":2': "ação", "true:6": "true  ", "1 < 2:>6": "  true", " 7 : 5 ": "    7", '({"a": 1})["a"]:3': "  1",
            "2.5:6": "   2.5", '$"{7:3}":<5': "  7  ",
            "1234567.5:.,2": "1.234.567,50", "1234567.5:,.2": "1,234,567.50", "1234.5:,2": "1234,50", "1234.5:.": "1.234,5",
            "1234.5:,": "1,234.5", "1234567:.": "1.234.567", "-1234:,": "-1,234", "-123:.": "-123", "1000:8.": "   1.000",
            "1000:<8,": "1,000   ", "1000.0:^10.,1": " 1.000,0  ", "-1.5:07,2": "-001,50", "-0.001:.,2": "0,00", "1.0e20:,": "1e+20",
            "1.5e300:.": "1,5e+300", "-9223372036854775807:.": "-9.223.372.036.854.775.807", " 1000 : . ": "1.000",
        }.items():
            self.assert_output(f'print($"[{{{text}}}]")', [f"[{expected}]"])
        self.assert_output('fn d(x: float, casas: int) -> float { return x }\nprint($"{d(casas: 1, x: 2.0):.1}")', ["2.0"])
        self.assert_output('print($"{{7:5}} {{{7:3}}}")', ["{7:5} {  7}"])

    def test_format_errors(self):
        self.assert_refused({
            'print($"{1:.2}")': "Linha 1, coluna 11: casas decimais exigem float, recebido int; use as_float",
            'print($"{"a":.2}")': "coluna 13: casas decimais exigem float, recebido string$",
            'print($"{"a":05}")': "zeros à esquerda exigem int ou float, recebido string",
            'print($"{[1]:5}")': "texto aceita int, float, bool e string entre chaves",
            'fn f[T](x: T) -> string { return $"{x:5}" }': "recebido T",
            'print($"{1.0:1001}")': "largura até 1000 e até 15 casas",
            'print($"{1.0:.16}")': "largura até 1000 e até 15 casas",
            'print($"{1:5")': "não terminada",
            'print($"{(1:5)}")': r"esperado '\)'",
            **{f'print($"{{1:{text}}}")': "coluna 11: formato inválido"
               for text in ("", "a", "0", "<", "<05", "5._", "-5", ".2f", "5 5", ",2.", ".2,", "_", "n")},
            **{f'print($"{{1.0:{text}}}")': "são diferentes" for text in ("..2", ",,2")},
            **{f'print($"{{1:{text}}}")': "não os dois" for text in ("08.", "08,.2")},
            'print($"{1:.,2}")': "casas decimais exigem float",
            'print($"{"a":.}")': "separador de milhar exige int ou float, recebido string",
            'print($"{true:5,}")': "separador de milhar exige int ou float, recebido bool",
        })
        for arguments in ((1, "x", 5, -1), (1, "", -1, -1), (1, "", True, -1), (1, "", 1001, -1), (1.0, "", 1, 16), (None, "", 1, -1),
                          (1, "", 1, 0), (True, "0", 5, -1), (1, "", 5, -1, "z"), (1, "", 5, -1, "xX"), (1, "0", 5, -1, ",."), (True, "", 5, -1, ",.")):
            with self.subTest(arguments=arguments), self.assertRaises(ValueError):
                format_value(*arguments)

    def test_multiline(self):
        source = BLOCK.replace('{{{len("""', "{{{len(nome)}}} fim")
        self.assert_output(source + "print(f(2.0))", [
            "<  Ana> 2.0 01", "", '  "aspas", ""duas"", """ e é\t{x:.2}', "{3} fim."])
        self.assert_output(source.replace("\n", "\r\n") + "print(f(2.0))", [
            "<  Ana> 2.0 01", "", '  "aspas", ""duas"", """ e é\t{x:.2}', "{3} fim."])
        self.assert_output('''let xs = ["""
  a
    b
  """, """
""", """

""", $"""
	{1}
	""", "z"]
print(len(xs)); for x in xs { print(json_stringify(x)) }
print("" + ""); print(upper("""
 fim # não é comentário { ( [
 """))''', ["5", '"a\\n  b"', '""', '""', '"1"', '"z"', "", "FIM # NÃO É COMENTÁRIO { ( ["])

    def test_multiline_errors(self):
        self.assert_refused({
            'let a = """abc"""': "coluna 9: o texto entre .* começa na linha seguinte",
            'let a = $"""{1}\n"""': "começa na linha seguinte",
            'let a = """\nabc"""': "fecha o texto fica em uma linha própria",
            'let a = $"""\n{1}"""': "fecha o texto fica em uma linha própria",
            'let a = """\n  a\n b\n  """': "Linha 3, coluna 2: a linha precisa da mesma indentação",
            'let a = $"""\n  {1} b\n{2}\n  """': "Linha 3, coluna 1: a linha precisa da mesma indentação",
            'let a = """\n\ta\n    """': "Linha 2, coluna 2: a linha precisa da mesma indentação",
            'let x = 1\nlet a = """\n a': "Linha 2, coluna 9: texto sem o",
            'let x = 1\nlet a = $"""\n {x}': "Linha 2, coluna 9: texto sem o",
            'let a = $"""\n  {1\n  }\n  """': "Linha 2, coluna 5: uma expressão entre chaves ocupa uma só linha",
            'let a = $"""\n  {"""\n  """}\n  """': "Linha 2, coluna 4: uma expressão entre chaves ocupa uma só linha",
            'let a = $"""\n  a } b\n  """': "Linha 2, coluna 5: use }}",
            'let a = """\n  a\n  b \\q\n  """': "Linha 3, coluna 5: escape inválido",
            'let a = $"""\n  {1} \\q\n  """': "Linha 2, coluna 7: escape inválido",
            'let a = "\\n \\u12"': "Linha 1, coluna 13: escape inválido",
            'let a = """\n  a\n  """\nlet b: int = a': "Linha 4, coluna 14: esperado int",
        })

    def test_errors_mark_the_first_line(self):
        source = 'let a: int = """\n  a\n  """\n'
        with self.assertRaises(ValueError) as caught:
            compile_typed(source)
        self.assertEqual(render(caught.exception, source).split("\n")[1:], ['  let a: int = """', "               ^^^"])
        self.assertEqual(lsp_range(source, caught.exception.token)["end"], {"line": 0, "character": 16})

    def test_editor_finds_names_in_a_multiline_string(self):
        symbols = Symbols(BLOCK.replace('{{{len("""', "{nome} fim"))
        self.assertEqual([(token.line, token.col) for token in symbols.at((4, 11)).uses], [(1, 5), (4, 11), (7, 10)])

    def test_formatter_moves_the_text_with_its_code(self):
        source = '''fn f() {
if true {
print($"""
Uso: {1:3} (
  x  

    fim {{
""" + g("""
      a
      """, [1,
2]))
}
      let s = """
        b
       """


}
'''
        expected = '''fn f() {
    if true {
        print($"""
        Uso: {1:3} (
          x  

            fim {{
        """ + g("""
              a
              """, [1,
            2]))
    }
    let s = """
      b
     """

}
'''
        for ending in ("\n", "\r\n"):
            with self.subTest(ending=ending):
                formatted = format_source(source.replace("\n", ending))
                self.assertEqual(formatted, expected.replace("\n", ending))
                self.assertEqual(format_source(formatted), formatted)
                self.assertEqual(str(parse_source(formatted)), str(parse_source(source)))


if __name__ == "__main__":
    unittest.main()
