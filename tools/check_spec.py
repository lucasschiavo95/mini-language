"""Executable examples for the Mini 2.26 specification."""
import contextlib
import io

from mini_runtime.runtime.vm import execute
from mini_runtime.tooling.runner import prepare

SPEC_VERSION = "2.26"
CASES = [
    ("match 5 { 1..5 { print(1) } else { print(2) } }; match -3 { -4..-2, 0 { print(3) } else { } }", ["1", "3"], None),
    ("match 5 { 1..5 { } 2..3 { } else { } }", None, "2..3 nunca é escolhido"),
    ("match 5 { 5..1 { } else { } }", None, "está vazia"),
    ("struct P { x: int, y: int }; enum E { A(p: P), B }; match Some(E.A(P(0, 4))) { Some(A(P(0, y))) { print(y) } Some(A(_)), Some(B) { } Nothing { } }", ["4"], None),
    ("enum E { A, B }; match Some(E.B) { Some(A) { } Nothing { } }", None, "falta Some(B)"),
    ("match Some(true) { Some(true) { } Nothing { } }", None, "falta Some(false)"),
    ("match Some(1) { Some(n), Nothing { } }", None, "não está em todas"),
    ('match Err(4) { Ok(n), Err(n) if n > 3 { print(n) } else { } }; fn f(r: Result[int, int]) -> int { return match r { Ok(n), Err(n) { n } } }; print(f(Err(2)))', ["4", "2"], None),
    ("struct P { x: int, y: list[int] }; let p = P(1, [2]); let q = copy(p, x: 5); append(q.y, 3); print(p); print(q)", ["P(x=1, y=[2, 3])", "P(x=5, y=[2, 3])"], None),
    ("let a = [1]; let b = copy(a); append(b, 2); print(a); print(b)", ["[1]", "[1, 2]"], None),
    ("fn f(n: int) -> int { while true { n += 1; if n > 5 { return n } } }; print(f(1))", ["6"], None),
    ("fn f(n: int) -> int { while true { if n > 5 { break } } }", None, "todos os caminhos"),
    ("match Some(3) { Some(n) if n > 5 { print(1) } Some(n) if n > 2 { print(n) } else { print(0) } }", ["3"], None),
    ("match Some(3) { Some(n) if n > 5 { print(1) } Nothing { } }", None, "falta Some sem condição"),
    ("match 1 { 1 { } else if true { } }", None, "else não aceita condição"),
    ("fn f(d: dict[string, int]) -> Option[int] { return Some(get(d, \"a\")? + 1) }; print(f({\"a\": 1})); print(f({\"b\": 1}))",
     ["Some(2)", "Nothing"], None),
    ("fn f() -> int { return Some(1)? }", None, "exige função que retorne Option"),
    ("let xs: list[float] = []; print(sum(xs)); print(sum([1, 2], 3)); print(any([1, 0], fn(n) => 1 // n > 0)); print(all([], fn(n: int) => n > 0))",
     ["0.0", "6", "true", "true"], None),
    ("print(sum([9223372036854775807, 1, -1]))", None, "64 bits"),
    ('struct P { x: int, y: string }; let P(a, b) = P(1, "z"); for i, P(c, _) in [P(5, "")] { print(i + c + a) }; print(b)', ["6", "z"], None),
    ("struct P { x: int, y: int }; let P(a) = P(1, 2)", None, "P tem 2 campos"),
    ("struct P { x: int }; struct Q { x: int }; let P(a) = Q(1)", None, "esperado P, recebido Q"),
    ("for i, [a, _] in [[1, 2], [3, 4]] { print(i + a) }", ["1", "4"], None),
    ("for [a, b] in [[1, 2], [3]] { print(a) }", None, "tamanho de lista incompatível"),
    ("for [a, b] in [1] { }", None, "exige lista, recebido int"),
    ("fn f(n: int = B) -> int { return n }; const A = 2; const B = A * 3; fn g() -> int { let B = 1; return f() + B }; print(g())", ["7"], None),
    ("const X = [1]; fn f(n: list[int] = X) { }", None, "constante X, que tem uma lista"),
    ("const a = 1; fn f(a: int, b: int = a) { }", None, "não pode usar parâmetros: a"),
    ('struct P[T] { xs: list[T] = []; fn mais(p, x: T) -> P[T] { append(p.xs, x); return p } }; let p: P[int] = P(); print(p.mais(1)); '
     'print(P(["a"]))', ["P(xs=[1])", "P(xs=['a'])"], None),
    ("struct P[T] { x: T }; let p = P(1); p.x = 1.5", None, "esperado int, recebido float"),
    ("struct P[T] { xs: list[T] = [] }; let p = P()", None, "declare o tipo"),
    ("struct P[T] { x: T }; print(P(1) == P(1.5))", None, "não é possível comparar"),
    ("enum E[T] { A(x: T), B }; let e: E[int] = E.B; print(match e { A(x) { x } B { 0 } })", ["0"], None),
    ("struct S[T] { x: Option[S[list[T]]] }", None, "tipos cada vez maiores"),
    ("let xs = [\n  1,\n  2,\n]\nprint(max(\n  xs[0]\n  + 5,\n  xs[1],\n))", ["6"], None),
    ("let d = {\n  1: 2,\nprint(d)", None, "'{' foi aberto na linha 1"),
    ("let x = 1\n+ 1", None, "esperado valor"),
    ("fn f(x: int) -> int { return x }; let g: fn(int) -> int = f; print(g(1)); print(map([1, 2], fn(x) => x + g(1)))",
     ["1", "[2, 3]"], None),
    ("fn f(n: int) -> fn(int) -> int { return fn(x) => x + n }; print(f(1)(2))", ["3"], None),
    ("fn f() { let n = 0; let g = fn() => n; n = 1 }", None, "guarda o valor de n"),
    ("let f = fn(x) => x", None, "declare o tipo do parâmetro x"),
    ("let f = fn(x: int) => x; print(f == f)", None, "não podem ser comparadas"),
    ("fn f() -> int { return 1 }; fn g(f: fn() -> int) -> int { return f() }; print(g(fn() => 2))", ["2"], None),
    ("print(sort_by([3, 1, 2], fn(n) => 0)); print(reduce([1, 2], 0, fn(a, n) => a - n)); print(filter([1, 2], fn(n) => n > 1))",
     ["[3, 1, 2]", "-3", "[2]"], None),
    ('const n = 4; print(n + 1)', ["5"], None),
    ('const n = 4; n = 5', None, "constante"),
    ('print(1 + 2.0)', None, "conversão explícita"),
    ('try { print(9223372036854775807 + 1) } catch e { print("overflow") }', ["overflow"], None),
    ('print(-7 % 3); print(7 % -3); print(-7.5 % 2.0)', ["2", "-2", "0.5"], None),
    ('print(1 % 0)', None, "divisão por zero"),
    ('struct P { x: int }; let p = P(1); let q = p; q.x += 2; print(p.x)', ["3"], None),
    ('let n = 2; print($"{n} {{}}")', ["2 {}"], None),
    ('print($"{[1]}")', None, "recebido list"),
    ("let a = [1]; let b = a; a += [2] + []; print(a); print(b)", ["[1, 2]", "[1]"], None),
    ('print([1] + ["a"])', None, "tipos iguais"),
    ("let i = 0; let xs = [5, 6]; [i, xs[i], _] = [1, 7, 8]; let [a, b] = xs; print([a, b, i])", ["[5, 7, 1]"], None),
    ("let a = 1; let b = 2; [a, b] = [b, a]; print([a, b])", ["[2, 1]"], None),
    ("let xs = [1]; let [a, b] = xs", None, "esperado 2, recebido 1"),
    ('print($"{2.5:.2}|{-7:05}|{"a":3}|{1:3}|{"é":^3}")', ["2.50|-0007|a  |  1| é "], None),
    ('print($"{1:.2}")', None, "casas decimais exigem float"),
    ('let t = """\n    a\n\n      "b"\n    """\nprint(t)', ["a", "", '  "b"'], None),
    ('let t = """\n  a\n b\n  """', None, "mesma indentação"),
    ('print("b" in {"a": 1}); print("a" < "b")', ["false", "true"], None),
    ("fn f() { return }; f(); print(f())", None, "não retorna valor"),
    ("enum E { A(n: int); B }; let e = E.A(2); match e { A(n) { print(n) } B { print(0) } }", ["2"], None),
    ("fn f(a: int, b: int = 2, c: int = 3) -> int { return a * b - c }; print(f(5)); print(f(5, c: 1))", ["7", "9"], None),
    ("struct P { x: int; y: int = 2 }; print(P(1)); print(P(y: 3, x: 1))", ["P(x=1, y=2)", "P(x=1, y=3)"], None),
    ('for k, v in {"a": 1} { print($"{k}{v}") }; for i, x in [5] { print(i + x) }', ["a1", "5"], None),
    ('let xs = [1, 2, 3]; print(xs[1:]); print("abc"[:-1])', ["[2, 3]", "ab"], None),
    ("print(-7 // 2); print(1.0 // 2.0)", None, "// exige int"),
    ("print(-7 // 2); print(round(2.5)); print(round(2.345, 1)); print(floor(-0.5))", ["-4", "2", "2.3", "-1"], None),
    ("fn f(a: int = 1, b: int) { }", None, "b precisa de um valor padrão"),
    ("enum E { A; B }; match E.A { A { } }", None, "match incompleto: falta B"),
    ('try { fail("x") } catch e { print(e) }', ["x"], None),
    ('match parse_int("7") { Ok(n) { print(n) } Err(e) { print(e) } }', ["7"], None),
    ('match parse_int("7") { Ok(n) { print(n) } }', None, "match incompleto: falta Err"),
    ('match 5 { 1, 5 { print("a") } else { print("b") } }', ["a"], None),
    ('let n = 3; let a = if n > 2 { let d = n * 2; d } else { 0 }; print(a + 1)', ["7"], None),
    ('print(match parse_int("x") { Ok(n) { n } Err(e) { -1 } })', ["-1"], None),
    ('let a = if true { 1 } else { fail("x") }; print(a)', ["1"], None),
    ('let a = if true { 1 }', None, "um if usado como valor precisa de else"),
    ('let a = if true { 1 } else { "x" }', None, "os blocos do if dão tipos diferentes: int e string"),
    ('while true { let a = if true { break } else { 1 } }', None, "break não pode sair"),
    ('print(pow(2, 10)); print(pow(4.0, 0.5)); print(pow(0, 0))', ["1024", "2.0", "1"], None),
    ("print(pow(2, 63))", None, "64 bits"),
    ("print(pow(2, -1))", None, "expoente a partir de 0"),
    ('random_seed(42); print(random_int(1, 6)); print(random_int(1, 6)); print(shuffle([1, 2, 3]))', ["2", "2", "[2, 3, 1]"], None),
    (r'print(regex_find("a12", "([a-z])(\\d+?)")); print(regex_find_all("a1b22", "\\d+"))', ["Some(['a1', 'a', '1'])", "['1', '22']"], None),
    ('print(regex_replace("abxd", "x*", "-"))', ["-a-b--d-"], None),
    ('print(regex_test("a", "(a"))', None, "Expressão regular inválida na posição 1"),
    ('struct C { n: int; fn mais(c, v: int = 1) -> C { c.n += v; return c } }; let c = C(1); print(c.mais().mais(v: 5).n); print(c.n)', ["7", "7"], None),
    ("enum E { A, B(n: int); fn valor(e) -> int { return match e { A { 0 } B(n) { n } } } }; print(E.A.valor() + E.B(3).valor())", ["3"], None),
    ("struct C { n: int; fn n(c) { } }", None, "C já tem n"),
    ("struct C { n: int; fn f() { } }", None, "precisa de um primeiro parâmetro"),
    ("struct C { n: int; fn f(c) { } }; let g = C(1).f", None, "é um método de C"),
    ('let xs = [1]; let f = freeze(xs); xs[0] = 2; print(f[0])', ["1"], None),
    ('let f = freeze([1]); f[0] = 2', None, "atribuição por índice"),
    ('print(unwrap(to_int("42")))', ["42"], None),
    ("if let Some(n) = find([4, 5], 5) { print(n) } else { print(9) }; if let 1..3, 7 = 8 { print(1) } else if let 8 = 8 { print(2) }", ["1", "2"], None),
    ("let n = 0; while let Some(i) = find([4, 5][n:], 5) { n += 1; print(i) }; let v = if let Ok(x) = parse_int(\"a\") { x } else { -1 }; print(v)", ["1", "0", "-1"], None),
    ("let v = if let Some(x) = find([1], 1) { x }", None, "precisa de else"),
    ("if let Some(x) = find([1], 2) { } else { print(x) }", None, "variável não declarada: x"),
    ("fn f(x: Dois) -> P { return P(x) }; type Dois = list[Um]; type Um = int; struct Q { v: Dois }; type P = Q; print(f([1])); if let P(v) = Q([2]) { print(v) }", ["Q(v=[1])", "[2]"], None),
    ("type A = list[B]; type B = Option[A]", None, "é feito dele mesmo"),
    ("type A = int; type A = int", None, "nome já declarado: A"),
    ("type int = string", None, "já é um tipo da linguagem"),
    ("let type = 1; print(type)", ["1"], None),
    ("print(count([1, 2, 3], fn(n) => n > 1)); print(min([3, 1, 2])); print(max(\"a\", \"é\")); print(unique([2, 1, 2])); print(repeat([0], 2)); print(repeat(\"a\", -1) + \"b\")",
     ["2", "1", "é", "[2, 1]", "[0, 0]", "b"], None),
    ("let v: list[int] = []; print(max(v))", None, "max exige uma lista com elementos"),
    ("print(char_code(\"é\")); print(char_from_code(128512))", ["233", "😀"], None),
    ("print(char_from_code(55296))", None, "código Unicode"),
    ("let s = set([3, 1, 3]); print(s); print(add(s, 1)); print(add(s, 2)); print(remove(s, 3)); print(remove(s, 3)); print(add(s, 3)); print(s); print(3 in s); print(len(s))",
     ["{3, 1}", "false", "true", "true", "false", "true", "{1, 2, 3}", "true", "3"], None),
    ("let a = set([1, 2, 3]); let b = set([4, 3, 1]); print(union(a, b)); print(intersection(a, b)); print(difference(a, b)); print(a == b); print(set([1, 2]) == set([2, 1]))",
     ["{1, 2, 3, 4}", "{1, 3}", "{2}", "false", "true"], None),
    ("fn f(s: set[string] = set()) -> set[string] { add(s, \"a\"); return s }; print(f()); print(f()); let v: set[int] = set(); print(v); for x in f() { print(x) }",
     ["{'a'}", "{'a'}", "set()", "a"], None),
    ("fn add(a: int, b: int) -> int { return a + b }; print(add(1, 2))", ["3"], None),
    ('test "a" { fail("x") }; test "b" { let n: int = "a" }; let test = 1; print(test)', ["1"], None),
    ('fn f() { test "a" { } }', None, "nível principal"),
    ('test "a" { }; test "a" { }', None, "já existe um teste"),
    ("let s = set([1.5])", None, "devem ser string, int ou bool"),
    ("let s = set()", None, "declare o tipo da coleção"),
    ("let s = set([1]); print(s[0])", None, "índice exige"),
    ("let t = (\"a\", (1, true)); print(t); print(t[1][0]); print(t == (\"a\", (1, true))); let (a, _) = t; print(a)",
     ["('a', (1, True))", "1", "true", "a"], None),
    ("let a = 1; let b = 2; (a, b) = (b, a); print((a, b)); for (x, y) in [(1, \"u\")] { print(x); print(y) }", ["(2, 1)", "1", "u"], None),
    ("print(zip([1, 2, 3], [\"a\", \"b\"])); for i, (n, _) in zip([5], [6]) { print(i + n) }", ["[(1, 'a'), (2, 'b')]", "5"], None),
    ("match (3, false) { (0, _) { print(0) } (n, true) { print(n) } (1..5, _), (_, false) { print(\"b\") } }", ["b"], None),
    ("fn zip(a: int) -> int { return a }; print(zip(2))", ["2"], None),
    ("let t = (1, 2); t[0] = 3", None, "uma tupla não muda"),
    ("let t = (1, 2); let i = 0; print(t[i])", None, "um número escrito no código"),
    ("let (a, b) = (1, 2, 3)", None, "esperado uma tupla de 2 valores"),
    ("print((1, 2) < (2, 3))", None, "não aceita"),
    ("let d = {(1, 2): 3}", None, "chaves devem ser"),
]


def check_case(source, expected, error):
    output = io.StringIO()
    try:
        with contextlib.redirect_stdout(output):
            execute(prepare(source, ".", typed=True, optimize=True))
    except ValueError as failure:
        if error and error in str(failure):
            return
        raise AssertionError(f"Erro inesperado: {failure}") from failure
    if error or output.getvalue().splitlines() != expected:
        raise AssertionError(f"Resultado inesperado: {output.getvalue()!r}")


def main():
    for source, expected, error in CASES:
        check_case(source, expected, error)
    print(f"Especificação {SPEC_VERSION}: {len(CASES)} casos passaram.")


if __name__ == "__main__":
    main()
