"""Programs that passed the type checker run without a check of every element of their collections."""
import json
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from mini_runtime.bytecode.format import TRUSTED_VERSION, load, save
from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.runtime.limits import Budget, Limits
from mini_runtime.runtime.vm import execute
from mini_runtime.tooling.repl import Session
from mini_runtime.tooling.runner import prepare
from tests.support import output

PROGRAM = """
struct Ponto { x: int }
struct Caixa[T] { itens: list[T] }
fn soma(pontos: list[Ponto]) -> int { return sum(map(pontos, fn(p) => p.x)) }
fn mais(pontos: list[Ponto], x: int) -> list[Ponto] { append(pontos, Ponto(x)); return pontos }
fn primeiro[T](itens: list[T]) -> Option[T] { return if len(itens) > 0 { Some(itens[0]) } else { Nothing() } }
let pontos: list[Ponto] = [Ponto(1), Ponto(2)]
let outros = mais(pontos, 3)
print(soma(outros))
outros[0] = Ponto(10)
insert(pontos, 0, Ponto(5))
pontos[1].x += 1
print(soma(pontos))
let notas: dict[string, list[int]] = {"ana": [7]}
notas["rui"] = [8]
append(notas["rui"], 9)
print(notas)
let caixa: Caixa[int] = Caixa([])
caixa.itens = [4]
print(primeiro(caixa.itens))
"""
RESULT = ["6", "21", "{'ana': [7], 'rui': [8, 9]}", "Some(4)"]
CYCLES = (
    "struct No { filhos: list[No] }; let no = No([]); append(no.filhos, no)",
    "struct No { filhos: list[No] }; let no = No([]); no.filhos = [No([no])]",
    "struct No { filho: Option[No] }; let no = No(Nothing()); no.filho = Some(no)",
    "struct No { filhos: dict[string, No] }; let no = No({}); no.filhos[\"a\"] = no",
)


@contextmanager
def forbid_checks():
    """Fail if the VM compares a value with a type."""
    checked = AssertionError("tipo conferido")
    with (patch("mini_runtime.runtime.environment.matches", side_effect=checked),
          patch("mini_runtime.runtime.mutations.matches", side_effect=checked)):
        yield


class ProvenTypesTests(unittest.TestCase):
    def test_same_result_with_and_without_the_checks(self):
        code = prepare(PROGRAM, ".", typed=True)
        self.assertTrue(code.typed)
        with forbid_checks():
            self.assertEqual(output(code), RESULT)
        code.typed = False
        self.assertEqual(output(code), RESULT)

    def test_untyped_programs_are_checked(self):
        code = Compiler().program(parse_source(PROGRAM))
        with forbid_checks(), self.assertRaisesRegex(AssertionError, "tipo conferido"):
            output(code)
        with self.assertRaisesRegex(ValueError, r"exige list\[int\], recebeu lista com elementos int e string"):
            execute(prepare('fn f(x: list[int]) { print(x) }; f([1, "a"])', "."))

    def test_cycles_are_refused(self):
        for source in CYCLES:
            for typed in (True, False):
                with self.subTest(source=source, typed=typed), self.assertRaisesRegex(ValueError, "cíclicas"):
                    execute(prepare(source, ".", typed=typed))

    def test_tasks_follow_the_program(self):
        source = ("fn dobro(xs: list[int]) -> list[int] { append(xs, 2); return xs }; let xs: list[int] = [1]; "
                  'print(parallel_map("dobro", [xs, xs])); print(join_task(spawn("dobro", xs)))')
        with forbid_checks():
            self.assertEqual(output(prepare(source, ".", typed=True)), ["[[1, 2], [1, 2]]", "[1, 2]"])
        source = 'fn f(xs: list[int]) -> int { return 1 }; print(parallel_map("f", [[1, "a"]]))'
        with self.assertRaisesRegex(ValueError, "exige list"):
            execute(prepare(source, "."))

    def test_only_recent_files_that_were_checked_are_trusted(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "programa.mbc"
            code = prepare(PROGRAM, ".", typed=True)
            for typed, version, trusted in ((True, TRUSTED_VERSION, True), (True, TRUSTED_VERSION - 1, False),
                                            (False, TRUSTED_VERSION, False), ("sim", TRUSTED_VERSION, False)):
                with self.subTest(typed=typed, version=version):
                    save(path, code, typed=True)
                    data = json.loads(path.read_text(encoding="utf-8"))
                    path.write_text(json.dumps({**data, "typed": typed, "version": version}), encoding="utf-8")
                    loaded = load(path)
                    self.assertIs(loaded.typed, trusted)
                    self.assertEqual(output(loaded), RESULT)

    def test_session(self):
        typed = Session(True, False, Budget(Limits(), local=True))
        with forbid_checks():
            for entry in ("let xs: list[int] = [1]", "fn f(ys: list[int]) -> int { return len(ys) }", "let n = f(xs)"):
                typed.run(entry)
        self.assertEqual(typed.state["globals"].values["n"], 1)
        untyped = Session(False, False, Budget(Limits(), local=True))
        untyped.run("let xs: list[int] = [1]")
        with self.assertRaisesRegex(ValueError, "exige"):
            untyped.run('append(xs, "a")')
