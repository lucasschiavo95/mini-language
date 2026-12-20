import unittest

from tools.check_spec import CASES, check_case


class SpecificationTests(unittest.TestCase):
    def test_examples(self):
        for case in CASES:
            with self.subTest(source=case[0]):
                check_case(*case)
