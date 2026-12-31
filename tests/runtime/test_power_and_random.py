"""Powers and random values."""
import unittest
from collections import Counter

from mini_runtime.runtime.limits import Limits
from mini_runtime.runtime.randomness import RandomNumbers
from tests.support import compile_typed, output, run, run_typed


class PowerTests(unittest.TestCase):
    def test_results(self):
        source = "print(pow(2, 10)); print(pow(-2, 63)); print(pow(0, 0)); print(pow(-1, 9223372036854775807)); print(pow(2.0, -1.0)); print(pow(9.0, 0.5))"
        expected = ["1024", str(-2**63), "1", "-1", "0.5", "3.0"]
        self.assertEqual(run_typed(source), expected)
        self.assertEqual(run(source), expected)

    def test_errors(self):
        for source, message in {"pow(2, 63)": "64 bits", "pow(3, 9223372036854775807)": "64 bits", "pow(2, -1)": "a partir de 0",
                                "pow(1.0e200, 2.0)": "finito", "pow(-1.0, 0.5)": "não tem resultado", "pow(0.0, -1.0)": "não tem resultado",
                                "pow(2 + 0, 1.0)": "dois valores int ou dois float", "pow(true, 1)": "dois valores"}.items():
            for runner in (run, run_typed):
                with self.subTest(source=source), self.assertRaisesRegex(ValueError, message):
                    runner(f"print({source})")
        with self.assertRaisesRegex(ValueError, "tamanho de inteiro"):
            output(compile_typed("print(pow(2, 10))"), Limits(max_int_bits=8))


class RandomTests(unittest.TestCase):
    def test_the_generator_is_splitmix64(self):
        numbers = RandomNumbers()
        numbers.seed(0)
        self.assertEqual([numbers.bits() for _ in range(3)], [0xE220A8397B1DCDAF, 0x6E789E6AA1B965F4, 0x06C45D188009454F])

    def test_a_seed_repeats_the_values(self):
        source = """
random_seed(42)
let a = [random_int(1, 100), random_int(1, 100)]; let b = random_float(); let c = shuffle(range(9)); let d = random_item(["x", "y"])
random_seed(42)
print(a == [random_int(1, 100), random_int(1, 100)]); print(b == random_float()); print(c == shuffle(range(9))); print(d == random_item(["x", "y"]))
"""
        self.assertEqual(run_typed(source), ["true"] * 4)
        self.assertEqual(run(source), ["true"] * 4)

    def test_values_stay_in_their_range(self):
        source = """
let xs = range(5); let ys = shuffle(xs)
print(xs); print(sort(ys)); print(shuffle([1])); let vazia: list[int] = []; print(shuffle(vazia)); print(random_int(3, 3))
for i in range(300) {
    print(random_int(-1, 1))
    assert(random_float() >= 0.0 and random_float() < 1.0)
    random_int(-9223372036854775807 - 1, 9223372036854775807)
}
"""
        lines = run_typed(source)
        self.assertEqual(lines[:5], ["[0, 1, 2, 3, 4]", "[0, 1, 2, 3, 4]", "[1]", "[]", "3"])
        self.assertEqual(set(lines[5:]), {"-1", "0", "1"})
        numbers = RandomNumbers()
        numbers.seed(1)
        counts = Counter(numbers.below(6) for _ in range(12_000))
        self.assertTrue(all(1800 < counts[value] < 2200 for value in range(6)), counts)

    def test_programs_do_not_repeat_each_other(self):
        source = "print(random_int(0, 9223372036854775807))"
        self.assertNotEqual(run_typed(source), run_typed(source))

    def test_errors(self):
        for source, message in {"random_int(2, 1)": "o mínimo antes do máximo", "random_int(1.0, 2.0)": "random_int", "random_int(1)": "random_int",
                                "shuffle(1)": "exige lista", "random_item(\"abc\")": "exige lista", "random_float(1)": "random_float",
                                "random_seed(\"a\")": "random_seed"}.items():
            for runner in (run, run_typed):
                with self.subTest(source=source), self.assertRaisesRegex(ValueError, message):
                    runner(f"print({source})")
        with self.assertRaisesRegex(ValueError, "lista com elementos"):
            run_typed("let xs: list[int] = []; print(random_item(xs))")

    def test_a_program_may_use_the_names(self):
        self.assertEqual(run_typed("fn pow(a: int, b: int) -> int { return a } fn shuffle(x: int) -> int { return x } print(pow(2, 3)); print(shuffle(4))"),
                         ["2", "4"])


if __name__ == "__main__":
    unittest.main()
