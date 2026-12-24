"""Expressions, calls and declarations that take several lines."""
import unittest

from mini_runtime.editor.symbols import Symbols
from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.frontend.formatter import format_source
from mini_runtime.tooling.runner import prepare
from tests.support import output

PROGRAM = """struct Item {
    name: string, price: float
}
enum Shape {
    Box(
        width: int,
        height: int,
    )
    Dot
}
fn total[
    T,
](
    xs: list[T],  # the values
    price: fn(
        T,
    ) -> float,
    start: float = 0.0,
) -> float {
    return reduce(
        xs,
        start,
        fn(sum, x) => sum
        + price(x),
    )
}

let prices: dict[
    string,
    float,
] = {
    "tea": 8.5,

    # A comment between the entries.
    "coffee": 12.0,
}
let items = [
    Item(
        name: "tea",
        price: prices[
            "tea"
        ],
    ),
    Item("coffee", 12.0),
]
print(
    total(items, fn(item) {
        let price = item.price
        if price > 10.0 {
            return price
        }
        return 0.0
    }),
)
print(
    (1 + 2)
    * 3
    not
    in [9]
)
match Shape.Box(
    2,
    3,
) {
    Box(
        w,
        h,
    ) { print(w * h) }
    Dot { }
}
match Some([
    1,
]) {
    Some(
        xs
    ) { print(xs) }
    Nothing(
    ) { }
}
"""


class LineBreakTests(unittest.TestCase):
    def test_every_bracket_takes_several_lines(self):
        expected = ["12.0", "false", "6", "[1]"]
        for optimize in (False, True):
            self.assertEqual(output(prepare(PROGRAM, ".", typed=True, optimize=optimize)), expected)
        self.assertEqual(output(Compiler().program(parse_source(PROGRAM))), expected)
        self.assertEqual(output(prepare(PROGRAM.replace("\n", "\r\n"), ".", typed=True)), expected)

    def test_final_comma(self):
        self.assertEqual(output(prepare("fn f(a: int,) -> int { return a }; print(f(1,)); print([1, 2,],); print({1: 2,})",
                                        ".", typed=True)), ["1", "[1, 2]", "{1: 2}"])
        for source in ("print([,])", "f(,)", "f(1,,)", "let x: list[] = 1", "fn f[]() { }", "print([1][0,])",
                       "print(1, 2)", "print()"):
            with self.subTest(source=source), self.assertRaisesRegex(SourceError, "esperado"):
                parse_source(source)

    def test_final_comma_does_not_make_a_tuple(self):
        with self.assertRaisesRegex(SourceError, "de 2 a 8 valores"):
            parse_source("print((1,))")

    def test_line_breaks_outside_brackets_end_the_statement(self):
        self.assertEqual(output(prepare("let xs = [1]\n[2]\nprint(xs)", ".", typed=True)), ["[1]"])
        for source in ("let x = 1\n+ 2 )", "let x =\n1", "fn f() { let g = [fn() {\nlet a = 1\n+ }] }"):
            with self.subTest(source=source), self.assertRaises(SourceError):
                parse_source(source)

    def test_errors_tell_which_bracket_is_open(self):
        for source, message in {
            "let a = (1 + 2\nlet b = 3": r"Linha 2, coluna 1: esperado '\)'; '\(' foi aberto na linha 1",
            "let xs = [\n1\n\nprint(xs)": r"Linha 4, coluna 1: esperado ',' ou '\]'; '\[' foi aberto na linha 1",
            "\nlet d = {\n1: 2,\nlet x = 1": "Linha 4, coluna 1: esperado .*; '{' foi aberto na linha 2",
            "fn f() {\nprint(1)": "esperado '}'; '{' foi aberto na linha 1",
            "map([1], fn(x) {\nlet a = 1": "esperado '}'; '{' foi aberto na linha 1",
            "f(1 2)": r"esperado ',' ou '\)'$",
        }.items():
            with self.subTest(source=source), self.assertRaisesRegex(SourceError, message):
                parse_source(source)

    def test_runtime_error_points_to_the_inner_line(self):
        with self.assertRaisesRegex(ValueError, "Linha 3, coluna 5"):
            output(prepare("let xs = [\n    1,\n    [2][7],\n]", ".", typed=True))

    def test_formatter(self):
        messy = "\n".join(line.strip() for line in PROGRAM.split("\n"))
        self.assertEqual(format_source(messy), PROGRAM)
        self.assertEqual(format_source(PROGRAM), PROGRAM)
        self.assertEqual(format_source('print($"({1}")\nprint([{\n1: "("\n}, {\n2: "x"\n}])\nprint(2)\n'),
                         'print($"({1}")\nprint([{\n    1: "("\n}, {\n    2: "x"\n}])\nprint(2)\n')

    def test_editor_finds_names_in_any_line(self):
        symbols = Symbols("enum E { A(n: int); B }\nlet xs = [\n  E\n  .A(\n    n\n    : 1,\n  ),\n]\n"
                          "try { fail(\"\") } catch e\n{ print(e) }\n")
        uses = {symbol.name: [(token.line, token.col) for token in symbol.uses] for symbol in symbols.all}
        self.assertEqual((uses["A"], uses["n"], uses["e"]), ([(1, 10), (4, 4)], [(1, 12), (5, 5)], [(9, 24), (10, 9)]))


if __name__ == "__main__":
    unittest.main()
