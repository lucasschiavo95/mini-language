"""Operators of bits, numbers in other bases and their formats."""
from mini_runtime.runtime.conversions import format_value
from mini_runtime.runtime.numeric import INT_MAX, INT_MIN
from mini_runtime.runtime.operations import execute_binary
from tests.support import MiniTestCase


class BitTests(MiniTestCase):
    def test_operators(self):
        for text, expected in {
            "6 & 3": 2, "6 | 3": 7, "6 ^ 3": 5, "~6": -7, "~~6": 6, "~-1": 0, "1 << 62": 1 << 62, "-1 << 63": INT_MIN,
            "0 << 63": 0, "-17 >> 2": -5, "-1 >> 63": -1, "9 >> 0": 9, "-6 & 255": 250,
            # From the lowest precedence: comparison, |, ^, &, shifts, sums.
            "1 | 2 ^ 3 & 6 << 1": 1 | 2 ^ 3 & 6 << 1, "1 << 2 + 1": 8, "16 >> 1 << 2": 32, "~1 + 5": 3, "2 * ~1": -4,
        }.items():
            self.assert_output(f"print({text})", [str(expected)])
        self.assert_output("let a = 5; print(a & 1 == 1); print(1 in [a & 1]); print(not a | 2 == 7)", ["true", "true", "false"])

    def test_numbers(self):
        self.assert_output("print([0xFF, 0xff, 0b1010, 0o17, 0xFF_FF, 0x0]); print(-0x8000000000000000)",
                           ["[255, 255, 10, 15, 65535, 0]", str(INT_MIN)])
        self.assert_output('match 0x1F { 0x00..0x0F { print("a") } 0x10..0x1F { print("b") } else {} }', ["b"])
        self.assert_refused({f"print({text})": "coluna 7: número inválido; use, por exemplo, 0xFF"
                             for text in ("0x", "0xG", "0X1", "0b12", "0o8", "0x_1", "0x1_", "0x1__2")})
        self.assert_refused({"print(0x8000000000000000)": "fora do intervalo de 64 bits"})

    def test_assignments(self):
        self.assert_output("let m = 0b1100; m &= 0b0110; m |= 1; m ^= 0b111; m <<= 4; m >>= 1; print(m)", ["16"])
        self.assert_output("let xs = [1]; xs[0] <<= 3; print(xs); struct P { v: int = 1 << 3 }; let p = P(); p.v |= 1; print(p.v)", ["[8]", "9"])
        self.assert_output("const A = 1 << 2; fn f(x: int = A | 1) -> int { return ~x }; print(f()); let match = 3; print(match & 1)",
                           ["-6", "1"])

    def test_formats(self):
        for text, expected in {"255:x": "ff", "255:X": "FF", "8:o": "10", "5:b": "101", "10:02x": "0a", "-255:x": "-ff", "-5:06b": "-00101",
                               "255:5x": "   ff", "255:<5x": "ff   ", "255:^4X": " FF ", "0:b": "0"}.items():
            self.assert_output(f'print($"[{{{text}}}]")', [f"[{expected}]"])
        self.assert_refused({
            'print($"{1.5:x}")': "o formato em outra base exige int, recebido float",
            'print($"{"a":b}")': "o formato em outra base exige int, recebido string",
            'print($"{1:,x}")': "não tem separadores", 'print($"{1:.2x}")': "não tem separadores", 'print($"{1:d}")': "formato inválido",
        })
        with self.assertRaises(ValueError):
            format_value(True, "", 0, -1, "x")

    def test_texts(self):
        cases = {("ff8800", 16): 0xFF8800, ("0xFF", 16): 255, ("-0Xff", 16): -255, (" +7F ", 16): 127, ("0b1", 16): 0xB1, ("0b101", 2): 5,
                 ("0o17", 8): 15, ("zZ", 36): 1295, ("12", 10): 12, ("7fffffffffffffff", 16): INT_MAX, ("-8000000000000000", 16): INT_MIN,
                 ("0" * 5000 + "7", 10): 7, ("0" * 5000 + "7", 16): 7, ("000", 3): 0}
        for (text, base), expected in cases.items():
            self.assert_output(f'print(parse_int("{text}", {base}))', [f"Ok({expected})"])
        for text, base in (("", 16), ("0x", 16), ("0x0x1", 16), ("x", 16), ("1_0", 16), ("g", 16), ("2", 2), ("8", 8), ("\u017f", 36), ("\u212a", 36)):
            self.assert_output(f'print(parse_int("{text}", {base}))', [f"Err(inteiro inválido na base {base})"])
        self.assert_output('print(parse_int("0xFF")); print(parse_int("8000000000000000", 16)); print(map(["1"], parse_int))',
                           ["Err(inteiro inválido)", "Err(inteiro fora do intervalo de 64 bits)", "[Ok(1)]"])
        for typed in (True, False):
            self.assert_refused({f'print(parse_int("1", {base}))': "a base de parse_int deve ser um int de 2 a 36" for base in (1, 37, -1)}, typed)
        self.assert_refused({
            'print(parse_int("1", "2"))': "a base de parse_int exige int, recebido string", "print(parse_int(1, 2))": "parse_int exige string",
            'print(parse_int("1", 2, 3))': "Quantidade incorreta", 'print(parse_float("1", 2))': "Quantidade incorreta",
            "print(hex(3))": r'use \$"\{numero:x\}"',
        })

    def test_limits(self):
        for text, message in {"1 << 63": "fora do intervalo", "-3 << 62": "fora do intervalo", "1 << 64": "entre 0 e 63",
                              "1 >> 64": "entre 0 e 63", "1 << -1": "entre 0 e 63", "1 >> -1": "entre 0 e 63"}.items():
            self.assert_output(f"try {{ print({text}) }} catch e {{ print({message!r} in e) }}".replace("'", '"'), ["true"])
        for left, right in ((INT_MIN, INT_MAX), (-1, INT_MIN), (INT_MAX, 1)):
            for op, expected in (("BAND", left & right), ("BOR", left | right), ("BXOR", left ^ right)):
                with self.subTest(op=op, left=left, right=right):
                    self.assertEqual(execute_binary(op, left, right), expected)

    def test_other_types(self):
        self.assert_refused({
            "print(true & false)": "& exige int, recebido bool; use and", "print(true | false)": "recebido bool; use or",
            "print(~true)": "~ exige int, recebido bool; use not", "print(~1.5)": "~ exige int, recebido float",
            "print(2.0 ^ 3.0)": r"recebido float; use pow\(base, expoente\)", "print(1 & 2.0)": "& exige int, recebido float",
            "print(set([1]) | set([2]))": r"recebido set\[int\]; use union\(a, b\)", "print(Some(1) | 2)": "recebido Option.*unwrap",
            "let a = true; a |= false": "recebido bool; use or", "fn f[T](x: T) -> int { return x & 1 }": "recebido T",
        })
        self.assert_refused({source: "operadores de bits exigem dois valores int" for source in (
            "print(true & 1)", "print(~true)", 'print("a" << 1)', "print(1.0 | 2.0)")}, typed=False)
        self.assert_refused({"print(1 && 2)": "'&'; use and", "print(1 || 2)": r"'\|'; use or"})
