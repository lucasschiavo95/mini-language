"""Sets: creation, changes, combination and errors."""
import unittest

from mini_runtime.frontend.compiler import Compiler, parse_source
from mini_runtime.runtime.limits import Limits
from mini_runtime.runtime.vm import execute
from mini_runtime.tooling.runner import prepare
from tests.support import MiniTestCase, compile_typed, output


class SetTests(MiniTestCase):
    def test_changes_and_order(self):
        self.assert_output("""let s = set([3, 1, 3]); print(s); print(add(s, 1)); print(add(s, 2)); print(remove(s, 3)); print(remove(s, 3))
print(add(s, 3)); print(s); print(3 in s); print(9 not in s); print(len(s)); print(values(s))
for x in s { add(s, x + 10); remove(s, x) }; print(s); for i, x in s { print(i + x) }
let c = copy(s); add(c, 0); print(len(c) - len(s)); print(set([true, false, true])); print(set(["b", "a'"]))""",
                           ["{3, 1}", "false", "true", "true", "false", "true", "{1, 2, 3}", "true", "true", "3", "[1, 2, 3]",
                            "{11, 12, 13}", "11", "13", "15", "1", "{True, False}", "{'b', \"a'\"}"])

    def test_empty_sets(self):
        self.assert_output("""struct Turma { nomes: set[string] = set(); ids: set[int] = set([1]) }
fn f(s: set[int] = set()) -> set[int] { add(s, 1); return s }
let v: set[string] = set(); print(v); print(v == set([])); let t = Turma(); add(t.nomes, "Ana"); print(t); print(Turma())
print(f()); print(f()); let l = [set(), set(["x"])]; add(l[0], "y"); print(l); print("y" in l[0])
let r: list[set[int]] = [set()]; add(r[0], 2); print(r)""",
                           ["set()", "true", "Turma(nomes={'Ana'}, ids={1})", "Turma(nomes=set(), ids={1})", "{1}", "{1}",
                            "[{'y'}, {'x'}]", "true", "[{2}]"])

    def test_combination_and_equality(self):
        self.assert_output("""let a = set([1, 2, 3]); let b = set([4, 3, 1])
print(union(a, b)); print(intersection(a, b)); print(difference(a, b)); print(union(set(), a)); print(a)
print(a == b); print(a == set([3, 2, 1])); print({"k": a} == {"k": set([2, 1, 3])}); print(Some(a) == Some(b))
print(map([[1, 1], [2]], set)); print(reduce([a, b], set([0]), union)); print(find([a, b], set([1, 3, 4])))""",
                           ["{1, 2, 3, 4}", "{1, 3}", "{2}", "{1, 2, 3}", "{1, 2, 3}", "false", "true", "true", "false",
                            "[{1}, {2}]", "{0, 1, 2, 3, 4}", "Some(1)"])

    def test_generics_aliases_and_tasks(self):
        self.assert_output("""type Ids = set[int]; struct Grupo[T] { itens: set[T] }
fn todos[T](xs: list[T]) -> set[T] { return set(xs) }
fn mais(s: Ids) -> Ids { add(s, 9); return s }
print(todos(["a", "a"])); print(Grupo(todos([1]))); let i: Ids = set([1]); print(parallel_map("mais", [i, i]))
print(join_task(spawn("mais", i))); print(i); print(mais(i)); print(i)""",
                           ["{'a'}", "Grupo(itens={1})", "[{1, 9}, {1, 9}]", "{1, 9}", "{1}", "{1, 9}", "{1, 9}"])

    def test_names_that_the_program_already_uses(self):
        self.assert_output("""fn add(a: int, b: int) -> int { return a + b }; fn union(a: int) -> int { return a }
let set = 4; let difference = 1; print(add(set, difference)); print(union(3)); print(set([1]))""", ["5", "3", "{1}"])
        self.assert_output('fn set(d: dict[string, int], v: int) { d["a"] = v }; let d = {"a": 1}; set(d, 2); print(d)', ["{'a': 2}"])

    def test_errors(self):
        values = "os valores de um conjunto devem ser"
        self.assert_refused({
            "let s = set()": r"declare o tipo da coleção.*set\[int\]", "set([1.5])": values, "set([[1]])": values,
            "struct P { x: int }; set([P(1)])": values, "let s: set[float] = set()": values, "let s: set = set([1])": "quantidade incorreta",
            'set("abc")': "set exige uma lista", "let s = {1, 2}": r"use set\(\[a, b\]\)", 'add(set([1]), "a")': "add exige conjunto e valor",
            "add([1], 2)": "use append", "append(set([1]), 2)": "use add", "let s = set([1]); s.add(2)": r"escreva add\(s",
            "let s = set([1]); s[0] = 2": "use add", "print(set([1])[0])": "índice exige", 'print("a" in set([1]))': "não contém string",
            'remove(set([1]), "a")': "conjunto e valor", 'union(set([1]), set(["a"]))': "dois conjuntos do mesmo tipo",
            "print(set([1]) + set([1]))": r"\+ não aceita", "freeze(set([1]))": "freeze exige lista ou dicionário",
            "json_stringify(set([1]))": "JSON", "sort(set([1]))": r"use values\(conjunto\)", "map(set([1]), fn(x) => x)": r"use values\(conjunto\)",
            "let s: Set[int] = set()": r"use set\[tipo\]", "struct set { x: int }": "reservada", "type set = int": "já é um tipo",
            "const c = set([1]); fn f(s: set[int] = c) { }": "tem um conjunto, que pode mudar",
            "fn f(s: set[int] = set(range(2))) { }": "não pode chamar funções: range",
            "fn set(n: int) -> int { return n }; fn f(s: int = set(1)) { }": "não pode chamar funções: set",
            "fn f[T](x: T) -> set[T] { return set([x]) }; f(1.5)": values,
            "fn f[T](x: T) -> int { return len(set([x])) }; f(1.5)": values,
        })

    def test_untyped_programs(self):
        self.assert_refused({
            "set([1, true])": "devem ser todos", 'let s = set([1]); add(s, "a")': "devem ser todos", "add([1], 1)": "add exige conjunto",
            "union(set([1]), [1])": "union exige dois conjuntos", 'union(set([1]), set(["a"]))': "do mesmo tipo", "set(1)": "set exige uma lista",
            'let s: set[int] = set(); let t = s; add(t, "a")': r"conjunto exige set\[int\]", "print(json_stringify(set([1])))": "JSON inválido",
            'let s: set[int] = set(["a"])': r"exige set\[int\], recebeu set\[string\]", "len(1)": "ou conjunto",
        }, typed=False)
        source = 'let s = set([1, 2]); print(true in s); print("a" in s); print(remove(s, true)); print(s); let l = [set()]; add(l[0], 1); print(l)'
        self.assertEqual(output(prepare(source, ".")), ["false", "false", "false", "{1, 2}", "[{1}]"])

    def test_size_limit(self):
        for source in ("let s = set([1, 2]); add(s, 3); add(s, 3); add(s, 4)", "print(union(set([1, 2]), set([3, 4])))"):
            for code in (compile_typed(source), Compiler().program(parse_source(source))):
                with self.subTest(source=source), self.assertRaisesRegex(ValueError, "Limite de tamanho de coleção"):
                    execute(code, limits=Limits(max_collection_items=3))

    def test_rejected_value_leaves_the_set_as_it_was(self):
        state = {}
        with self.assertRaisesRegex(ValueError, "conjunto exige"):
            execute(prepare('let s: set[int] = set(); let t = [s]; add(t[0], "a")', "."), state=state)
        self.assertEqual(len(state["globals"].values["s"]), 0)


if __name__ == "__main__":
    unittest.main()
