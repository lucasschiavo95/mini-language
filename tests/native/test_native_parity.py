from datetime import datetime, timedelta, timezone
import io
import os
import json
import random
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from mini_runtime.frontend.compiler import parse_source
from mini_runtime.frontend.modules import link
from mini_runtime.native.generator import build, emit_c
from mini_runtime.runtime.limits import Limits
from mini_runtime.tooling.runner import prepare
from tests.support import output


@unittest.skipUnless(any(shutil.which(c) for c in ("clang", "gcc", "cc", "cl")), "compilador C indisponível")
class NativeParityTests(unittest.TestCase):
    def test_large_dictionaries(self):
        rng = random.Random(7)
        lines = ["let n: dict[int, int] = {}", "let s: dict[string, int] = {}", "let b: dict[bool, int] = {}"]
        for i in range(120):
            number, word = rng.randint(-40, 40) * 2**rng.choice((0, 32, 56)), "ação" * rng.randint(0, 3) + str(rng.randint(0, 30))
            lines += [f"n[{number}] = {i}", f's["{word}"] = {i}', f"b[{str(i % 2 == 0).lower()}] = {i}"]
            if i % 6 == 0:
                lines += [f"print(is_some(get(n, {number + 1})))", f'print(is_some(get(s, "{word}x")))']
        lines += ["print(n)", "print(s)", "print(b)", "print(len(n))", "print(thaw(freeze(s)) == s)",
                  "for k in n { print(n[k]) }",
                  "let m: dict[int, int] = {}", "for i in range(1500) { m[i * 1024] = i }",
                  "let t = 0", "for k in m { t = t + m[k] }", "print(t)"]
        self.compare("\n".join(lines))

    def test_removals_and_sets(self):
        rng = random.Random(11)
        lines = ["let n: dict[int, int] = {}", "let s: set[string] = set()", "let o: set[string] = set()"]
        for i in range(700):
            number, word = rng.randint(0, 60), "é" * rng.randint(0, 2) + str(rng.randint(0, 40))
            lines.append(rng.choice((
                f"n[{number}] = {i}", f"if {number} in n {{ print(remove(n, {number})) }}", f'print(add(s, "{word}"))',
                f'print(remove(s, "{word}"))', f'add(o, "{word}")', "o = difference(s, o)", "print(union(o, s))",
                "print(intersection(s, o) == s)", "print(s)", "print(n)", "print(keys(n))", "n = copy(n)")))
        self.compare("\n".join(lines))

    def test_dictionary_that_was_written_without_a_type(self):
        self.compare("""let l = [{}, {"a": 1}]; l[0]["b" + trim("x ")] = 2; print("bx" in l[0]); print(get(l[0], "bx")); print(l)
let d = if len(l) > 0 { {} } else { {"a": 1} }; d["c" + trim("y ")] = 3; print(d["cy"]); print(remove(d, "cy")); print(d)
try { print(l[0]["nada"]) } catch e { print("sem") }""")

    def test_deep_calls_and_data(self):
        source = """struct No { v: int, resto: Option[No] }
fn monta(n: int) -> Option[No] { let l: Option[No] = Nothing(); for i in range(n) { l = Some(No(i, l)) }; return l }
fn soma(n: int) -> int { if n == 0 { return 0 }; return n + soma(n - 1) }
fn sem_fim(n: int) -> int { return 1 + sem_fim(n + 1) }
print(soma(900)); let a = monta(2000); print(a == monta(2000)); print(a == monta(1999)); print(monta(3))
try { print(sem_fim(0)) } catch e { print("fundo") }"""
        if sys.version_info >= (3, 11):
            self.compare(source)
        with tempfile.TemporaryDirectory() as directory:
            program = Path(directory, "fundo.exe")
            build(emit_c(parse_source(source + "\nprint(sem_fim(0))")), program)
            result = subprocess.run([program], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Limite de chamadas atingido", result.stderr)

    def test_values_that_a_catch_reads(self):
        """The C compiler may not keep in registers what changes inside a try."""
        self.compare("""fn risco(n: int) -> int { if n % 3 == 0 { fail("x") }; return n }
fn f(n: int) -> int {
    let a = 0; let b = 1.5; let t = ""; let ok = true
    for i in range(n) {
        let c = i
        try { a += 1; c += 10; t = t + "a"; b = b + 1.0; ok = not ok; let _ = risco(i); a += 100 } catch e { a += c; t = t + "e" } finally { a += 1 }
    }
    print(b); print(t); print(ok)
    return a
}
print(f(10))
fn g(n: int) -> int { let k = n; try { k = k * 2; n = n + 1; let _ = risco(3) } catch e { return k + n }; return 0 }
print(g(5))""")

    def test_exits_that_leave_other_loops(self):
        self.compare("""fn f() -> int { for i in range(3) { try { for x in ["a", "b"] { return 1 } } finally { print(i); if i < 1 { continue }; break } }; return 9 }
print(f())
a: for i in range(4) { for x in "ab" { for y in {"k": 1} { try { if i == 2 { break a }; if x == "a" { continue }; continue a } finally { print(x + y) } } } }
let n = 0; b: while true { while true { n += 1; if n > 3 { break b }; continue b } }; print(n)""")

    def test_keys_that_a_type_parameter_made_invalid(self):
        for body in ("let d: dict[T, int] = {}; d[x] = 1; return len(d)", "return len(set([x]))"):
            with self.subTest(body=body), self.assertRaisesRegex(ValueError, "devem ser string, int, bool ou uma tupla deles"):
                emit_c(link(parse_source(f"fn f[T](x: T) -> int {{ {body} }}; print(f([1]))"), "."))

    def test_regular_expressions(self):
        rng = random.Random(5)
        pieces = ["a", "b", "é", "1", "_", ".", r"\d", r"\w", r"\S", "[^a]", "[a-c1]", "(a|b)", "(?:a|)", "(", ")", "|", "*", "+?", "{1,2}", "^", "$", r"\b", r"\B", "\\"]
        cases = [["".join(rng.choice("ab1é_ \n漢😀") for _ in range(rng.randint(0, 9))), "".join(rng.choice(pieces) for _ in range(rng.randint(0, 6))),
                  rng.choice(("$0$0", "<$1>", "$$", "é", "$"))] for _ in range(400)]
        self.compare(f"""for [t, p, n] in {json.dumps(cases, ensure_ascii=False)} {{
    try {{ print(regex_test(t, p)); print(regex_find(t, p)); print(regex_find_all(t, p)) }} catch e {{ print(e) }}
    try {{ print(regex_replace(t, p, n)) }} catch e {{ print(e) }}
}}""")

    def test_letters_of_regular_expressions(self):
        def changes(test):
            return {code for code in range(129, 0x110000) if test(chr(code)) != test(chr(code - 1))}
        codes = sorted(code for edge in changes(str.isalnum) | changes(str.isspace) | changes(str.isdigit) for code in (edge - 1, edge)
                       if not 0xd800 <= code < 0xe000)
        self.compare(f"""let t = join_text([char_from_code(c) for c in {codes}], "")
for p in ["\\\\w", "\\\\S", "\\\\D\\\\b"] {{ print([char_code(x) for x in regex_find_all(t, p)]) }}""")

    def test_letter_case(self):
        self.compare("""let codes = [c for c in range(128, 65536) if c < 55296 or c > 57343]
for step in [codes, [c + 65536 for c in codes]] {
    let t = join_text(map(step, char_from_code), "a ")
    print(upper(t)); print(lower(t))
}
print(lower("ΑΣ ΑΣΑ Σ 'Σ' AΣ' AΣ'B Α\u0301Σ\u0301 Σ")); print(upper("ﬃ ß ΐ ŉ"))""".replace("\\u0301", chr(0x301)))

    def test_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, data in {"texto": "ação 😀\r\nb\rc\n\r".encode(), "marca": b"\xef\xbb\xbfx", "bytes": b"ab\xff", "corte": b"a\xe6\xbc",
                               "vazio": b"", "grande": b"x" * 4095 + b"\r\n" + "é".encode() * 9000}.items():
                (root / name).write_bytes(data)
            (root / "pasta").mkdir()
            names = ["texto", "marca", "bytes", "corte", "vazio", "grande", "nada", "pasta", "pasta/x", "./texto", "pasta//..//texto", "a'b", "é"]
            self.compare(f"""for nome in {json.dumps(names, ensure_ascii=False)} {{
    let p = {json.dumps(root.as_posix() + "/")} + nome
    match try_read_text(p) {{ Ok(t) {{ print(len(t)); print("[" + slice(t, 0, 12) + "]") }} Err(e) {{ print(e) }} }}
    try {{ print(len(read_text(p))) }} catch e {{ print(e) }}
    print(file_exists(p)); print(file_is_file(p)); print(file_exists(p + "/")); print(file_is_file(p + "/."))
}}
for nome in ["novo", "pasta", "nada/x", "pasta/.//novo/", "çã"] {{
    let p = {json.dumps(root.as_posix() + "/")} + nome
    try {{ print(write_text(p, "é\\r\\n" + nome)); print(write_text(p, nome + "\\n")) }} catch e {{ print(e) }}
}}
print(file_exists("")); print(is_ok(try_read_text("")))
let xs = ["a", "b"]; print(map(xs, file_exists)); print(map(xs, lower))""")
            self.assertEqual((root / "novo").read_bytes(), b"novo\n")
            self.assertEqual((root / "çã").read_bytes(), "çã\n".encode())

    def test_a_file_with_a_null_character(self):
        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / ("program.exe" if os.name == "nt" else "program")
            (Path(directory) / "nulo").write_bytes(b"a\0b")
            build(emit_c(parse_source('print(try_read_text("nulo")); print(write_text("fim", "a\\nb")); print(read_text("nulo"))')), executable)
            result = subprocess.run([str(executable)], cwd=directory, capture_output=True, encoding="utf-8")
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout.splitlines(), ["Err(O arquivo tem um caractere nulo, que o backend C não aceita)", "true"])
            self.assertIn("Erro: Linha 1, coluna", result.stderr)
            self.assertEqual((Path(directory) / "fim").read_bytes(), b"a\nb")

    def test_json_of_structures_and_mixed_values(self):
        self.compare("""struct Item { nome: string, preco: float, nota: Option[string], filhos: list[Item] }
struct Caixa[T] { valor: T, itens: dict[string, T] }
enum Cor { Azul, Verde }
fn cria(n: int) -> Result[json, string] { return Ok({"n": n, "txt": $"{n}é", "xs": [n, "a", [true, 1.5]], "nada": Nothing()}) }
fn soma(j: json) -> int { return value_or(json_as_int(value_or(json_get(j, "n"), to_json(0))), -1) }
let itens = [Item("ação", 1.5, Some("a\\"b"), []), Item(nota: Nothing(), preco: -0.0, nome: "b", filhos: [Item("c", 1e300, Nothing(), [])])]
print(json_stringify(itens)); print(to_json(itens)); print(to_json(itens) == unwrap(json_parse(json_stringify(itens))))
print(json_stringify(Caixa(1, {"a": 2}))); print(json_stringify(Caixa(Some(true), {}))); print(to_json(Caixa(itens[0], {"z": itens[1]})))
for i in range(300) { let j = unwrap(cria(i)); let k: json = {"n": soma(j), "j": j, "v": [j, i]}; if i % 100 == 0 { print(k); print(soma({"n": i, "x": "y"})) } }
let xs: list[json] = [1, "a"]; append(xs, {"b": 1, "c": "d"}); insert(xs, 0, [1, "z"]); xs[1] = [i * 2 for i in range(3)]; print(xs); let ys: list[json] = xs + [2, "b"]; print(json_stringify(ys))
let d: dict[string, json] = {$"k{i}": {"i": i, "t": $"{i}"} for i in range(3)}; remove(d, "k1"); print(d); print(json_stringify(d)); print(json_stringify({"d": d, "e": 1}))
print(map([1, 2], fn(n) => to_json([n]))); print(map(["a"], to_json)); print(to_json(Nothing())); print(to_json([Some(Some(1)), Nothing()]))
let j: json = if len(xs) > 2 { {"a": 1, "b": "x"} } else { [] }; print(j); print(json_stringify({"a": 1.0})); print(json_stringify(Some("x")))
struct No { filho: Option[No] }
let no = No(Nothing()); for i in range(499) { no = No(Some(no)) }
let x = to_json(no); print(len(json_stringify(no)) == len(json_stringify(x))); print(is_ok(json_parse(json_stringify(no))))
for i in range(3) { try { if i == 0 { print(to_json([x])) } else if i == 1 { print(json_stringify(No(Some(no)))) } else { let k: json = {"a": x} } } catch e { print(e) } }""")

    def test_json_into_structures(self):
        good = {"itens": [{"nome": "chá", "preco": 8, "nota": [1, None], "x": 1}, {"nome": "", "preco": 0.5}], "conta": {"a": None, "é\n": 3}, "tags": []}
        texts = [good, {}, [], {"itens": []}, {"itens": [{}]}, {"itens": [{"nome": 1}]}, {"itens": [{"nome": "a", "preco": "b"}]}, {"itens": {}}, {"itens": [], "conta": {"é \"b": 1.5}}, {"itens": [], "conta": None},
                 {"itens": [], "conta": {"a": 2**63}}, {"itens": [], "conta": {}, "tags": [["a"], [None]]}, {"itens": [{"nome": "a", "preco": 10**400}]}, None, True, 1.5, "x"]
        self.compare(f"""struct Item {{ nome: string, preco: float, nota: Option[json], filhos: list[Item] = [] }}
struct Caixa[T] {{ v: T, xs: list[T] = [], o: Option[T] = Nothing(), t: string = "é" }}
struct Pedido {{ itens: list[Item], conta: dict[string, Option[int]], pago: bool = true, tags: list[list[string]] = [["a"], ["b" for x in [1, 2]]], livre: json = {{"a": 1, "b": "c"}}, c: Caixa[float] = Caixa(1.5) }}
fn soma(texto: string) -> Result[float, string] {{ let p: Pedido = from_json(texto)?; return Ok(sum(map(p.itens, fn(i) => i.preco))) }}
for texto in {json.dumps([json.dumps(text, ensure_ascii=False) for text in texts], ensure_ascii=False)} {{
    let lido: Result[Pedido, string] = from_json(texto); print(lido); print(soma(texto)); let mesmo: Result[Pedido, string] = from_json(unwrap(json_parse(texto))); print(mesmo == lido)
    if let Ok(p) = lido {{ append(p.tags, ["z"]); print(p.tags); let volta: Pedido = unwrap(from_json(json_stringify(p))); print(volta == p) }}
}}
for texto in ["{{\\"v\\": [1]}}", "{{\\"v\\": [], \\"o\\": [2], \\"xs\\": [[], [3]]}}", "{{\\"v\\": 1}}", "", "[1"] {{ let c: Caixa[list[int]] = value_or(from_json(texto), Caixa([0])); append(c.xs, [9]); print(c) }}
let f: fn(string) -> Result[list[Option[int]], string] = fn(t) => from_json(t); print(map(["[1, null]", "[true]", "2"], f))
let g: fn(json) -> Result[int, string] = from_json; print(g(to_json(5))); print(g(to_json("5")))
let j: Result[json, string] = from_json("[1, {{}}]"); print(j); let k: Result[json, string] = from_json(unwrap(j)); print(k)
struct No {{ filho: Option[No], n: int = 7 }}
let no = No(Nothing()); for i in range(499) {{ no = No(Some(no)) }}; let outro: No = unwrap(from_json(json_stringify(no))); print(json_stringify(outro) == json_stringify(no))
struct Ruim {{ x: int = 1 // 0 }}
try {{ let r: Result[Ruim, string] = from_json("{{}}"); print(r) }} catch e {{ print(len(e) > 0) }}""")

    def test_json(self):
        texts = ["9" * 400, "18014398509481985", "", " ", "{", "[1,", "[1 , ]", '{"a" 1}', '{"a":1,\n }', "{a:1}", '"ab', '"a\\x"', '"\\u12"', '"a\nb"', "[NaN]", "-Infinity", "-", "1.", "1 2", "é",
                 '["é",\n\n é]', "1e999", '"\\ud800"', '"\\ud83d\\u0041"', '"\\ud83d\\ude00"', "9" * 5000, "[" * 501, "[" * 499 + "]" * 499, "true", "-0", "1e2",
                 "9223372036854775807", "9223372036854775808", '{"a": 1, "b": 2, "a": 3}', '{"b": 2.0, "a": 3}', "[true]", "[1]", "[1.0]", "null", '"\\u001f\\/\\t"']
        self.compare(f"""struct Caixa {{ dados: json }}
let certos: list[json] = []
for texto in {json.dumps(texts, ensure_ascii=False)} {{ match json_parse(texto) {{ Ok(v) {{ append(certos, v) }} Err(e) {{ print(e) }} }} }}
for v in certos {{ print(v); print(json_stringify(v)); print(json_as_int(v)); print(json_as_string(v)); print(json_get(v, "a"))
    print(json_as_float(v)); print(json_as_bool(v)); print(json_as_list(v)); print(json_keys(v)) }}
for a in certos {{ for b in certos {{ if a == b {{ print(json_stringify([a, b])) }} }} }}
print(certos[1] in [certos[0]]); print(Caixa(certos[0])); print(Some(certos[0])); print({{"a": certos[0]}} == {{"a": certos[1]}})
let vazia: list[json] = []; print(json_stringify(vazia)); print(json_stringify([])); print(json_stringify(certos))
print(json_stringify({{"é\\n\\"": [1.0, 1e300, -0.0]}})); print(json_stringify(true)); print(json_stringify("a\\u007f")); print(json_stringify([[1], [2, 3]]))""")

    def test_processes(self):
        def command(program, *arguments):
            return f"run_process({json.dumps([sys.executable, '-c', program, *arguments], ensure_ascii=False)})"

        lines = ["print(" + command("import sys; print(ascii(sys.argv[1:]), len(sys.stdin.read()), end='')", "", "a b", '"', "a\\", "a b\\", '\\\\"x', "é漢😀", "\t", "%PATH%", "*", "$HOME") + ")",
                 'print(run_process(["nada_existe", "a"])); print(run_process(["nada existe\\\\"])); print(run_process([""])); print(run_process(["."]))']
        write = "import sys; sys.stdout.buffer.write({}); sys.stderr.buffer.write({}); sys.exit({})"
        for out, error, code in ((r"b'\xff\xe2\x82a\xf0\x9f\x98'", "b''", 0), ("b'a'", r"b' \xffb\n '", 3), ("b''", "b''", 255), ("b'a' * 1000000", "b''", 0),
                                 ("b'a' * 1000001", "b''", 0), ("b''", "b'a' * 1000001", 1)):
            lines.append(f"""match {command(write.format(out, error, code))} {{ Ok(t) {{ print(len(t)); print(slice(t, 0, 50)) }} Err(e) {{ print("E " + e) }} }}""")
        self.compare("\n".join(lines), entry=b"segredo")

    @unittest.skipUnless(os.name == "posix", "usa os sinais do POSIX")
    def test_processes_leave_nothing_running(self):
        with tempfile.TemporaryDirectory() as directory:
            executable, mark = Path(directory) / "program", Path(directory) / "mark"
            wait = json.dumps(["sh", "-c", f"sleep 50 & echo $$ > {mark}.new; mv {mark}.new {mark}; wait"])
            build(emit_c(parse_source(f'if len(args()) == 0 {{ print(run_process(["sh", "-c", "(sleep 50) & echo $$"])) }} else {{ print(run_process({wait})) }}')), executable)
            started = time.monotonic()
            text = subprocess.run([str(executable)], capture_output=True, text=True, check=True).stdout
            self.assertLess(time.monotonic() - started, 20)
            groups = [int(text.strip()[3:-2])]
            with subprocess.Popen([str(executable), "espera"], stdout=subprocess.DEVNULL) as child:
                while not mark.exists():
                    self.assertIsNone(child.poll())
                    time.sleep(0.01)
                child.terminate()
                self.assertEqual(child.wait(timeout=20), -signal.SIGTERM)
            groups.append(int(mark.read_text()))
            for group in groups:
                self.assert_group_ends(group)

    def assert_group_ends(self, group):
        for _ in range(500):  # The system may take a while to collect the programs that ended.
            try:
                os.killpg(group, 0)
            except ProcessLookupError:
                return
            time.sleep(0.02)
        self.fail(f"o grupo {group} continua aberto")

    def test_dates_of_every_year(self):
        self.compare("""let antes = "0001-01-01"
for ano in range(1, 9999, 3) {
    let texto = repeat("0", 4 - len($"{ano}")) + $"{ano}"
    for resto in ["-02-28T12:30:15.000001Z", "-12-31", "-W01", "-W53-7"] {
        match date_add_days(texto + resto, 1) { Ok(data) { print(data); print(date_diff_seconds(data, antes)); antes = data } Err(erro) { print(erro) } }
    }
}""")

    def test_logs_and_environment(self):
        source = """print(log_info("olá")); log_warn("a\\nb"); log_error(""); print(env("MINI_TESTE")); print(env("MINI_VAZIA")); print(env("MINI_NADA")); print(env("MINI=TESTE"))
let agora = now_utc(); print(unwrap(date_diff_seconds(now_utc(), agora)) >= 0.0); print(agora)"""
        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / "program.exe"
            build(emit_c(parse_source(source)), executable)
            variables = {**os.environ, "MINI_TESTE": "ação=漢", "MINI_VAZIA": ""}
            start = datetime.now(timezone.utc)
            result = subprocess.run([str(executable)], capture_output=True, encoding="utf-8", env=variables)
            end = datetime.now(timezone.utc)
        *lines, now = result.stdout.splitlines()
        # Windows does not keep apart a variable without text and one that does not exist.
        self.assertIn(lines, [["true", "Some(ação=漢)", empty, "Nothing", "Nothing", "true"] for empty in ("Some()", "Nothing")[:2 if os.name == "nt" else 1]])
        times = [line.split(" ")[0] for line in result.stderr.splitlines() if " " in line] + [now]
        self.assertEqual([line.partition(" ")[2] for line in result.stderr.splitlines()], ["INFO olá", "WARN a", "", "ERROR "])
        for text in times:
            self.assertTrue(start - timedelta(seconds=1) <= datetime.fromisoformat(text) <= end + timedelta(seconds=1), text)

    def test_folders(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "raiz"

            def create():
                if root.exists():
                    shutil.rmtree(root)
                (root / "sub/fundo").mkdir(parents=True)
                for name in ("a.txt", "b.TXT", ".oculto", "ação.csv", "sub/c.txt", "sub/fundo/d.txt", "[x].txt"):
                    (root / name).write_bytes(name.encode())
            patterns = ["*", "*.txt", "*.csv", "**", "**/*.txt", "*/", "[ab]*", "[!a]*", "?.txt", "[[]x[]]*", ".*", "sub/**/", "s*/*", "a.txt", "nada*", "s*/c.txt"]
            self.compare(f"""let raiz = {json.dumps(root.as_posix())}
fn texto(r: Result[bool, string]) -> string {{ return match r {{ Ok(v) {{ $"{{v}}" }} Err(e) {{ e }} }} }}
for p in {json.dumps(patterns)} {{ print(glob_files(join_path(raiz, "") + "/" + p)); print(glob_files(raiz + "/" + p)) }}
for p in ["", "/", "/sub", "/nada", "/a.txt"] {{ print(list_dir(raiz + p)) }}
for p in ["/novo/um/dois", "/novo/", "/sub", "/a.txt", "/a.txt/x"] {{ print(texto(make_dir(raiz + p))) }}
for [a, b] in [["a.txt", "novo"], ["a.txt", "novo/a.txt"], ["a.txt", "a.txt"], ["a.txt", "./"], ["nada", "x"], ["sub", "x"], ["a.txt", "nada/x"],
               ["a.txt", "nada/"], ["ação.csv", "novo/copia"], ["sub/c.txt", "a.txt"]] {{ print(texto(copy_file(raiz + "/" + a, raiz + "/" + b))) }}
for [a, b] in [["b.TXT", "novo"], ["novo/b.TXT", "b.TXT"], ["b.TXT", "b.TXT"], ["b.TXT", "a.txt"], ["sub", "x"], ["nada", "x"], ["b.TXT", "nada/"], ["b.TXT", "nada/x"],
               [".oculto", "visível"], ["", "x"]] {{ print(texto(move_file(raiz + "/" + a, raiz + "/" + b))) }}
for p in ["visível", "visível", "sub", "", "nada/x"] {{ print(texto(delete_file(raiz + "/" + p))) }}
for p in ["a.txt", "novo/é", "sub", "nada/x", "", "novo/../z"] {{ print(texto(write_text_atomic(raiz + "/" + p, "é\\r\\n" + p))) }}
print(read_text(raiz + "/novo/a.txt")); print(read_text(raiz + "/a.txt")); print(unwrap(list_dir(raiz))); print(cwd())""", before=create)
            self.assertEqual((root / "a.txt").read_bytes(), "é\r\na.txt".encode())
            self.assertEqual((root / "novo/copia").read_bytes(), "ação.csv".encode())
            self.assertEqual(int((root / "novo/copia").stat().st_mtime), int((root / "ação.csv").stat().st_mtime))
            self.assertFalse(list(root.rglob(".mini-*")))

    @unittest.skipUnless(os.name == "posix", "requer links e permissões POSIX")
    def test_links_and_permissions(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "real").write_bytes(b"1")
            (root / "real").chmod(0o640)
            (root / "elo").symlink_to("real")
            (root / "volta").symlink_to("volta")
            (root / "sai").symlink_to("real")
            source = """print(write_text_atomic("elo", "novo")); print(copy_file("elo", "copia")); print(copy_file("elo", "real")); print(move_file("elo", "real"))
print(move_file("elo", "outro")); print(move_file("outro", "elo")); print(delete_file("sai"))
print(write_text_atomic("volta", "fim")); print(glob_files("*")); print(list_dir("quebrado")); print(join_text(unwrap(list_dir("")), ","))"""
            build(emit_c(parse_source(source)), root / "program")
            result = subprocess.run([str(root / "program")], cwd=root, capture_output=True, encoding="utf-8")
            self.assertEqual(result.stdout.splitlines(), [
                "Ok(true)", "Ok(true)", "Err(Origem e destino são o mesmo arquivo)", "Err(Origem e destino são o mesmo arquivo)",
                "Ok(true)", "Ok(true)", "Ok(true)", "Ok(true)", "['copia', 'elo', 'program', 'real', 'volta']",
                "Err(Arquivo ou pasta não existe: quebrado)", "copia,elo,program,real,volta"])
            self.assertTrue((root / "elo").is_symlink())
            self.assertEqual([(root / name).read_bytes() for name in ("real", "copia", "volta")], [b"novo", b"novo", b"fim"])
            self.assertEqual([(root / name).stat().st_mode & 0o777 for name in ("real", "copia")], [0o640, 0o640])

    def test_backup_example(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            executable = root / "backup.exe"
            (root / "origem").mkdir()
            for name in ("ação.txt", "b.txt", "c.csv"):
                (root / "origem" / name).write_bytes(name.encode())
            build(emit_c(parse_source(Path("examples/automacao/backup.mini").read_text(encoding="utf-8"))), executable)
            for copied in (2, 0):
                result = subprocess.run([str(executable), "origem", "destino"], cwd=root, capture_output=True, encoding="utf-8")
                self.assertEqual((result.returncode, len(result.stdout.splitlines()), result.stderr), (0, copied, ""))
            self.assertEqual(sorted(path.name for path in (root / "destino").iterdir()), ["ação.txt", "b.txt"])
            self.assertEqual(subprocess.run([str(executable)], capture_output=True).returncode, 2)

    def test_arguments_and_exit(self):
        sources = {
            'print(args()); append(args(), "x"); print(len(args())); eprint(join_text(args(), "|")); exit(len(args()))': None,
            'fn f(n: int) -> int { if n > 0 { return n }; exit(4) }; print(f(1)); try { f(0) } catch e { print(e) } finally { print("fim") }': 4,
            "try { exit(256) } catch e { print(e) }; try { exit(-1) } catch e { print(e); exit(255) }": 255,
            "fn f() -> int { try { exit(7) } finally { return 5 } }; print(f()); for i in range(2) { try { exit(8) } finally { print(i); continue } }": 0,
            "try { try { exit(9) } finally { print(1 // 0) } } catch e { print(e) }": 0,
            'fn f() -> int { try { exit(5) } finally { return 1 } }; try { exit(6) } finally { print(f()); try { fail("x") } catch e { print(e) } }': 6,
            'let n = if len(args()) == 0 { 1 } else { exit(3) }; print(n); print(map(["1", "2"], eprint))': None,
            'print(parse_options(args(), ["nome"])); if has_flag(args(), "--ajuda") { print(options_help("p", ["nome"])); exit(2) }': None,
        }
        arguments = [], ["a", "é 漢 😀", "", "'\"\\\\", "*"], ["--nome", "ação"], ["--ajuda"]
        program = ("import sys; from mini_runtime.runtime.vm import execute; from mini_runtime.tooling.runner import prepare; "
                   "execute(prepare(sys.argv[1], '.', typed=True), state={'argv': sys.argv[2:]})")
        environment = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        with tempfile.TemporaryDirectory() as directory:
            for number, (source, code) in enumerate(sources.items()):
                executable = Path(directory) / f"program{number}.exe"
                build(emit_c(parse_source(source)), executable)
                for values in arguments:
                    with self.subTest(source=source, values=values):
                        expected = subprocess.run([sys.executable, "-c", program, source, *values], capture_output=True, env=environment)
                        result = subprocess.run([str(executable), *values], capture_output=True)
                        self.assertEqual((result.returncode, result.stdout.splitlines(), result.stderr.splitlines()),
                                         (expected.returncode, expected.stdout.splitlines(), expected.stderr.splitlines()))
                        if code is not None:
                            self.assertEqual(result.returncode, code)

    @unittest.skipIf(os.name == "nt", "o Windows entrega os argumentos em Unicode")
    def test_arguments_must_be_text(self):
        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / "program"
            build(emit_c(parse_source("print(1); print(args())")), executable)
            result = subprocess.run([os.fsencode(executable), b"\xff"], capture_output=True)
            self.assertEqual((result.returncode, result.stdout), (1, b"1\n"))
            self.assertEqual(result.stderr.decode(), "Erro: Linha 1, coluna 17: args exige texto UTF-8\n")

    def test_csv_and_paths(self):
        quote = lambda value: json.dumps(value, ensure_ascii=False)
        inputs = ["", "\n", ",", '""', 'a,b\r\nc,d\n', '"a""b",c',
                  '"a\r\nb",x', '"unterminated', '"a"x', 'a"b,c']
        statements = []
        for value in inputs:
            literal = quote(value)
            statements.append(f'print(is_ok(parse_csv({literal})))')
            statements.append(f'if is_ok(parse_csv({literal})) {{ print(len(format_csv(unwrap(parse_csv({literal}))))) }}')
        for path in ["", ".", "..", "...", "a..", "..foo", "1:foo", "1:/a", "a.", ".hidden", "a.tar.gz", "/a/b.txt", "a/b/",
                     "C:\\dir\\file.txt", "//server/share/file.csv", "ação/😀.txt"]:
            literal = quote(path)
            statements.extend(f'print({name}({literal}))' for name in
                              ("path_stem", "path_suffix", "path_is_absolute"))
        self.compare("; ".join(statements))

    def test_generated_differential(self):
        from tools.check_differential import check
        check(20261222, 50, native=True)

    def test_result_propagation(self):
        self.compare('''
fn number(s: string) -> Result[int, string] {
    try {
        let n = result_context(to_int(s), "entrada")?
        return Ok(n + 1)
    } finally { print("fim") }
}
print(number("41"))
print(number("erro"))
print(error_info("E1", "falha")["code"])
''')

    def test_conditions_and_option_propagation(self):
        self.compare('''
enum F { C(r: float, n: string), P }
fn nome(f: F) -> string {
    match f { C(r, n) if r > 1.0 and len(n) > 1 { return n + "!" } P if false { return "p" } C(_, n) { return n } P { return "ponto" } }
}
for f in [F.C(2.0, "ab"), F.C(2.0, "a"), F.C(0.5, "abc"), F.P] { print(nome(f)) }
for i in range(6) { print(match i { 1, 2 if i > 1 { "dois" } 1 { "um" } 5 if i // 5 == 1 { "cinco" } else { $"{i}" } }) }
fn passo(d: dict[string, string], k: string) -> Option[string] {
    try { return Some(get(d, get(d, k)?)? + ".") } finally { print("fim") }
}
print(passo({"a": "b", "b": "c"}, "a")); print(passo({"a": "b"}, "a"))
''')

    def test_sums_and_searches(self):
        self.compare('''
let nada: list[float] = []
print(sum([1, 2, 3])); print(sum([1, 2], 10)); print(sum(nada)); print(sum([0.1, 0.2, 0.3])); print(sum([-0.0]))
print(any([1, 0], fn(n) => 1 // n > 0)); print(all([0, 1], fn(n) { print(n); return n > 0 }))
print(any(nada, fn(n) => true)); print(all(nada, fn(n) => false))
try { print(sum([9223372036854775807, 1, -5])) } catch e { print(e) }
try { print(sum([1e308, 1e308])) } catch e { print(e) }
for t in [" 12 ", "x", "1.5", "99999999999999999999"] { print(parse_int(t)); print(parse_float(t)) }
''')

    def test_input(self):
        source = '''
let linhas: list[string] = []
while true {
    try {
        match read_line() { Some(l) if l == "sair" { break } Some(l) { append(linhas, l) } Nothing { print("acabou"); break } }
    } catch e { print(e) }
}
print(linhas); print(read_line()); print(read_line())
'''
        entry = "olá\r\n\n{}\n".format("x" * 300).encode() + b"ru\xffim\n\xed\xa0\x80\n\xf0\x9f\x98\x80\nsair\nresto"
        self.compare(source, entry=entry)
        self.compare(source)

    def test_types_of_modules(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "a.mini").write_text(
                "struct b_c { x: int }; enum E { V(p: b_c, next: Option[E]); W }; fn e() -> E { return E.V(b_c(1), Some(E.W)) }",
                encoding="utf-8")
            Path(directory, "a_b.mini").write_text("struct c { x: int }; enum E { W }", encoding="utf-8")
            self.compare("""import a
import a_b
struct E { x: a.E; y: a_b.E }
let e = E(a.e(), a_b.E.W)
print(e); print([e]); print(e == E(a.E.W, a_b.E.W)); print(a.b_c(x: 2)); print(a_b.c(3))
match e.x { V(p, next) { p.x += 1; print(p.x); print(is_some(next)) } W { print(0) } }
""", directory)

    def test_constants_of_modules(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "base.mini").write_text("const passo = 10\nconst nomes = [\"a\"]", encoding="utf-8")
            Path(directory, "util.mini").write_text("""import base as b
struct P { x: int }
const p = P(b.passo * 2)
const triplo = fn(x: int) -> int => x * 3 + b.passo
fn soma(n: int) -> int { return n + p.x }
""", encoding="utf-8")
            self.compare("""import util as u
import base
let passo = 1
append(base.nomes, $"{u.soma(passo)}")
u.p.x += 1
print(base.nomes); print(u.p); print(u.triplo(passo)); print(map([1, 2], u.triplo)); print(base.passo + passo)
let texto = "x"
for i in range(0, 3) { texto += base.nomes[0] }
print(texto)
""", directory)

    def compare(self, source, folder=".", entry=b"", before=lambda: None):
        before()
        with mock.patch("sys.stdin", io.TextIOWrapper(io.BytesIO(entry), encoding="utf-8", errors="surrogateescape", newline="\n")):
            expected = output(prepare(source, folder, typed=True), Limits(policy=None))  # C has no policy.
        with tempfile.TemporaryDirectory() as directory:
            exe = Path(directory) / ("program.exe" if os.name == "nt" else "program")
            build(emit_c(link(parse_source(source), folder)), exe)
            before()
            result = subprocess.run([str(exe)], input=entry, capture_output=True, check=True)
            self.assertEqual(result.stdout.decode("utf-8").splitlines(), expected)

    def test_tuples_as_keys(self):
        self.compare(r"""
type Ponto = (int, int)
struct Mapa { casas: dict[Ponto, string] = {} }
enum E { A(s: set[(int, int)]) }
let d: dict[(int, int), string] = {}
d[(1, 2)] = "a"; d[(2, 1)] = "b"; d[(1, 2)] = "c"
print(d); print(d[(1, 2)]); print((2, 1) in d); print((3, 3) in d); print(len(d))
print(get(d, (2, 1))); print(get(d, (9, 9)))
let s = set([(1, "a", true), (2, "b", false), (1, "a", true)])
print(s); print(add(s, (1, "a", true))); print(add(s, (1, "a", false))); print(remove(s, (2, "b", false))); print(s)
for (x, y) in d { print($"{x},{y}") }
for k, v in d { print(k); print(v) }
let grupos: dict[(string, bool), list[int]] = {}
for i in range(6) { let k = (if i % 2 == 0 { "par" } else { "impar" }, i > 2)
    if k not in grupos { grupos[k] = [] }
    append(grupos[k], i) }
print(grupos)
let m = Mapa(); m.casas[(0, 0)] = "x"; print(m)
print(keys(d)); print(values(d)); print(sort(keys(d)))
print({(1, (2, "z")): 1.5}); print({(i, i * i): i for i in range(3)}); print(set([(i % 2, 0) for i in range(5)]))
print(union(set([(1, 2)]), set([(3, 4)]))); print(intersection(set([(1, 2)]), set([(1, 2), (3, 4)]))); print(difference(set([(1, 2), (5, 5)]), set([(1, 2)])))
print({(1, 2): 1, (3, 4): 2} == {(3, 4): 2, (1, 2): 1}); print(set([(1, 2)]) == set([(2, 1)]))
fn conta[T](xs: list[T]) -> dict[T, int] { let r: dict[T, int] = {}
    for x in xs { r[x] = value_or(get(r, x), 0) + 1 }
    return r }
print(conta([(1, 1), (1, 1), (2, 3)])); print(conta(["a", "b", "a"]))
fn par[T](x: T) -> set[(T, int)] { return set([(x, 1)]) }
print(par("q"))
let f = freeze({(1, 2): "g"}); print(f[(1, 2)]); print((1, 2) in f)
let g: set[(int, int)] = set([])
for x in range(300) { for y in range(20) { add(g, (x, y)) } }
let n = 0; for x in range(310) { for y in range(20) { if (x, y) in g { n += 1 } } }
print(n); print(len(g)); for x in range(300) { remove(g, (x, 3)) }; print(len(g)); print((5, 3) in g); print((5, 4) in g)
print(E.A(set([(1, 2)]))); print(copy(m))
remove(d, (1, 2)); print(d)
try { print(d[(7, 8)]) } catch e { print(e) }
let z: dict[(string, (bool, int)), int] = {}
try { print(z[("it's \"x\"\n", (true, -1))]) } catch e { print(e) }
""")

    def test_values_without_a_name(self):
        self.compare("""
struct P { n: int
    fn salvar(p) -> Result[int, string] { print(p.n); return Ok(p.n) }
}
fn f(x: string) -> Result[string, string] { print(x); return Err(x) }
f("a"); let _ = f("b"); let _ = 2; _ = f("c"); P(1).salvar(); let _ = []; let _ = fn(x: int) => x
for _ in range(2) { let _ = f("d"); _ = "e"; print(_) }
map(["g"], f)
let g = fn() { let _ = f("h") }; g()
""")

    def test_booleans_inside_other_values(self):
        self.compare("""
struct P { a: bool, s: string }
enum E { A(b: bool), B }
print([true, false]); print({"a": true}); print({true: [1.5], false: []}); print(set([true])); print((true, "a"))
print(Some([true])); print(P(false, "x")); print([E.A(true), E.B]); print([Some(("a", false)), Nothing()]); print(freeze([true]))
try { print({true: 1}[false]) } catch e { print(e) }
try { print(unwrap(Err(true))) } catch e { print(e) }
""")

    def test_exceptions_and_control_flow(self):
        self.compare("""
fn fail() -> float { return 1 / 0 }
fn f() -> int {
    try { return 7 } finally { print(1) }
}
try { print(fail()) } catch e { print(2) } finally { print(3) }
for n in range(4) {
    try {
        if n == 1 { continue }
        if n == 2 { break }
        print(n)
    } finally { print(4) }
}
print(f())
""")

    def test_collections_and_named_calls(self):
        self.compare("""
struct P { n: int }
fn twice(n: int) -> int { return n * 2 }
let xs: list[P] = [P(n: 2), P(n: 3)]
let d: dict[string, int] = {}
d["a"] = 4
for p in xs { print(twice(n: p.n)) }
print(d["a"])
""")

    def test_float_formatting(self):
        self.compare("print(1.0); print(0.1); print(0.00001); print(10000000000000000.0); print(1 / 3); print(-0.0)")

    def test_primitive_conversions(self):
        self.compare('''
print(unwrap(to_string(-9223372036854775808)))
print(unwrap(to_string(9223372036854775807)))
print(unwrap(to_string(true)))
print(unwrap(to_string(false)))
print(unwrap(to_string("ação")))
print(unwrap(to_int(-42)))
print(unwrap(to_float(42)))
print(unwrap(to_float(1.25)))
print(unwrap_err(to_int(true)))
print(unwrap_err(to_float(false)))
''')

    def test_conversion_edges(self):
        values = ["", "  +42  ", "-9223372036854775808", "9223372036854775808",
                  "1.5", "1e3", "1e999", "nan", "１２", "\u00a0-3\u3000", ".5", "1e+"]
        statements = []
        for value in values:
            literal = json.dumps(value, ensure_ascii=False)
            statements.extend((f"print(to_int({literal}))", f"print(to_float({literal}))"))
        for value in ("0.0", "-0.0", "1.5", "-42.0", "100000000000000000000.0", "0.00001"):
            statements.extend((f"print(to_int({value}))", f"print(unwrap(to_string({value})))"))
        self.compare("; ".join(statements))

    def test_nested_error_handlers(self):
        self.compare("""
try {
    try { print(1 / 0) } catch e { print(1 / 0) } finally { print(1) }
} catch e { print(2) } finally { print(3) }
""")

    def test_generated_arithmetic(self):
        rng = random.Random(20261217)
        expressions = [f"({rng.randrange(-20, 21)} {rng.choice(['+', '-', '*'])} {rng.randrange(-20, 21)})"
                       for _ in range(100)]
        self.compare("; ".join(f"print({expr})" for expr in expressions))

    def test_temporary_strings(self):
        self.compare('let x = "Olá"; for n in range(4) { print((x + " ") + "!") }')

    def test_text_predicates(self):
        self.compare('print(starts_with("ação", "aç")); print(ends_with("ação", "ão")); '
                     'print(starts_with("", "")); print(ends_with("a", "long")); '
                     'print(ends_with("😀", "😀"))')

    def test_unicode_trim(self):
        values = ["", "  ação  ", "\t\n", "\u00a0😀\u3000", "\u2003a b\u202f",
                  "\u001cabc\u0085", "é\u200b", "  a  b  "]
        self.compare("; ".join(f"print(trim({json.dumps(value, ensure_ascii=False)}))" for value in values))

    def test_generated_text_split_join(self):
        rng = random.Random(20261218)
        quote = lambda value: json.dumps(value, ensure_ascii=False)
        statements = ['let empty: list[string] = []; print(join_text(empty, ","))',
                      'try { split_text("abc", "") } catch e { print(ends_with(e, "split_text exige um separador")) }']
        for _ in range(80):
            separator = rng.choice([",", "ç", "😀", "::"])
            value = separator.join(rng.choices(["", "a", "ação", "😀", "xyz"], k=rng.randrange(1, 7)))
            statements.append(f"print(join_text(unwrap(split_text({quote(value)}, {quote(separator)})), {quote('|')}))")
        self.compare("; ".join(statements))

    def test_generated_collections_functions_and_exceptions(self):
        from tools.fuzz_semantics import generated_program
        rng = random.Random(20261220)
        programs = []
        for index in range(24):
            source = generated_program(rng, index)
            source = re.sub(r"\b(xs|d|f|add|calc|divide|identity|x|y)\b", lambda match: f"{match[0]}_{index}", source)
            programs.append(source)
        self.compare("; ".join(programs))

    def test_scratch_unwinding(self):
        self.compare("""
let xs = [1, 2]
for a in xs {
    try {
        for b in xs { print(1 / 0) }
    } catch e { print(a) } finally { print(9) }
}
for n in xs { if n == 1 { break } }
print(8)
""")

    def test_gc_keeps_nested_roots(self):
        self.compare('''
struct Box { value: string }
fn make(x: string) -> Box { return Box(x + x) }
fn build(x: string) -> list[Box] {
    let result: list[Box] = []
    for n in range(2500) { append(result, make(x)) }
    return result
}
let xs = build("''' + "a" * 512 + '''")
print(len(xs))
print(len(xs[0].value))
print(len(xs[2499].value))
''')

    def test_gc_reclaims_unreachable_allocations(self):
        source = '''
fn make(x: string) -> string { return x + x }
for n in range(5000) {
    let size = len(make("''' + "a" * 512 + '''"))
}
'''
        generated = emit_c(parse_source(source))
        before, after = generated.rsplit("return 0;", 1)
        generated = ('#define MINI_GC_STATS\n' + before
                     + 'printf("GC:%zu:%zu\\n", mini_gc_runs, mini_gc_reclaimed); return 0;'
                     + after)
        with tempfile.TemporaryDirectory() as directory:
            exe = Path(directory) / ("program.exe" if os.name == "nt" else "program")
            build(generated, exe)
            result = subprocess.run([str(exe)], capture_output=True, text=True, check=True)
        _, runs, reclaimed = result.stdout.strip().split(":")
        self.assertGreater(int(runs), 0)
        self.assertGreater(int(reclaimed), 1_000_000)

    def test_generics_variants_and_unicode(self):
        self.compare('''
fn identity[T](x: T) -> T { let y: T = x; return y }
let a = identity(42)
let b = identity("Olá")
print(a)
print(b)
print(unwrap(Some(7)))
print(value_or(Nothing(), 9))
let r: Result[int, string] = Err("erro")
print(unwrap_err(r))
print(is_ok(Ok(1)))
let d = {"a": 3}
print(value_or(get(d, "a"), 0))
print(value_or(get(d, "b"), 0))
let xs = range(2, 5)
print(xs[0])
print("á😀"[-1])
for c in "á😀" { print(c) }
''')

    def test_compound_display(self):
        self.compare('''
struct Point { x: int; label: string }
print(Point(3, "abc"))
print([1, 2, 3])
print(["a", "b"])
print({"a": 1, "b": 2})
print([true, false])
print(Some("hello"))
print(Err("bad"))
print([[1, 2], [3]])
''')

    def test_composite_equality(self):
        self.compare('''
struct Point { x: int; label: string }
let a = {"first": [1, 2], "second": [3]}
let b = {"second": [3], "first": [1, 2]}
print(a == b)
print(a != {"first": [1, 4], "second": [3]})
print(Point(1, "a") == Point(1, "a"))
print(Point(1, "a") != Point(2, "a"))
print(Some([1, 2]) == Some([1, 2]))
print(Ok(1) != Err("bad"))
''')

    def test_errors_have_the_text_and_the_position_of_the_vm(self):
        failures = ["print(1 // zero)", "print(1.5 % 0.0)", "print(9223372036854775807 * 9223372036854775807)", "print(xs[3])",
                    "xs[1 // zero] = 2", 'd["b"] += 1', "print({true: 1}[false])", 'print("é"[1])', "insert(xs, 9, 1)", "remove(xs, 5)",
                    "let [a, b] = xs", "print(unwrap(nada))", 'print(unwrap(to_int("x")))', "print(unwrap(erro))", "print(unwrap_err(certo))",
                    "assert(zero == 1)", 'fail($"meu {zero}")', "print(sqrt(-1.0))", "print(pow(2, -1))", "print(pow(-1.0, 0.5))",
                    "print(floor(1e300))", "print(round(1.5, 16))", 'print(replace("a", "", "b"))', "print(random_int(2, 1))",
                    "print(random_item(slice(xs, 0, 0)))", "for i in range(0, 5, zero) { print(i) }", "for i in range(1000001) { print(i) }",
                    "try { try { fail(\"a\") } finally { print(1) } } catch e { fail(e + \"b\") }",
                    "try { xs[7] = 1 } finally { try { print(1 // zero) } catch e { print(e) } }", "let no = No(); append(no.filhos, no)"]
        self.compare("""
struct No { filhos: list[No] = [] }
let xs = [1]
let d = {"a": 1}
let zero = 0
let nada: Option[int] = Nothing()
let erro: Result[int, int] = Err(7)
let certo: Result[int, string] = Ok(1)
""" + "\n".join(f"try {{ {failure} }} catch e {{ print(e) }}" for failure in failures))

    def test_error_that_ends_the_program(self):
        for source, expected in {
            'print(1)\nfn f(n: int) -> int { return 1 // n }\nprint(f(0))': "Erro: Linha 2, coluna 30: divisão por zero\n",
            'print(1)\ntry { fail("meu erro") } finally { try { print([1][2]) } catch e { } }': "Erro: Linha 2, coluna 7: meu erro\n",
        }.items():
            with self.subTest(source=source), tempfile.TemporaryDirectory() as directory:
                exe = Path(directory) / ("program.exe" if os.name == "nt" else "program")
                build(emit_c(parse_source(source)), exe)
                result = subprocess.run([str(exe)], capture_output=True, encoding="utf-8")
                self.assertEqual((result.returncode, result.stdout, result.stderr), (1, "1\n", expected))

    def test_numeric_and_constants(self):
        self.compare('''
const minimum = -9223372036854775808
const maximum = 9223372036854775807
print(minimum)
print(maximum)
try { print(maximum + 1) } catch e { print("overflow") }
try { print(-minimum) } catch e { print("overflow") }
try { print(1 / 0) } catch e { print("zero") }
print(7 / 2)
''')

    def test_float_overflow(self):
        self.compare('let x = ' + '9' * 155 + '.0; try { print(x * x) } catch e { print("overflow") }')

    def test_rounding_matches(self):
        values = [0.5, 1.5, 2.5, 2.675, 1.005, 0.125, 0.375, 1e-7, 123456789.987654321, 4503599627370497.5, 1e22, 0.1]
        text = ", ".join(repr(sign * value) for value in values for sign in (1.0, -1.0))
        self.compare(f"for x in [{text}] {{ for n in range(16) {{ print(round(x, n)) }}; try {{ print(round(x)); print(floor(x)); "
                     'print(ceil(x)) } catch e { print("grande") } }')

    def test_frozen_snapshots(self):
        self.compare('''
let xs: list[list[int]] = [[1, 2]]
let f = freeze(xs)
xs[0][0] = 9
print(f)
print(f[0][1])
let copy = thaw(f)
copy[0][0] = 8
print(f[0][0])
for row in f { print(row[0]) }
let d = freeze({"a": [1], "b": [2]})
print(d["a"][0])
print(d == freeze({"b": [2], "a": [1]}))
''')
