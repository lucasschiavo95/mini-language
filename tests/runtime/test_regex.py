"""Regular expressions of the language."""
import re
import unittest

from mini_runtime.runtime.limits import Limits
from mini_runtime.runtime.regex import PatternError, compile_pattern
from mini_runtime.runtime.stdlib import patterns
from tests.support import compile_typed, output, run, run_typed


class RegexTests(unittest.TestCase):
    def test_functions(self):
        source = r'''
let texto = "Ana: (21) 99999-1234, Bia: (11) 98888-4321"
print(regex_test(texto, "\\d{5}-\\d{4}")); print(regex_test(texto, "^\\d"))
print(regex_find(texto, "(\\w+): \\((\\d+)\\)")); print(regex_find("ab", "(a)|(b)")); print(regex_find("a", "x"))
print(regex_find_all(texto, "\\d+-\\d+")); print(regex_find_all("ação, café", "\\w+"))
print(regex_replace("2026-12-23", "(\\d+)-(\\d+)-(\\d+)", "$3/$2/$1 $$ $0")); print(regex_replace("abxd", "x*", "-"))
print(map(["a1", "b"], fn(s) => regex_test(s, "\\d")))
'''
        expected = ["true", "false", "Some(['Ana: (21)', 'Ana', '21'])", "Some(['a', 'a', ''])", "Nothing",
                    "['99999-1234', '98888-4321']", "['ação', 'café']", "23/12/2026 $ 2026-12-23", "-a-b--d-", "[True, False]"]
        self.assertEqual(run_typed(source), expected)
        self.assertEqual(run(source), expected)

    def test_matches_are_those_of_python(self):
        texts = ["", "a", "aab", "abab12", "foo_bar 12", "é1\n2", "a-b]", "xxaxx", "aaa"]
        for pattern in ("a*", "a+?b", "(a|ab)(b|)", "[^a-c]+", r"[\w-]+", "[]a]", "[a-]", r"\bb", r"\Ba", "^a|b$", "(?:a|b){2,3}?", "a{2}",
                        "a{1,}", "(a*)(a*)", ".", r"\S+\s\D*", "x(?:a|)x", "(a)?b", r"[^\d\s]", r"\.|\]|\n", "", "a||b", "a{0}b"):
            expected = re.compile(pattern)
            for text in texts:
                if not text and r"\B" in pattern:
                    continue  # Python changed this answer in 3.14.
                with self.subTest(pattern=pattern, text=text):
                    found = expected.search(text)
                    groups = [group or "" for group in (found[0], *found.groups())] if found else None
                    self.assertEqual(patterns.find(compile_pattern(pattern), text, None).value, groups)

    def test_invalid_patterns(self):
        for pattern, message in {
                "(a": r"posição 1: '\(' sem '\)'", "a)": r"posição 2: '\)' sem", "[a": "posição 1: '\\[' sem", "a**": "repetição de uma repetição",
                "*a": "não há o que repetir", "^+": "não há o que repetir", "(?=a)": "esperado \\(\\?:", r"(a)\1": "referência a um grupo",
                r"\q": "escape desconhecido", "a{3,1}": "máximo de repetições é menor", "[z-a]": "intervalo inválido", r"[\d-z]": "intervalo inválido",
                "{": "para o texto", "a{": "quantidade de repetições", "a{1": "esperado '}'", "a{2000}": "mais de 1000 repetições",
                "a\\": "falta o caractere", "\b": "limite de uma palavra", "a" * 1001: "mais de 1000 caracteres", "(a)" * 51: "mais de 50 grupos",
                "(?:" * 60 + ")" * 60: "grupos demais", "(?:a{100}){100}": "grande demais", "(?:(?:(?:){1000}){1000}){1000}": "grande demais"}.items():
            with self.subTest(pattern=pattern[:20]), self.assertRaisesRegex(PatternError, message):
                compile_pattern(pattern)

    def test_errors_in_programs(self):
        for source, message in {
                'print(1)\nif false { print(regex_test("a", "(")) }': "Linha 2, coluna 18: Expressão regular inválida",
                'let p = "("; print(regex_test("a", p))': "Expressão regular inválida",
                'regex_replace("a", "a", "$1")': "não tem o grupo \\$1", 'regex_replace("a", "a", "$x")': "use \\$\\$",
                'regex_test("a", 1)': "regex_test", r'regex_test("a", "\d")': r"escape inválido; para uma barra invertida, escreva \\\\"}.items():
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, message):
                run_typed(source)
        with self.assertRaisesRegex(ValueError, "exige strings"):
            run('regex_test(1, "a")')

    def test_work_does_not_explode(self):
        for pattern, text in ((r"(a+)+b", "a" * 3000), (r"(a|a)*c", "a" * 3000), (r"(.*)*x", "a" * 3000), ("(a?){200}a{200}", "a" * 200)):
            work = []
            compile_pattern(pattern).search(text, 0, work.append)
            with self.subTest(pattern=pattern):
                self.assertLess(sum(work), 400_000)

    def test_work_and_results_have_limits(self):
        code = compile_typed('let s = "a"; for i in range(12) { s += s }; print(regex_test(s, "(a+)+b"))')
        with self.assertRaisesRegex(ValueError, "Limite de instruções"):
            output(code, Limits(max_steps=1000))
        self.assertEqual(output(code, Limits(max_steps=100_000)), ["false"])
        with self.assertRaisesRegex(ValueError, "tamanho de string"):
            output(compile_typed('print(regex_replace("aaaa", "a", "bbb"))'), Limits(max_string_length=8))
        with self.assertRaisesRegex(ValueError, "tamanho de coleção"):
            output(compile_typed('print(regex_find_all("aaaa", "a"))'), Limits(max_collection_items=3))


if __name__ == "__main__":
    unittest.main()
