import contextlib
import io
import unittest

from mini_runtime.runtime.vm import execute
from mini_runtime.tooling.runner import prepare


class TextTests(unittest.TestCase):
    def test_text_helpers(self):
        source = '''
print(starts_with("ação", "a"))
print(ends_with("arquivo.txt", ".txt"))
let parts: Result[list[string], string] = split_text("a,b,c", ",")
print(join_text(unwrap(parts), "-"))
try { split_text("abc", "") } catch e { print(e) }
'''
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            execute(prepare(source, ".", typed=True))
        self.assertEqual(output.getvalue().splitlines(), ["true", "true", "a-b-c", "Linha 6, coluna 7: split_text exige um separador"])

    def test_type_errors(self):
        with self.assertRaisesRegex(ValueError, "join_text exige"):
            prepare('print(join_text([1], ","))', ".", typed=True)
