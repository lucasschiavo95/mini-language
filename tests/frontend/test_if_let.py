"""if let, while let and other names for types."""
from mini_runtime.frontend.formatter import format_source
from tests.support import MiniTestCase


class IfLetTests(MiniTestCase):
    PREFIX = "struct P { x: int, y: Option[int] }; enum E { A(n: int, p: P), B, C(s: string) }; "

    def test_block_of_the_case_that_fits(self):
        self.assert_output("""
fn show(e: E) -> string {
    if let A(n, P(x, Some(y))) = e { return $"{n + x + y}" }
    else if let B, C(_) = e { return "b" }
    return "resto"
}
print(show(E.A(1, P(2, Some(3))))); print(show(E.A(1, P(2, Nothing())))); print(show(E.B))
if let 1..3, 7 = 7 { print("faixa") }
if let "a" = "b" { print("a") }
else { print("outro") }
if let P(x, _) = P(4, Nothing()) { print(x) }
""", ["6", "resto", "b", "faixa", "outro", "4"])

    def test_value(self):
        self.assert_output("""
let v = if let Ok(n) = parse_int("4") { n } else if let Some(i) = find([1], 1) { i } else { -1 }
print(v)
print(map(["1", "x"], fn(t) => if let Ok(n) = parse_int(t) { n } else { 0 }))
""", ["4", "[1, 0]"])

    def test_loop(self):
        self.assert_output("""
fn pop(xs: list[int]) -> Option[int] { return if len(xs) > 0 { Some(remove(xs, 0)) } else { Nothing() } }
let xs = [1, 2, 3, 4, 5]
let kept: list[fn() -> int] = []
while let Some(x) = pop(xs) {
    if x == 2 { continue }
    append(kept, fn() => x * 10)
    if x == 4 { break }
}
print(xs)
print(map(kept, fn(f) => f()))
fn first(r: Result[int, string]) -> Result[int, string] {
    while let Ok(n) = r { let m = r?; return Ok(n + m) }
    return r
}
print(first(Ok(2))); print(first(Err("x")))
""", ["[5]", "[10, 30, 40]", "Ok(4)", "Err(x)"])

    def test_errors(self):
        self.assert_refused({
            "if let x = find([1], 1) { }": r"recebido Option\[int\]; para usar o valor, escreva Some\(x\)",
            'if let n = parse_int("1") { }': r"escreva Ok\(n\)",
            "if let n = 1 { }": "recebido int$",
            "let v = if let Some(x) = find([1], 1) { x }": "Linha 1, coluna .*: um if usado como valor precisa de else",
            "let v = if let Some(x) = find([1], 1) { x } else { }": "cada bloco de um if usado como valor",
            "if let Some(x) = find([1], 1) { } else { print(x) }": "variável não declarada: x",
            "if let Some(x) == 1 { }": "esperado '='",
            "if let Some(x) = 3 { }": "os casos exigem Option, recebido int",
            "while let Some(x) = [1] { }": "os casos exigem Option",
            "fn f() -> int { while let Some(x) = find([1], 1) { return x } }": "todos os caminhos",
            "print(if let Some(x) = find([1], 1) { return x } else { 1 })": "return não pode sair",
        })


class TypeAliasTests(MiniTestCase):
    def test_same_type(self):
        self.assert_output("""
fn mean(all: Grades, name: string) -> float { return if let Some(xs) = get(all, name) { sum(xs) / len(xs) } else { 0.0 } }
type Grades = dict[string, Row]
type Row = list[int]
type Test = fn(int) -> bool
let all: Grades = {"Ana": [7, 8]}
let plain: dict[string, list[int]] = all
print(mean(plain, "Ana"))
let even: Test = fn(x) => x % 2 == 0
print(filter([1, 2], even))
fn one[T](xs: list[T], of: Row) -> T { return xs[of[0]] }
print(one(["a", "b"], [1]))
struct Node { v: int, next: Link }
type Link = Option[Node]
let at: Link = Some(Node(1, Some(Node(2, Nothing()))))
while let Some(node) = at { print(node.v); at = node.next }
""", ["7.5", "[2]", "b", "1", "2"])

    def test_names_that_create_values(self):
        self.write("shapes", """
struct Point { x: int, y: int = 2 }
enum Color { Red, Tone(n: int), fn name(c) -> string { return match c { Red { "red" } Tone(n) { $"tone {n}" } } } }
type P = Point; type C = Color; type Ps = list[P]
fn some() -> Ps { return [P(1), P(3, 4)] }
fn red() -> C { return C.Red }
""")
        self.assert_output("""
import shapes
import shapes as s
type Q = shapes.P; type D = E; type E = s.C
let all: shapes.Ps = shapes.some()
append(all, Q(5)); append(all, s.P(7, y: 8))
for Q(x, y) in all { print(x * y) }
for c in [D.Tone(3), E.Red, shapes.red(), s.C.Tone(9)] { if let Tone(n) = c { print(n) } else { print(c.name()) } }
print(D.Red.name())
if let Some(shapes.P(a, _)) = Some(Q(6)) { print(a) }
""", ["2", "12", "10", "56", "3", "red", "red", "9", "red", "6"])

    def test_type_is_an_ordinary_name(self):
        self.assert_output("struct P { type: int }; fn type(type: int) -> int { return type + 1 }; print(type(P(1).type))\n"
                           "let type = 3\ntype = type + 1\nprint(type)", ["2", "4"])

    def test_errors(self):
        self.write("m", "type A = Hidden\nstruct Hidden { }")
        self.assert_refused({
            "type A = B; type B = list[A]": "o tipo A é feito dele mesmo; use uma struct",
            "type A = A": "feito dele mesmo",
            "type A = Foo": "tipo desconhecido: Foo",
            "type A = list": "quantidade incorreta de tipos em list",
            "type int = string": "int já é um tipo da linguagem",
            "type A = int; type A = string": "Linha 1, coluna 15: nome já declarado: A",
            "struct A { }; type A = int": "nome já declarado: A",
            "type A = int; fn A() { }": "nome já declarado: A",
            "type A[T] = list[T]": "type não aceita parâmetros de tipo",
            "type A = int; let x: A[int] = 3": "A não recebe tipos, pois é outro nome para int",
            'type A = int; let x: A = "a"': "esperado int, recebido string",
            "type A = list[int]; print(A(1))": r"A não cria valores, pois é outro nome para list\[int\]",
            "type A = int; fn f[A](x: A) { }": "parâmetro de tipo duplicado",
            "fn f() { type A = int }": "tipos devem ser declarados no nível principal",
            "import m; let x: m.B = 1": "tipo desconhecido",
            "type A0 = int" + "".join(f"; type A{i} = fn(A{i - 1}, A{i - 1})" for i in range(1, 60)): "o tipo A.* é grande demais",
            "".join(f"type A{i} = A{i + 1}; " for i in range(300)) + "type A300 = int": "o tipo A.* é grande demais",
        })

    def test_formatting(self):
        source = "type A = int\nif let Some(x) = find([1], 1) {\nprint(x)\n}\nwhile let Nothing = find([1], 1) {\nbreak\n}\n"
        self.assertEqual(format_source(source), source.replace("\nprint", "\n    print").replace("\nbreak", "\n    break"))
