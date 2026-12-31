"""Run a native GC stress program under the compiler's address sanitizer."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from mini_runtime.frontend.compiler import parse_source
from mini_runtime.native.build import compiler_command, find_compiler, is_msvc
from mini_runtime.native.generator import emit_c
from tools.visual_studio import run_with_msvc

SOURCE = '''
struct Box { value: string }
fn make(s: string) -> Box { return Box(s + s) }
let kept: list[Box] = []
for i in range(3000) {
    let b = make("''' + "a" * 512 + '''")
    if i < 4 { append(kept, b) }
    let parts = unwrap(split_text("a,ação,b", ","))
    assert(join_text(parts, "|") == "a|ação|b")
    let rows = unwrap(parse_csv("a,b"))
    assert(format_csv(rows) == "a,b\\r\\n")
    assert(path_stem("arquivo.csv") == "arquivo")
    try { print(1 / 0) } catch e { }
}
assert(len(kept) == 4)
assert(len(kept[0].value) == 1024)
let values: list[list[int]] = [[1, 2], [3]]
let snapshot = freeze(values)
values[0][0] = 9
let copy = thaw(snapshot)
assert(copy[0][0] == 1)
assert(snapshot[1][0] == 3)
for i in range(300) {
    let found = unwrap(regex_find("ação 123", $"(\\\\w+) (\\\\d{{{i % 40 % 4}}})(z{i})?"))
    assert(found[1] == "ação" and found[3] == "")
    assert(regex_replace("a-b", "(\\\\w)", "$1$1") == "aa-bb" and len(regex_find_all("a1b2", "[a-z]")) == 2)
    try { regex_test("a", $"({i}") } catch e { assert(ends_with(e, "sem ')'")) }
}
for i in range(200) {
    assert(upper("ação ß") == "AÇÃO SS" and lower("ΑΣ É") == "ας é")
    assert(write_text("audit.txt", repeat("é\\r\\n", i * 20)))
    assert(len(read_text("audit.txt")) == i * 40 and file_is_file("./audit.txt"))
    assert(not is_ok(try_read_text("nada")) and not file_exists("nada/x"))
    try { read_text("nada") } catch e { assert("Arquivo ou pasta não existe: nada" in e) }
}
for i in range(300) {
    let options = unwrap(parse_options(["--nome", $"ação {i}", $"--x={i}"], ["nome", "x"]))
    assert(options["nome"] == $"ação {i}" and options["x"] == $"{i}" and len(args()) == 0)
    assert(not is_ok(parse_options(["--y"], ["x"])) and len(options_help("p", ["x", "y"])) == 35)
}
assert(is_ok(make_dir("pasta/a/b")) and is_ok(make_dir("pasta/a")) and not is_ok(make_dir("audit.txt")))
for i in range(200) {
    assert(is_ok(write_text_atomic("pasta/é.txt", $"{i}")) and is_ok(copy_file("pasta/é.txt", "pasta/a/b")))
    assert(read_text("pasta/a/b/é.txt") == $"{i}" and len(unwrap(list_dir("pasta"))) == 2 and len(cwd()) > 0)
    assert(not is_ok(copy_file("nada", "x")) and not is_ok(list_dir("nada")) and not is_ok(write_text_atomic("pasta", "x")))
    assert(len(glob_files("pasta/**/*.t[x]t")) == 2 and len(glob_files("pasta/**")) == 5 and len(glob_files("[")) == 0)
    assert(is_ok(move_file("pasta/é.txt", "pasta/mó.txt")) and is_ok(move_file("pasta/mó.txt", "pasta/é.txt")) and is_ok(write_text_atomic("fora.txt", "x")))
    assert(not is_ok(move_file("pasta/é.txt", "pasta/a/b")) and not is_ok(move_file("nada", "x")) and is_ok(delete_file("fora.txt")) and not is_ok(delete_file("pasta")))
    assert(path_parent("a/b/") == "a" and path_name(join_path("a", "ç")) == "ç")
}
let texto = "{\\"a\\": [1, 2.5, \\"é\\\\n\\", {\\"b\\": null}], \\"n\\": 12345678901234567890, \\"i\\": 7}"
struct Registro { id: int, nome: string, nota: Option[float], filhos: list[Registro] }
struct Ficha { xs: list[int] = [1, 2], t: string = "é", donos: list[Registro] = [Registro(1, "a", Some(1.5), [])] }
for i in range(2000) {
    let registro = Registro(i, $"é{i}", Some(as_float(i)), [Registro(1, "f", Nothing(), [])])
    let misto: json = {"r": registro, "id": i, "xs": [i, "a", [true]], "loop": [{"n": n, "t": $"{n}"} for n in range(5)]}
    assert(misto == unwrap(json_parse(json_stringify(misto))) and len(json_stringify([registro, registro])) > 100)
    let lido: Registro = unwrap(from_json(json_stringify(registro)))
    let falha: Result[list[Registro], string] = from_json(to_json([registro, registro]))
    let ruim: Result[Registro, string] = from_json($"{{\\"id\\": {i}, \\"nome\\": \\"é\\", \\"filhos\\": [{{\\"id\\": 1.5}}]}}")
    let feito: Ficha = unwrap(from_json("{}")); append(feito.xs, i); append(feito.donos[0].filhos, lido)
    assert(lido == registro and is_ok(falha) and unwrap_err(ruim) == "filhos[0].id: esperado int, recebido float" and len(feito.xs) == 3)
    try { print(to_json(registro) == to_json([[misto]]) and fail("x")) } catch e { assert(e != "") }
}
for i in range(2000) {
    let dados = unwrap(json_parse(texto))
    assert(dados == unwrap(json_parse(json_stringify(dados))) and value_or(json_as_int(unwrap(json_get(dados, "i"))), 0) == 7)
    assert(len(unwrap(json_as_list(unwrap(json_get(dados, "a"))))) == 4 and len(unwrap(json_keys(dados))) == 3 and json_as_float(dados) == Nothing())
    assert(json_as_int(unwrap(json_get(dados, "n"))) == Nothing() and len(json_stringify([dados, dados])) > 100)
    assert(not is_ok(json_parse(slice(texto, 0, i % 50))) and not is_ok(json_parse("\\"\\\\ud800\\"")))
}
for i in range(3000) {
    let data = unwrap(date_add_days("2024-02-28T23:59:59.5-03:00", i))
    assert(unwrap(date_diff_seconds(data, "2024-02-29T02:59:59.5Z")) == as_float(i) * 86400.0 and is_ok(date_add_days(now_utc(), i)))
    assert(not is_ok(date_add_days(slice("2026-13-01T10:20:30,5+03", 0, i % 24), 0)) and env("NADA_") == Nothing())
}
for i in range(40) {
    let found = run_process(["sort", $"nada{i}"])
    assert(not is_ok(found) and not is_ok(run_process([$"nada{i}"])) and not is_ok(run_process([])))
    let version = run_process(["cmake", "--version"])
    assert(is_ok(version) == is_ok(run_process(["cmake", "--version"])))
}
fn stops(n: int) -> int { try { if n == 300 { exit(0) }; return n } finally { assert(n >= 0) } }
let index: dict[string, list[int]] = {}
for i in range(20000) { index[unwrap(to_string(i))] = [i] }
for i in range(20000) { assert(index[unwrap(to_string(i))][0] == i) }
try { for i in range(301) { stops(i) } } catch e { assert(false) }
assert(false)
'''


def main():
    # MSVC's developer environment also exposes its ASan runtime DLL on PATH.
    if os.name == "nt" and not shutil.which("cl"):
        status = run_with_msvc(subprocess.list2cmdline([sys.executable, "-m", "tools.audit_native_memory"]))
        if status is not None:
            return status
    names = ("cl", "clang", "gcc", "cc") if os.name == "nt" else ("clang", "gcc", "cc", "cl")
    compiler = find_compiler(names)
    if not compiler:
        print("Compilador C com sanitizador indisponível.")
        return 1
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        source = root / "audit.c"
        executable = root / ("audit.exe" if os.name == "nt" else "audit")
        source.write_text(emit_c(parse_source(SOURCE)), encoding="utf-8")
        if is_msvc(compiler):
            command = [*compiler_command(compiler, source, executable, ("/fsanitize=address", "/Zi")),
                       "/link", "/INCREMENTAL:NO"]
        else:
            command = compiler_command(compiler, source, executable, (
                "-g", "-O1", "-fsanitize=address,undefined", "-fno-omit-frame-pointer"))
        subprocess.run(command, cwd=root, check=True, timeout=120)
        environment = dict(os.environ)
        if sys.platform.startswith("linux"):
            environment.setdefault("ASAN_OPTIONS", "detect_leaks=1:halt_on_error=1")
            environment.setdefault("UBSAN_OPTIONS", "halt_on_error=1")
        subprocess.run([str(executable)], cwd=root, env=environment, check=True, timeout=60)
    print("Auditoria de memória concluída.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
