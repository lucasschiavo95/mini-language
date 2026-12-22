import tempfile
import unittest
from pathlib import Path

from mini_runtime.frontend.modules import link
from mini_runtime.frontend.compiler import parse_source
from mini_runtime.semantics.checker import diagnose
from mini_runtime.tooling.runner import prepare
from tests.tooling.test_toolchain import output

MODULE = """fn dobro(n: int) -> int { return n * 2 }
fn todos(xs: list[int]) -> list[int] { return parallel_map("dobro", xs) }
fn tarefa(n: int) -> int { let t: Task[int] = spawn("dobro", n); return join_task(t) }
fn quebra(n: int) -> int { let xs: list[int] = []; return xs[n] }
"""


class ModuleTaskTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "util.mini").write_text(MODULE, encoding="utf-8")

    def run_source(self, source):
        return output(prepare("import util\n" + source, self.root, typed=True))

    def test_tasks_inside_module_find_local_functions(self):
        self.assertEqual(self.run_source("print(util.todos([1, 2])); print(util.tarefa(21))"),
                         ["[2, 4]", "42"])

    def test_tasks_accept_qualified_function(self):
        self.assertEqual(self.run_source('print(parallel_map("util.dobro", [3]))'), ["[6]"])

    def test_stack_trace_uses_source_name(self):
        with self.assertRaises(ValueError) as caught:
            self.run_source("print(util.quebra(0))")
        self.assertIn("em quebra (linha 2", str(caught.exception))
        self.assertNotIn("__m", str(caught.exception))

    def test_checker_error_uses_source_name(self):
        nodes = link(parse_source('import util\nprint(util.dobro("a", 1))'), self.root)
        self.assertNotIn("__m", str(diagnose(nodes)[0]))
