"""Errors that tell what to write in place of what other languages have."""
import unittest

from mini_runtime.frontend.compiler import parse_source
from mini_runtime.frontend.diagnostics import SourceError
from mini_runtime.semantics.checker import check


class HintTests(unittest.TestCase):
    def test_syntax_of_other_languages(self):
        for source, message in {
            "if true { } elif false { }": "use else if",
            "let a = 1; print(0 < a < 3)": "compare duas vezes",
            "let a = 1; if a = 1 { }": "para comparar, use ==",
            "x := 1": "use let x = valor",
            'print(f"a")': r'use \$"\{valor\}"',
            "if (true) print(1)": "ficam sempre entre chaves",
            "for i = 0; i < 3; i += 1 { }": r"use for i in range\(fim\)",
            "let a = 1 as float": r"use as_float\(numero\)",
            'print "a"': r"use print\(valor\)",
            "let a: int[] = [1]": r"use list\[int\]",
            "def f() { }": "use fn nome",
            "var x = 1": "use let",
            'throw "x"': "use fail",
            "let x = 2 ** 3": "use pow",
            "let i = 0; i++": r"use nome \+= 1",
            "let i = 0; i--": "use nome -= 1",
            "let c = true; let x = c ? 1 : 2": "use if condicao",
            "for (let i = 0; i < 3; i += 1) { }": r"use for i in range\(fim\)",
            "struct P { a: int }; let {a} = P(1)": r"leia cada campo, como em let nome = pessoa\.nome",
            "let a, b = [1, 2]": r"use let \[a, b\]",
            "for i in 0..3 { }": "use range",
            "let f = x => x": "use fn",
            "let x = 1 if true else 2": "use if condicao",
            "print(1 if true else 2)": "use if condicao",
            "struct P { x: int }; let p = P { x: 1 }": r"use P\(campo: valor\)",
            "struct P { x: int }; let p = new P(1)": "sem new",
            "match 1 { 1 => { } else { } }": "sem =>",
            "match 1 { case 1 { } else { } }": "sem case",
            'print("a", "b")': "para juntar vários",
            "try { } catch { }": "dê um nome ao erro",
        }.items():
            with self.subTest(source=source), self.assertRaisesRegex(SourceError, message):
                parse_source(source)

    def test_names_of_other_languages(self):
        for source, message in {
            "let x = null": r"use Nothing\(\)",
            "print(True)": "use true",
            "enum C { A, B }; print(A)": r"escreva C\.A",
            "print(str(1))": "use ",
            "let x = input()": "use read_line",
            "let xs = [1]; xs.push(2)": "use append",
            "let xs = [1]; print(xs.length)": "use len",
            'let d = {"a": 1}; print(d.a)': r'use dicionario\["a"\]',
            'print(text_split("a", "b"))': "você quis dizer 'split_text'",
            'print(file_read("a"))': r"use read_text\(caminho\)", 'print(parse_date("a"))': "date_add_days",
            'let s = "a"; print(s.len())': r"escreva len\(s\)$", 'print("a".split_text(","))': r"escreva split_text\(valor, \.\.\.\)$",
            "struct P { a: int }; print(P())": "P espera 1 campo; falta a", "struct P { a: int }; print(P(1, 2))": "espera 1 campo$",
            'let d = {"a": 1, "b": true}': "os valores exigem tipos iguais: int e bool",
            "let s = set([(1, 2.5)])": r"e não \(int, float\)$", "let d: dict[list[int], int] = {}": r"e não list\[int\]$",
            'let x: str = "a"': "use string",
            "fn f() -> void { }": "não declara o tipo",
            "fn f() -> int { 1 }": "use return antes",
            "fn f() -> int { }": "todos os caminhos$",
            'print(parse_int("1") + 1)': "use match ou unwrap",
            'let x = if true { 1 } else { parse_int("1") }': "use match ou unwrap",
            'rename("a", "b")': r"use move_file\(origem, destino\)",
            'unlink("a")': r"use delete_file\(caminho\)",
            'delete("a")': r"para um arquivo, delete_file\(caminho\)",
            "json_dumps([1])": r"use json_stringify\(valor\)", 'parse_json("1")': r"use from_json\(texto\) para ler uma estrutura, ou json_parse\(texto\)",
            "print(1 == 1.5)": r"escreva 1\.0$",
            "print(1.5 - 0x10)": r"escreva 16\.0$",
            "print(len([1]) * 1.5)": r"use as_float\(\.\.\.\) no valor int$",
            "let x: float = 1": r"esperado float, recebido int; escreva 1\.0$",
            "let x: list[float] = [0.5, -2]": r"escreva -2\.0$",
            "let x: float = 1 + 2": r"use as_float\(\.\.\.\)$",
            "const N = -1; fn f(x: float = N) { print(x) }": r"use as_float\(\.\.\.\)$",
            "let x: int = 1.5": "use to_int e trate o Result",
        }.items():
            with self.subTest(source=source), self.assertRaisesRegex(SourceError, message):
                check(parse_source(source))

    def test_names_that_the_program_declares(self):
        check(parse_source("struct List { x: int }; fn input() -> int { return 1 }; let new = input(); let case = List(new); print(case.x)"))
