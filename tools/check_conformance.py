"""Compare supported Mini programs on the VM and the native C backend."""
import contextlib
import io
import os
from pathlib import Path
import subprocess
import tempfile
from unittest import mock

from mini_runtime.frontend.compiler import parse_source
from mini_runtime.frontend.modules import link
from mini_runtime.frontend.optimizer import fold
from mini_runtime.native.generator import build, emit_c
from mini_runtime.runtime import hot_code
from mini_runtime.runtime.vm import execute
from mini_runtime.tooling.runner import prepare


CASES = {
    "arithmetic": "print(2 + 3 * 4); print(5 / 2); print(-3)",
    "remainder": "print(-7 % 3); print(7 % -3); print(-7.5 % 2.0); print(-6.0 % 3.0); print(6.0 % -3.0); "
                 "print(-9223372036854775808 % -1); print(-9223372036854775808 % 9223372036854775807)",
    "match": 'fn f(r: Result[int, string]) -> string { match r { Ok(n) { match n % 3 { 0 { return "zero" } '
             '1, 2 { return "resto" } else { return "?" } } } Err(e) { return e } } }; '
             'print(f(to_int("9"))); print(f(to_int("7"))); print(f(to_int("x"))); '
             'for i in range(5) { match i { 1 { continue } 3 { break } else { print(i) } } }; '
             'match get({"x": "a"}, "x") { Some(s) { match s { "a" { print("achou") } else { } } } Nothing { } }',
    "else_if": 'fn f(n: int) -> int { if n < 0 { return -1 } else if n == 0 { return 0 } else { return 1 } }; '
               "print(f(-2)); print(f(0)); print(f(2))",
    "generic_literals": "fn f[T](xs: list[T], x: T) -> T { if len(xs) > 1 { return xs[0] } else { return x } }; "
                        'print(f([4, 5], 0)); print(f(["a"], "b"))',
    "assignment": 'struct P { x: int; ys: list[int] }; let p = P(1, [1, 2]); let c = [0]; '
                  "fn i() -> int { c[0] += 1; return 1 }; fn up(q: P) { if q.x > 5 { return }; q.x += 5 }; "
                  'up(p); up(p); p.ys[i()] *= -3; print(p); print(c); let d = {"a": 1.5}; d["a"] /= 2.0; print(d); '
                  'p.ys = []; print(len(p.ys)); let s = "a"; s += "b"; print(s)',
    "bits": 'const A = 1 << 3; fn sh(x: int, n: int) -> int { return x << n } fn sr(x: int, n: int) -> int { return x >> n } let xs = [1, -1, 0, 9223372036854775807, -9223372036854775807 - 1, 255]; '
            'for x in xs { print([~x, x & 0xF0, x | 256, x ^ -1, sr(x, 63), sr(x, 1), sh(x, 0)]); print($"{x:x}|{x:X}|{x:o}|{x:b}|{x:>20x}|{x:020x}|{x:<5b}|") } '
            'for p in [(1, 62), (1, 63), (-1, 63), (-2, 63), (3, 62), (1, 64), (1, -1), (0, 63)] { try { print(sh(p[0], p[1])) } catch e { print("erro") }; try { print(sr(p[0], p[1])) } catch e { print("erro") } } '
            'let m = 0; for i in range(40) { m |= A << i; m ^= i }; m &= ~2; m >>= 3; m <<= 1; xs[0] <<= 4; print([m, xs[0], 1 | 2 ^ 3 & 6 << 1]); print(m & 1 == 0)',
    "number_bases": 'for [t, b] in [["ff8800", "16"], ["0xFF", "16"], ["-0XfF", "16"], ["0x", "16"], ["", "16"], [" +7F ", "16"], ["0x0x1", "16"], ["0b1", "16"], ["0b101", "2"], ["102", "2"], ["0o755", "8"], '
                    '["zZ", "36"], ["0x1", "10"], ["1_0", "16"], ["7fffffffffffffff", "16"], ["8000000000000000", "16"], ["-8000000000000000", "16"], ["000", "3"], ["é", "36"], ["1", "37"]] '
                    '{ try { print(match parse_int(t, unwrap(parse_int(b))) { Ok(n) { $"{n}" } Err(e) { e } }) } catch e { print("base") } }',
    "regular_expressions": r'let t = "Ana: (21) 99999-1234, João: (11) 98888-4321"; print(regex_test(t, "\\d{5}-\\d{4}")); print(regex_test(t, "^\\d")); print(regex_find(t, "(\\w+): \\((\\d+)\\)")); '
                           r'print(regex_find("ab", "(a)|(b)")); print(regex_find("a", "x")); print(regex_find_all(t, "\\d+-\\d+")); print(regex_find_all("ação, café 漢字 😀", "\\w+|[^\\s\\w]")); print(regex_replace("2026-12-23", "(\\d+)-(\\d+)-(\\d+)", "$3/$2/$1 $$ $0")); '
                           r'print(regex_replace("abxd", "x*", "-")); print(regex_replace("éa", "", "$0-")); print(regex_find_all("foo_bar a-b", "\\b\\w|\\Bo+?")); print(regex_find_all("aaaa", "(?:a|b){2,3}?")); print(map(["a1", "b"], fn(s) => regex_test(s, "\\d"))); '
                           r'fn f(p: string) { try { print(regex_test("a", p)) } catch e { print(e) } }; for p in ["(a", "a)", "[a", "a**", "*a", "^+", "(?=a)", "\\1", "\\é", "a{3,1}", "[z-a]", "[\\d-z]", "{", "a{", "a{1", "a{2000}", "a\\", "(?:a{100}){100}", repeat("a", 1001), repeat("(a)", 51), repeat("(?:", 60)] { f(p) }; '
                           r'for n in ["$1", "$x", "$"] { try { print(regex_replace("a", "a", n)) } catch e { print(e) } }; for i in range(80) { if regex_test($"{i}", $"^{i % 40}$") { print(i) } }; print(regex_test(repeat("a", 2000), "(a+)+b"))',
    "letter_case": 'let t = "Ação ß ŉ ﬃ ǆ İ ı ſ ΑΣ ΑΣΑ Σ Σ. A-Σ A:Σ ΐ 𐐀 漢 😀 Ⅷ ⓐ"; print(upper(t)); print(lower(t)); print(upper(lower(t))); print(map(["é", "Ü1"], upper)); print(upper("")); '
                   'print(sort_by(["b", "A", "é"], fn(a) => lower(a))); print(lower(repeat("ÁÇ", 3000)) == repeat("áç", 3000))',
    "options": 'for a in [["--n", "1", "--é=a=b"], ["--n"], ["--n", "--é"], ["--n="], ["--n=1", "--n", "2"], ["--x"], ["x"], [""], ["--"], ["--=1"]] { '
               'print(parse_options(a, ["n", "é"])); print(has_flag(a, "--n")) }; print(is_ok(parse_options([], []))); print(options_help("p", ["n", "é"])); '
               'for o in [["n", "n"], ["help"], [""], ["a b"], ["a-b_1", "漢"], ["😀"]] { print(parse_options([], o)) }; print(options_help("", []))',
    "paths": r'let ps = ["", ".", "..", "a", "a/b/", "a//b/./c.txt", "./x", "a/..", "/", "/a", "/a/b", "C:a", "C:\\a\\b", "a\\b", "C:/", "é/ç", ".x"]; '
             r'for p in ps { print($"{path_name(p)}|{path_parent(p)}"); for q in ps { print(join_path(p, q)) } }; print(map(ps, path_name)); print(len(cwd()) > 0)',
    "json": r'let t = "{\"a\": [1, 2.50, true, null, \"é\\n\\ud83d\\ude00\"], \"g\": 12345678901234567890, \"n\": -0, \"a\": {\"b\": 1e5}}"; let j = unwrap(json_parse(t)); '
            r'print(j); print([j]); print(json_stringify({"x": [j, j]})); for k in ["a", "g", "n", "z"] { print(json_get(j, k)) }; print(json_as_int(unwrap(json_get(j, "g")))); '
            r'print(j == unwrap(json_parse(json_stringify(j)))); for i in range(len(t)) { print(json_parse(slice(t, 0, i))) }; for e in ["[1,]", "{\"a\":1 ,}", "[1 2]", "\n nul", "NaN", "1e999", "[[]", "01", "\"\\ud800\"", "\"\\x\""] { print(json_parse(e)) }',
    "json into structures": r'struct A { x: int, d: dict[string, float], n: Option[string], xs: list[int] = [1], j: json = {"a": [1, "b"]} }; struct B[T] { a: list[A], v: T, w: list[T] = [] }; '
                            r'for t in ["{\"a\": [{\"x\": 1, \"d\": {\"k\": 2}}], \"v\": [\"é\"]}", "{\"a\": [{\"x\": 1, \"d\": {\"k\": \"2\"}}]}", "{\"a\": [{}]}", "{\"a\": []}", "[]", "{"] { '
                            r'let b: Result[B[list[string]], string] = from_json(t); print(b); if let Ok(c) = b { append(c.a[0].xs, 2); append(c.w, []); print(c); print(json_stringify(c)) } }',
    "json readers": r'for t in ["{\"a\": 1, \"é\": [2], \"a\": 3}", "{}", "[]", "[1, [true], {\"b\": null}]", "8", "-0", "2.50", "9007199254740993", "18014398509481985", "false", "null", "\"1\""] { '
                    r'let v = unwrap(json_parse(t)); print(json_keys(v)); print(json_as_list(v)); print(json_as_float(v)); print(json_as_bool(v)); print(json_as_int(v)) }; '
                    r'let j = unwrap(json_parse("[1, 2]")); let xs = unwrap(json_as_list(j)); append(xs, j); print(xs); print(j); print(map(xs, json_as_float)); print(json_as_float(unwrap(json_parse(repeat("9", 400)))))',
    "processes": 'let nada: list[string] = []; print(run_process(nada)); print(run_process([""]))',
    "dates": r'let ds = ["2026-01-31", "20260131", "2026-W05-6", "2026W056", "2026-W05", "2026-W54", "2020-W53-7", "2026-02-30", "2024-02-29", "2100-02-29", "2026-13-01", "0000-01-01", "0001-01-01", "9999-12-31T23:59:59.999999", "2026-01-31T10", "2026-01-31 10:20", "2026-01-31T102030.5", "2026-01-31T10:20:30,1234567Z", "2026-01-31T10:20:30-03:00", "2026-01-31t10:20 +0530", "0001-01-01T00:00+00:01", "9999-12-31T23:59-00:01", "2026-01-31T24:00", "2026-01-31T10:20:60", "2026-01-31T10+24", "", "x", "2026-1-1", "2026-01-3", "2026-0131", "2026-01-31T", "2026-01-31T1020:30", "2026-01-31x10:20", " 2026-01-31", "2026-01-31T10:20:30.", "2026-01-31T10:20.5", "2026-01-31Z", "2026-01-31T10Zx", "é"]; '
             r'for d in ds { print(date_add_days(d, 0)); print(date_add_days(d, 29)); print(date_add_days(d, -400000)); print(date_diff_seconds(d, "2024-02-29T12:00:00.1")); print(date_diff_seconds("2024-02-29", d)) }; '
             r'print(date_add_days("2026-01-31", 9223372036854775807)); print(len(now_utc()) > 24); print(log_info("a"))',
    "separators": 'let v = 1234567.5; let n = -9876543; let p = 999; print($"{v:.,2}|{v:,.2}|{v:,2}|{v:.}|{v:,}|{n:.}|{n:,}|{p:.}|{1000:,}|{0:.}"); '
                  'print($"{v:15.,2}|{v:<15.,2}|{v:^16,.2}|{n:12.}|{n:<12,}|{1.0e20:,}|{1.5e300:.}|{1.0e20:.,1}|{v:012,2}|{-1.5:08,2}|"); '
                  'print($"{-0.001:.,2}|{-1000.0:.,0}|{999999.995:.,2}|{-9223372036854775807:.}|{0.5:.}|{-123456.0:.,3}|{12345678901234567.0:,}")',
    "formats": 'let n = -3; let s = "ação"; let x = 1234.565; print($"{x:.2}|{x:12.1}|{x:<9.0}|{0.0 - x:012.3}|{n:4}|{n:04}|{n:<4}|{n:^5}|"); '
               'print($"{s:6}|{s:>6}|{s:^7}|{s:2}|{n < 0:^6}|{-0.001:.2}|{1.0e300:.0}|{0.5:.0}|{x:1}")',
    "multiline": 'fn f(a: string) -> string { return $"""\n      <{a:>3}>\n\n        "{{}}"\t\\u00e9 \\"""\n      """ }\nprint(f("x")); print("""\n """); '
                 'print(len("""\n a\n b\n """))',
    "interpolation": 'let n = -3; let s = "é"; print($"{n} {s} {2.0} {n < 0} {{}}"); print($"{n}"); print($"")',
    "membership": 'print("é" in "café"); print([1] in [[2], [1]]); print("b" not in {"a": 1}); print(1 in []); '
                  'print("a" < "b"); print("é" > "z"); print(-1 in [1, -1]); print(1 in freeze({1: "a"}))',
    "fail": 'fn f(n: int) -> int { if n < 0 { fail($"negativo {n}") }; return n }; fn g() -> int { fail("g") }; '
            'try { print(f(-1)) } catch e { print(e) }; try { try { g() } finally { '
            'let s = ""; for i in range(3000) { s = $"{s}{i}" }; print(len(s)) } } catch e { print(e) }; '
            'for i in range(3) { try { fail($"n{i}") } catch e { let t = ""; for j in range(900) { t = t + $"{j}" }; print(e) } }',
    "ordering": 'let xs = [3, -1, 2, 10, 0, 7, 7]; print(sort(xs)); print(sort(["b", "é", "a", "😀", ""])); '
                "print(sort([2.5, 0.0, -0.0, -1.5])); print(slice(xs, 1, -2)); print(slice(xs, -99)); print(slice(xs, 9)); "
                'print(slice("ação😀", 1, -1)); print(remove(xs, -1)); print(xs); print(min(-1, 2)); print(max(1.5, 0.5)); '
                'print(replace("banana", "an", "")); print(replace("aa", "a", "é😀"))',
    "removal": "let d = {-1: -1}; for i in range(40) { d[i] = i * i }; for i in range(0, 40, 3) { remove(d, i) }; "
               "print(len(d)); print(d); print(3 in d); print(4 in d); d[3] = 1; print(d[3]); print(d[38]); "
               'try { remove(d, 6) } catch e { print("sem chave") }',
    "cycles": "struct N { v: int; next: Option[N]; all: list[N]; by: dict[int, N] }; "
              "let a = N(1, Nothing(), [], {}); let b = N(2, Some(a), [], {}); append(b.all, a); b.by[0] = a; "
              "for i in range(5) { try { if i == 0 { a.next = Some(b) } else if i == 1 { append(a.all, b) } "
              "else if i == 2 { a.by[1] = b } else if i == 3 { b.all[0] = b } else { a.next = Some(N(3, Nothing(), [], {})) }; "
              'print("ok") } catch e { print("ciclo") } }; print(len(b.all)); print(is_some(a.next)); print(b.all[0].v)',
    "enums": "enum F { C(r: float); R(l: float, a: float); P; T(n: string, b: bool, i: int) }; "
             "fn area(f: F) -> float { match f { C(r) { return r * r } R(l, _) { return l } P, T { return -1.0 } } }; "
             'let fs = [F.C(2.0), F.R(a: 1.0, l: 3.0), F.P, F.T("é", true, -3)]; for f in fs { print(area(f)); print(f) }; '
             "print(fs); print(F.P == F.P); print(F.C(1.0) == F.C(2.0)); print(F.C(1.0) != F.P); print(fs[3] in fs); "
             'print({"a": F.P}); print(Some(F.C(1.0))); match fs[3] { T(n, b, i) { print(n); print(b); print(i) } else { } }',
    "enum_tree": "enum T { L(v: int); N(a: T, b: T) }; struct S { t: T; next: Option[S] }; "
                 "fn build(n: int) -> T { if n == 0 { return T.L(1) }; return T.N(build(n - 1), build(n - 1)) }; "
                 "fn sum(t: T) -> int { match t { L(v) { return v } N(a, b) { return sum(a) + sum(b) } } }; "
                 "for i in range(4) { print(sum(build(7))) }; print(build(2)); print(build(3) == build(3)); "
                 "print(S(build(1), Some(S(T.L(2), Nothing())))); print([S(T.L(2), Nothing())])",
    "enum_cycles": "enum N { L(xs: list[N]); D(d: dict[int, N]); E }; let xs = [N.E]; let d = {1: N.E}; "
                   'try { append(xs, N.L(xs)) } catch e { print("ciclo") }; append(xs, N.D(d)); '
                   'try { d[2] = N.L(xs) } catch e { print("ciclo") }; print(len(xs)); print(len(d))',
    "defaults": "struct P { x: int }; enum E { A(n: int); B }; "
                'fn f(s: string = "é", n: int = -2 * 3, p: P = P(1), e: E = E.A(4), xs: list[int] = [], o: Option[P] = Nothing(), '
                'd: dict[string, float] = {"a": 1.5}) -> int { append(xs, n); p.x += 1; d["b"] = 2.0; print($"{s} {n} {p.x}"); '
                "print(e); print(o); print(d); return len(xs) }; print(f()); print(f()); print(f(n: 1, xs: [1, 2])); "
                'print(f("a", 7, e: E.B)); fn g[T](x: T, xs: list[T] = []) -> int { return len(xs) }; print(g(1)); print(g("a", ["b"]))',
    "field_defaults": 'struct A { s: string = "é"; n: int = -1; xs: list[int] = [] }; '
                      "struct B { k: int; a: A = A(n: 2); next: Option[B] = Nothing() }; let x = B(1); let y = B(2, next: Some(x)); "
                      "append(x.a.xs, 5); x.a.n += 1; print(x); print(y); print(B(3)); print(A() == A()); print([A()])",
    "pairs": 'let d = {"a": 1, "é": 2, "c": 3}; for k, v in d { if v == 2 { d["z"] = 9 }; print($"{k}={v}") }; '
             'for i, x in ["a", "b", "c"] { if i == 1 { continue }; print($"{i} {x}") }; for i, c in "ação" { print($"{i}{c}") }; '
             'for k, v in freeze({"x": [1, 2]}) { print(k); print(v); print(v[1]) }; for i, v in freeze([5, 6]) { print(i * v) }; '
             "fn f(d: dict[string, list[int]], n: int) -> string { for k, v in d { try { if n in v { return k } } "
             'finally { print("f") } }; return "" }; print(f({"p": [1], "q": [2, 3]}, 3)); '
             'for i in range(3) { for k, v in d { let t = ""; for j, n in range(350) { t = t + $"{j}{k}" }; if v > 2 { break }; print(len(t)) } }',
    "list_joins": 'let xs = [1, 2]; let ys = xs; xs += [3] + []; print(xs); print(ys); print(["é"] + ["b"] + ["c"]); let vazia: list[float] = [] + []; '
                  'print(vazia + [1.5]); print([Nothing()] + [Some(1)]); print([[1]] + [[]]); let fs = [fn(x: int) => x + 1]; fs += [fn(x) => x * 9]; print(fs[1](2))',
    "unpacking": 'struct P { a: int; b: list[int] }; fn f[T](xs: list[T]) -> list[T] { let [a, _, b]: list[T] = xs; return [b, a] } print(f(["a", "b", "c"])); print(f([1.5, 2.5, 3.5])); '
                 'let a = 1; let b = 2; [a, b] = [b, a]; print([a, b]); let xs = [1, 2, 3]; [xs[1], xs[0]] = xs[:2]; print(xs); let p = P(1, [0, 0]); [p.a, p.b[p.a - 7], a] = [8, 9, a]; print(p.a); print(p.b); '
                 'const [c, d] = freeze([1, 2]); print(c + d); for i in range(3) { let [u, v] = [i, a]; if u == 1 { continue }; print(u + v) } '
                 'try { let [m] = xs; print(m) } catch e { print("tamanho") } finally { [a, b] = [0, 0] } print(a + b)',
    "if_let": 'struct P { x: int; o: Option[int] }; enum E { A(n: int, p: P); B; C(s: string); fn f(e) -> int { return if let A(n, P(x, Some(y))) = e { n + x + y } else { -1 } } }; type D = E; type Es = list[D]; '
              'let es: Es = [D.A(1, P(2, Some(3))), D.A(1, P(2, Nothing())), D.B, E.C("z")]; for e in es { print(e.f()); if let B, C(_) = e { print("b") } else if let A(_, P(_, Nothing)) = e { print("n") } }; '
              'fn pop(xs: list[string]) -> Option[string] { return if len(xs) > 0 { Some(remove(xs, 0)) } else { Nothing() } }; let q = ["a", "b", "c", "d"]; let fs: list[fn() -> string] = []; '
              'while let Some(s) = pop(q) { if s == "b" { continue }; append(fs, fn() => s + "!"); if s == "c" { break } }; print(q); print(map(fs, fn(f) => f())); '
              'fn g(r: Result[int, string]) -> Result[int, string] { while let Ok(n) = r { let m = r?; return Ok(n + m) }; return r }; print(g(Ok(2))); print(g(Err("x")))',
    "list_functions": 'print(min([3, 1, 2])); print(max([3.5, -1.0])); print(min(["b", "ã", "a😀"])); print(max("b", "a")); print(min(1.5, 0.5)); let v: list[string] = []; print(unique(v)); '
              'print(unique([3, 1, 3, -2, 1])); print(unique(["b", "a", "b", "é", "é", ""])); print(unique([1.5, 0.0, -0.0, 1.5])); print(repeat("é😀", 3)); print(repeat("a", -1)); print(repeat([[1]], 2)); print(repeat(v, 9)); '
              'let m = repeat([[0]], 2); append(m[0], 1); print(m); print(count([1, 2, 3], fn(x) => x % 2 == 1)); print(count(v, fn(x) => true)); print(reduce([4, 9], 0, max)); print(map(["a", "é", "€", "😀"], char_code)); '
              'print(map([97, 233, 8364, 128512, 1114111], char_from_code)[:4]); fn t(f: fn() -> string) { try { print(f()) } catch e { print("erro") } }; let e: list[float] = []; t(fn() => $"{min(e)}"); t(fn() => $"{max(v)}"); '
              't(fn() => $"{char_code("")}"); t(fn() => $"{char_code("ab")}"); for c in [0, -1, 55296, 57343, 1114112] { t(fn() => char_from_code(c)) }',
    "sets": 'struct T[K] { v: set[K]; n: dict[K, int] = {} }; fn todos[K](xs: list[K]) -> set[K] { let s: set[K] = set(); for x in xs { add(s, x) }; return s }; '
            'let s = set([3, 1, 3, -2]); print(s); print(add(s, 1)); print(add(s, 9)); print(remove(s, 3)); print(remove(s, 3)); print(s); for i, x in s { print(i * x) }; print(todos(["é", "a", "é", "😀"])); '
            'print(todos([true, false, true])); let e: set[string] = set(); print(e); print(e == set()); let l = [set(), set(["x"])]; add(l[0], "k" + trim(" y ")); print(l); print("ky" in l[0]); print("x" in l[0]); '
            'let g = set(range(100)); for i in range(0, 100, 2) { remove(g, i) }; add(g, 0); print(g); print(50 in g); print(51 in g); let a = set([1, 2, 3]); let b = set([4, 3, 1]); print(union(a, b)); '
            'print(intersection(a, b)); print(difference(a, b)); print(union(set(), a)); print(a == set([3, 2, 1])); print(a == b); let c = copy(a); add(c, 7); print(a); print(sort(values(c))); let t = T(set(["q"])); '
            'print(t); print(Some(c)); print(map([[1, 1], [2]], set)); print(reduce([a, b], set([0]), union)); print(find([a, b], set([1, 3, 4]))); '
            'let d = [{}, {"a": 1}]; d[0]["b" + trim("x ")] = 2; print("bx" in d[0]); print(get(d[0], "bx")); let q: dict[int, int] = {}; for i in range(50) { q[i] = i }; for i in range(45) { remove(q, i) }; '
            'q[3] = 4; print(q); print(q == {3: 4, 45: 45, 46: 46, 47: 47, 48: 48, 49: 49}); try { print(remove(q, 5)) } catch m { print("sem") }',
    "tuples": 'struct S { f: fn((int, int)) -> int; p: (int, string) = (0, "z") }; enum E { A(p: (int, float)); B }; fn troca[A, B](p: (A, B)) -> (B, A) { let (a, b) = p; return (b, a) }; '
              'fn div(a: int, b: int) -> Result[(int, int), string] { if b == 0 { return Err("zero") }; return Ok((a // b, a % b)) }; let (q, r) = unwrap(div(17, 5)); print((q, r)); print(div(1, 0)); '
              'let t: (string, list[int], Option[int]) = ("x" + trim(" y "), [], Nothing()); append(t[1], 4); print(t); print(t == ("xy", [4], Nothing())); print(t[1][0]); print(troca((("n", 2.5), [true]))); '
              'let s = S(f: fn(p) => p[0] * p[1]); s.p = (1, s.p[1] + "w"); print(s.p); print(s.f((6, 7))); for e in [E.A((1, 0.5)), E.B] { match e { A((1, x)) { print(x) } A(p) { print(p) } B { print(e) } } }; '
              'let a = 1; let b = 2; (a, b) = (b, a); print(a - b); let l = [1, 2]; (l[0], l[1]) = (l[1], l[0]); print(l); let ns = ["a", "b", "c"]; let z = zip(ns, map(ns, fn(n) => n + n)); print(z); '
              'for i, (n, m) in zip(ns, range(9)) { if i == 1 { continue }; print($"{n}{m}") }; let v: list[int] = []; print(zip(v, ns)); print(zip(z, zip([1.5], [Some(1)]))); print(sort_by(z, fn(p) => p[1])[0][0]); '
              'print(find(z, ("b", "bb"))); print(("a", "aa") in z); for n in range(-1, 3) { print(match (n, n % 2 == 0) { (0, _) { "zero" } (k, true) if k > 1 { "par" } (_, false) { "impar" } (_, _) { "outro" } }) }; '
              'let g: list[((int, int), string)] = []; for i in range(300) { append(g, ((i, i * i), to_string_of(i))) }; fn to_string_of(i: int) -> string { return "n" + unwrap(to_string(i)) }; print(g[299]); print(reduce(g, (0, 0), fn(s, x) => (s[0] + x[0][0], s[1] + len(x[1]))))',
    "tuple_order": 'struct A { t: string; n: string; v: float }; let xs = [A("B", "r", 7.5), A("A", "é", 9.0), A("B", "a", 7.5), A("A", "z", -0.5)]; print(map(sort_by(xs, fn(a) => (a.t, a.n)), fn(a) => a.n)); '
                   'print(map(sort_by(xs, fn(a) => (-a.v, a.n)), fn(a) => a.n)); let p = [(2, "b"), (1, "z"), (2, "a"), (1, "é"), (1, "z"), (1, "")]; print(sort(p)); print(min(p)); print(max(p)); print(unique(p)); '
                   'print(min((1, 2), (1, 1))); print(max((1, 2), (1, 3))); let a = (1, (2.5, "a"), 3); let b = (1, (2.5, "a"), 4); print(a < b); print(a <= a); print(a > b); print(b >= a); print(b < a); '
                   'print(sort([((1, "b"), 2.0), ((1, "a"), 9.5), ((0, "z"), -0.5), ((1, "a"), -9.5)])); let v: list[(int, string)] = []; print(sort(v)); print(unique(v)); try { print(max(v)) } catch e { print("vazia") }; '
                   'print(sort_by(range(40), fn(i) => (i % 3, -(i % 5)))); print(sort(zip([3, 1], [1, 2])))',
    "slices": 'let xs = [1, 2, 3, 4, 5]; print(xs[1:3]); print(xs[:2]); print(xs[-2:]); print(xs[4:1]); print("ação😀"[1:-1]); '
              "print(xs[1:4][1:]); print(-7 // 2); print(7 // -2); let n = 17; n //= 5; print(n); "
              'let m = -9223372036854775808; try { print(m // -1) } catch e { print("limite") }; try { print(m // 0) } catch e { print("zero") }',
    "block_values": 'struct P { n: int; v: list[int] }; fn log(x: int) -> int { print(x); return x } fn one(r: Result[int, string]) -> Result[int, string] { let v = 10 + if true { let n = r?; n * 2 } else { 0 }; return Ok(v) } '
        'fn text(n: int) -> string { return if n < 0 { "neg" } else if n == 0 { "zero" } else { match n % 3 { 0 { $"{n}: " + "tres" } 1, 2 { let s = "r"; for i in range(5) { if i == 2 { break }; s += "." }; s } else { fail("nunca") } } } } '
        'for n in range(-1, 4) { print(text(n)) } print(one(Ok(4))); print(one(Err("nada"))); print(log(1) + if log(2) > 1 { log(3) } else { log(4) } * log(5)); '
        'print(false and if log(8) > 0 { true } else { false }); let i = 0; while if i < 3 { log(i) < 2 } else { false } { i += 1 } '
        'let p = P(1, if i > 1 { [1, 2] } else { [] }); p.v[if i > 1 { 0 } else { 1 }] = 9; print(p); print(map(p.v, fn(x: int) => if x > 2 { x } else { 0 })); '
        'let c = if i > 0 { let r = 0; try { r = p.v[9] } catch e { r = 7 }; r } else { 1 }; print(c); let o: Option[int] = if i > 9 { Some(1) } else { Nothing() }; print(o)',
    "power_and_random": 'print(pow(3, 4)); print(pow(-2, 63)); print(pow(0, 0)); print(pow(-1, 9223372036854775807)); print(pow(2.0, 0.5)); print(pow(10.0, -3.0)); '
        'let failures = 0; try { pow(2, 63) } catch e { failures += 1 }; try { pow(3, 9223372036854775807) } catch e { failures += 1 }; try { pow(2, -1) } catch e { failures += 1 }; '
        'try { pow(1.0e200, 2.0) } catch e { failures += 1 }; try { pow(-1.0, 0.5) } catch e { failures += 1 }; try { random_int(2, 1) } catch e { failures += 1 }; print(failures); '
        'random_seed(42); let xs: list[int] = []; for i in range(20) { append(xs, random_int(-3, 6)) }; print(xs); '
        'print(random_int(-9223372036854775807 - 1, 9223372036854775807)); print(random_int(-9223372036854775807 - 1, -5)); print(random_float()); '
        'print(shuffle(range(30))); print(shuffle(["a", "b", "c", "d"])); print(random_item([[1], [2, 3], [4]])); print(random_item([1.5, 2.5])); print(xs); '
        'random_seed(-7); print(random_int(0, 1000000)); print(map([[1, 2, 3], [4, 5]], shuffle))',
    "lists_and_rounding": 'let xs = [1, 2]; insert(xs, 0, 0); insert(xs, 3, 9); insert(xs, -1, 8); print(xs); '
                          'try { insert(xs, 99, 1) } catch e { print("fora") }; print(reverse(xs)); print(reverse("maçã😀")); print(find(xs, 9)); '
                          'print(find(xs, 77)); print(find("maçã", "ã")); print(find("a", "")); print(find([[1], [2]], [2])); print(find([], 1)); '
                          'print(values({"a": [1], "b": []})); print(round(2.5)); print(floor(-2.1)); print(ceil(-0.5)); print(round(2.675, 2)); '
                          'print(as_float(-3)); try { print(ceil(1.0e300)) } catch e { print("grande") }; '
                          "struct N { all: list[N] }; let n = N([]); try { insert(n.all, 0, n) } catch e { print(\"ciclo\") }",
    "function_values": 'fn d(x: int) -> int { return x * 2 }; fn id[T](x: T) -> T { return x }; fn add(n: int) -> fn(int) -> int { '
                       'return fn(x) => x + n }; let g = d; print(g(3)); print(g); print(add(2)(3)); print(map([1, 2], id)); '
                       'fn both[A, B, C](f: fn(A) -> B, g: fn(B) -> C) -> fn(A) -> C { return fn(x: A) => g(f(x)) }; '
                       'print(both(d, fn(x) => $"<{x}>")(4)); struct S { name: string; f: fn(int) -> int }; let s = S("a", add(1)); '
                       'print(s.f(1)); print(s); enum Act { U(f: fn(int) -> int); N }; match Act.U(d) { U(f) { print(f(5)) } N { } }; '
                       'let t: dict[string, fn(int, int) -> int] = {"+": fn(a, b) => a + b, "max": max}; for k, f in t { print(f(3, 4)) }; '
                       'let all: list[fn() -> int] = []; for i in range(3) { append(all, fn() => i * i) }; print(map(all, fn(f) => f())); '
                       'let n = 0; let c = fn(x: int) { n += x }; c(2); c(3); print(n); let o: Option[fn(int) -> int] = Some(d); print(unwrap(o)(1))',
    "methods": 'struct A { n: int; op: fn(int) -> int; fn add(a, x: int = 1, y: int = 10) -> A { a.n += x * y; return a } '
               'fn run[T](a, f: fn(int) -> T, xs: list[T] = []) -> list[T] { append(xs, f(a.op(a.n))); return xs } '
               'fn name(a) -> string { return $"A{a.n}" }; fn fact(a, k: int) -> int { return if k < 2 { a.n } else { k * a.fact(k - 1) } } }; '
               'enum E { P, Q(a: A); fn name(e) -> string { return match e { P { "P" } Q(a) { "Q" + a.name() } } }; fn same(e) -> E { return e } }; '
               'fn d(x: int) -> int { return x * 2 }; fn log(s: string, x: int) -> int { print(s); return x }; '
               'let a = A(1, d); print(a.add().add(2).add(y: log("y", 3), x: log("x", 4)).n); print(a.run(fn(x) => $"<{x}>")); print(a.run(fn(x) => x, [7])); '
               'print(a.op(5)); print(E.P.same().name()); print(E.Q(a).same().name()); print(map([a, A(2, d)], fn(b) => b.name())); print(a.fact(5)); '
               'let xs = [E.P, E.Q(a)]; for x in xs { print(x.name()) }; a.add(); try { a.add(9223372036854775807) } catch e { print(a.name()) }',
    "generic_types": 'struct P[T] { v: T; xs: list[T] = []; n: int = 0; fn add(p, x: T, k: int = 1) -> P[T] { for i in range(k) { append(p.xs, x) }; p.n += k; return p } '
                     'fn last(p) -> Option[T] { return if len(p.xs) > 0 { Some(p.xs[-1]) } else { Nothing() } } '
                     'fn to[U](p, f: fn(T) -> U) -> P[U] { return P(f(p.v), map(p.xs, f), p.n) } }; '
                     'enum E[T] { L, N(a: E[T], v: T, b: E[T]); fn all(e) -> list[T] { return match e { L { [] } N(a, v, b) { a.all() + [v] + b.all() } } } }; '
                     'struct M[K, V] { d: dict[K, V] = {} }; struct R[T] { f: fn(T) -> bool, last: Option[T] = Nothing() }; '
                     'fn mk[K, V]() -> M[K, V] { return M() }; fn size[T](xs: list[T]) -> int { return len(xs) }; '
                     'let p = P(1.5); print(p.add(2.5).add(k: 2, x: 0.5)); print(p.last()); print(p.to(fn(x) => $"<{x}>")); p.v = 7.25; print(p.v); '
                     'let e: E[bool] = E.L; print(e.all()); print(E.N(e, true, E.N(e, false, e))); print(E.N(e, true, e).all()); '
                     'let m: M[string, P[int]] = mk(); m.d["a"] = P(3); m.d["a"].add(4); print(m); print(m == mk()); '
                     'let r: R[string] = R(fn(s) => len(s) > 1); print(filter(["a", "bc"], r.f)); r.last = Some("z"); print(r.last); '
                     'print(P(P("x")).to(fn(q) => q.v)); print([P(1), P(2)] == [P(1), P(2)]); print(P(1) in [P(3)]); '
                     'print([]); print([] == []); print(size([])); print(map([], fn(x: int) => x)); try { print(e.all()[0]) } catch x { print("out") }',
    "constant_defaults": 'enum C { A, B(n: int) }; fn sq(x: int) -> int { return x * x }; const K = 3; const M = K * 2 + 1; const S = $"<{M:>3}>"; '
                         'const N: Option[int] = Nothing(); const V = C.B(M); const A = C.A; const F = sq; const T = if K > 2 { 0.5 } else { 1.5 }; '
                         'struct P[T] { x: T; n: int = M; v: C = V; fn up(p, k: int = K) -> int { let K = 100; return p.n * k + K } }; '
                         'fn f(a: int = -K, s: string = S, o: Option[int] = N, c: C = A, g: fn(int) -> int = F, xs: list[int] = [K, M], t: float = T) '
                         '{ append(xs, 1); print(a); print(s); print(o); print(c); print(g(4)); print(xs); print(t) }; '
                         'fn hidden() { let K = 0; let M = 0; f(); f(5, c: V); print(P("a")); print(P(1).up()); print(P(1, K).up(2)) }; hidden()',
    "loops_over_lists": 'let xs = [[1, 2], [3, 4], [5, 6]]; let fs: list[fn() -> int] = []; '
                        'for [a, b] in xs { if a == 3 { continue }; append(xs[0], a); append(fs, fn() => a * b); print(a + b) }; print(xs); '
                        'for f in fs { print(f()) }; for i, [_, b] in [["x", "y"], ["z", "é"]] { print($"{i}{b}") }; '
                        'for k, [a, b] in {"p": [0.5, 1.5]} { for [c, d] in [[b, a], [a, b]] { if c < d { break }; print($"{k} {c}") } }; '
                        'fn f(xs: list[list[int]]) -> int { for [a, b] in xs { try { if b == 4 { return a } } finally { print(b) } }; return 0 }; '
                        'print(f([[1, 2], [3, 4]])); for [o] in [[Some(1)], [Nothing()]] { print(o) }; '
                        'try { for [a, b] in [[1, 2], [3]] { print(a) } } catch e { print("size") }',
    "structures_apart": 'struct P[A, B] { a: A, b: B, n: int = 1; fn swap(p) -> P[B, A] { let P(a, b, n) = p; return P(b, a, n + 1) } }; struct F { f: fn(int) -> int }; '
                        'struct N { v: int, next: Option[N] = Nothing() }; let P(x, xs, _) = P("é", [1]); append(xs, 2); x += "!"; print(x); print(xs); '
                        'let ps = [P(1, 0.5), P(2, 1.5, 7)]; let fs: list[fn() -> int] = []; '
                        'for P(a, b, n) in ps { if a == 9 { continue }; append(fs, fn() => a * n); print($"{b}") }; '
                        'for i, P(_, b, n) in map(ps, fn(p) => p.swap()) { print(i + b + n) }; print(ps); '
                        'let F(op) = F(fn(z: int) => z * 2); print(op(4)); '
                        'fn total(list_: Option[N]) -> int { let sum = 0; while is_some(list_) { let N(v, next) = unwrap(list_); sum += v; list_ = next }; return sum }; '
                        'print(total(Some(N(1, Some(N(2)))))); for k, P(a, b, _) in {"k": P(true, Some([1]))} { print(k); print(a); print(b) }',
    "line_breaks": 'struct P {\n x: int\n f: fn(\n int,\n ) -> int\n}\nlet ps = [\n P(\n 1,\n fn(n) {\n let m = n\n return m\n },\n ),\n]\n'
                   'print(\n ps[\n 0\n ]\n .f(\n 2,\n )\n + 1,\n)\nlet d = {\n "a": 1,\n "b": 2,\n}\nprint(d)\n',
    "functional": 'let xs = [5, 3, 8, 1]; print(filter(xs, fn(x) => x > 2)); print(sort_by(xs, fn(x) => -x)); '
                  'print(sort_by(["bb", "a", "ab"], fn(s) => len(s))); print(sort_by(["b", "é", "a"], fn(s) => s)); '
                  'print(sort_by([1, 2, 3], fn(x) => 1.0 / as_float(x))); print(reduce(xs, "", fn(s, x) => $"{s}{x}")); '
                  'let e: list[int] = []; print(map(e, fn(x) => x)); print(reduce(e, 7, fn(a, x) => x)); '
                  'print(map(xs, fn(x) { append(xs, x); return len(xs) })); print(len(xs)); '
                  'fn f(x: int) -> int { if x > 3 { fail($"n{x}") }; return x }; try { print(map(xs, f)) } catch e { print(e) }; '
                  'print(len(reduce(range(300), "", fn(s, x) => s + join_text(map(range(20), fn(y) => $"{x * y}"), ","))))',
    "runtime_names": "struct alloc { x: int }; struct bucket { x: int }; enum collect { value }; print(alloc(1)); "
                     "print(bucket(2)); print(collect.value)",
    "range_step": "for i in range(10, -5, -4) { print(i) }; print(range(0, 10, 3)); print(range(1, 0, 2)); "
                  "print(range(9223372036854775806, 9223372036854775807, 5)); try { range(0, 1, 0) } catch e { print(0) }",
    "short_circuit": "print(false and (1 / 0 > 0.0)); print(true or (1 / 0 > 0.0))",
    "unicode": 'let s = "Olá😀"; print(len(s)); print(s[-1])',
    "collections": 'let d = {"a": [1, 2], "b": [3]}; print(d == {"b": [3], "a": [1, 2]})',
    "nested_cases": 'struct P { x: int, y: int }; enum E { A(p: P, s: string), B, C(e: Option[int]) }; '
                    'fn f(o: Option[E]) -> string { return match o { Some(A(P(0, 1..3), "a")) { "a" } Some(A(P(x, _), s)) if x > 5 { $"{s}{x}" } '
                    'Some(A(_, "b")), Some(B) { "b" } Some(A(P(x, y), _)) { $"{x},{y}" } Some(C(Some(-2..2))) { "perto" } '
                    'Some(C(e)) { $"{value_or(e, 0)}" } Nothing { "nada" } } }; '
                    'for o in [Some(E.A(P(0, 3), "a")), Some(E.A(P(9, 0), "z")), Some(E.A(P(1, 0), "b")), Some(E.B), Some(E.A(P(0, 4), "a")), '
                    'Some(E.C(Some(-2))), Some(E.C(Some(3))), Some(E.C(Nothing())), Nothing()] { print(f(o)) }',
    "shared_names": 'enum E { A(x: int, s: string), B(s: string), C(o: Option[int]), D }; fn f(e: Option[E], k: int) -> string { return match e { '
                    'Some(A(0, s)), Some(B(s)) if s != "z" { $"s={s}" } Some(A(n, _)), Some(C(Some(n))) if n > k { let g = fn() => n * 2; $"n={g()}" } '
                    'Some(A(_, _)), Some(B(_)), Some(C(_)) { "resto" } Some(D), Nothing { "fim" } } }; '
                    'for e in [Some(E.A(0, "a")), Some(E.A(0, "z")), Some(E.A(5, "a")), Some(E.B("b")), Some(E.B("z")), Some(E.C(Some(9))), Some(E.C(Nothing())), Some(E.D), Nothing()] '
                    '{ print(f(e, 2)) }; let r: Result[list[int], list[int]] = Err([1]); match r { Ok(v), Err(v) { append(v, 2); print(v) } }; print(r)',
    "copy": 'struct P[T] { v: T, xs: list[int], n: string }; let p = P(1, [1], "um"); let q = copy(p, n: "dois", v: 2); append(q.xs, 7); '
            'print(p); print(q); let d: dict[string, list[int]] = {}; for i in range(50) { d[$"k{i}"] = [i] }; let e = copy(d); e["z"] = []; '
            'print(len(d)); print(len(e)); print(e["k49"]); let xs = copy(p.xs); append(xs, 0); print(p.xs); print(map([xs], copy)); '
            'print(copy({1: true})); fn say(n: int) -> int { print(n); return n }; print(copy(P(0, [], ""), v: say(1), xs: [say(2)]))',
    "structures": "struct P { x: int }; print(P(1) == P(1)); print(P(1) != P(2))",
    "generics": 'fn id[T](x: T) -> T { return x }; print(id(1)); print(id("ok"))',
    "variants": 'print(Some(1) == Some(1)); print(value_or(Nothing(), 7))',
    "finally": "fn f() -> int { try { return 2 } finally { print(1) } }; print(f())",
    "loops": "for i in range(5) { if i == 2 { continue }; if i == 4 { break }; print(i) }",
    "list_loops": 'struct P { n: string; v: float }; let ps = [P("é", 1.5), P("b", -2.0), P("c", 3.0)]; print([p.n for p in ps if p.v > 0.0]); print([(i, c) for i, c in "aéz"]); '
                  'print([k + $"{v}" for k, v in {"a": 1, "b": 2}]); print([[x * y for y in range(3)] for x in range(3)]); print([(x, y) for x in range(4) if x != 2 for y in range(x) if y != 1]); '
                  'print([a + b for (a, b) in zip([1, 2], [3, 4])]); print([f(10) for f in [fn(y: int) => x * y for x in [1, 2]]]); let m: list[list[Option[string]]] = [[Nothing() for _ in [1]] for _ in "ab"]; print(m); '
                  'print([[] for _ in [1, 2]]); fn g(xs: list[string]) -> Result[list[int], string] { for _ in [1] { return Ok([parse_int(x)? for x in xs for _ in [1, 2]]) }; return Err("") }; print(g(["1", "2"])); print(not is_ok(g(["1", "b"]))); '
                  'fn h[T](xs: list[T], f: fn(T) -> bool) -> list[(T, int)] { return [(x, i) for i, x in xs if f(x)] }; print(h([1.5, 2.5], fn(x) => x > 2.0)); print(h(["a"], fn(x) => true)); '
                  'try { print([10 // d for d in [5, 0]]) } catch e { print("erro") }; print(len([[c] for a in range(200) for c in "abc"])); print([match x { 1 { "um" } else { $"{x}" } } for x in range(3)])',
    "dictionary_loops": 'struct P { n: string; v: float }; let ps = [P("é", 1.5), P("b", -2.0), P("é", 3.0)]; print({p.n: p.v for p in ps}); print({v: k for k, v in {"a": 1, "b": 2, "c": 1}}); '
                        'print({x > 1: [y for y in range(x)] for x in range(4)}); print({k: {y: k * y for y in range(2)} for k in range(2)}); print({x: 1 for x in range(3) if x > 5}); '
                        'print(len({a * 100 + b: $"{a}{b}" for a in range(60) for b in range(60) if a != b})); let m: dict[string, list[Option[int]]] = {s: [Nothing()] for s in "ab"}; append(m["a"], Some(1)); print(m); '
                        'fn g(xs: list[string]) -> Result[dict[string, int], string] { for _ in [1] { return Ok({x + y: parse_int(x)? for x in xs for y in "pq"}) }; return Err("") }; print(g(["1", "2"])); print(is_ok(g(["1", "b"]))); '
                        'let fs = {n: fn(x: int) => x * n for n in [2, 3]}; print(fs[3](5)); for k, v in {x: x + 1 for x in [1, 2]} { print(k * v) }; print({x: 0 for x in "abc"} == {"a": 0, "b": 0, "c": 0})',
    "loop_names": 'a: for i, x in ["p", "q", "r", "s"] { b: for k, v in {"m": 1, "n": 2} { for c in "xyz" { try { if c == "y" and v == 1 { continue b }; '
                  'if i == 1 { continue a }; if i == 3 { break a }; if c == "z" { fail("e") }; print(x + k + c) } catch e { print(e); break b } '
                  'finally { print(i * 10 + v) } } }; print(x) }; let n = 0; w: while true { while true { n += 1; if n > 5 { break w }; continue w } }; print(n); '
                  'fn f() -> int { a: for i in range(3) { for x in ["a", "b"] { try { for y in [1, 2] { print(y); return i } } finally { if i < 2 { continue a }; print("f") } } }; '
                  'return -1 }; print(f()); fn g() -> int { for i in range(3) { try { for j in "ab" { return 1 } } finally { print(i); break } }; return 9 }; print(g())',
    "numeric_limits": 'const n = 9223372036854775807; print(n); try { print(n + 1) } catch e { print("overflow") }',
}


def compare(source):
    expected, translated = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(expected):
        execute(prepare(source, ".", typed=True))
    with contextlib.redirect_stdout(translated), mock.patch.object(hot_code, "HOT", 1):
        execute(prepare(source, ".", typed=True))
    if translated.getvalue() != expected.getvalue():
        raise ValueError(f"VM: {expected.getvalue()!r}; tradução: {translated.getvalue()!r}")
    with tempfile.TemporaryDirectory() as directory:
        executable = Path(directory) / ("program.exe" if os.name == "nt" else "program")
        plain = emit_c(link(parse_source(source), "."))
        # The command line always folds constants before it generates C.
        for code in dict.fromkeys((plain, emit_c(fold(link(parse_source(source), "."))))):
            build(code, executable)
            result = subprocess.run([str(executable)], capture_output=True, encoding="utf-8", timeout=10)
            if result.returncode or result.stdout != expected.getvalue():
                raise ValueError(f"VM: {expected.getvalue()!r}; C: {result.stdout!r}; "
                                 f"exit: {result.returncode}; stderr: {result.stderr!r}")


def main():
    failures = 0
    for name, source in CASES.items():
        try:
            compare(source)
            print(f"OK {name}")
        except (ValueError, OSError, subprocess.SubprocessError) as error:
            failures += 1
            print(f"FAIL {name}: {error}")
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
