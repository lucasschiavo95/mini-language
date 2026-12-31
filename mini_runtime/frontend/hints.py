"""What to write in Mini in place of what other languages have, shown at the end of error messages."""

VALUES = {
    **dict.fromkeys(("null", "None", "nil", "undefined"), "use Nothing(), com o tipo Option[...]"),
    "_": "_ não guarda o valor, então dê um nome a ele",
    "True": "use true", "False": "use false",
    **dict.fromkeys(("self", "this"), "o valor antes do ponto é o primeiro parâmetro do método"),
}
FUNCTIONS = {
    **dict.fromkeys(("str", "String", "toString"), 'use $"{valor}"'),
    **dict.fromkeys(("println", "echo", "puts", "printf"), "use print(valor)"),
    **dict.fromkeys(("input", "readline", "scanf"), "use read_line(), que dá um Option[string]"),
    **dict.fromkeys(("assert_eq", "assertEqual", "assert_equal", "expect"), "use assert(a == b)"),
    "push": "use append(lista, valor)",
    **dict.fromkeys(("length", "size"), "use len(valor)"),
    **dict.fromkeys(("int", "parseInt"), "use parse_int(texto) ou floor(numero)"),
    **dict.fromkeys(("float", "parseFloat"), "use parse_float(texto) ou as_float(numero)"),
    **dict.fromkeys(("raise", "throw", "panic", "error"), "use fail(mensagem)"),
    **dict.fromkeys(("split", "explode"), "use split_text(texto, separador)"),
    **dict.fromkeys(("join", "implode"), "use join_text(textos, separador)"),
    **dict.fromkeys(("contains", "includes", "has"), "use valor in lista, que também aceita dicionário e conjunto"),
    **dict.fromkeys(("stringify", "dumps", "json_dumps", "json_encode", "to_dict"), "use json_stringify(valor), ou to_json(valor) para o tipo json"),
    **dict.fromkeys(("loads", "json_loads", "json_decode", "parse_json", "json_read"), "use from_json(texto) para ler uma estrutura, ou json_parse(texto)"),
    "ord": "use char_code(texto)", "chr": "use char_from_code(codigo)",
    "hex": 'use $"{numero:x}"', "bin": 'use $"{numero:b}"', "oct": 'use $"{numero:o}"',
    **dict.fromkeys(("date_parse", "parse_date", "strptime", "date_format", "format_date", "strftime"),
                    "uma data é um texto como 2026-01-31; veja date_add_days e date_diff_seconds"),
    **dict.fromkeys(("read_file", "file_read", "open"), "use read_text(caminho), ou try_read_text(caminho) para tratar o erro"),
    **dict.fromkeys(("write_file", "file_write"), "use write_text(caminho, texto)"),
    "distinct": "use unique(lista) para tirar os repetidos", "Set": "use set(lista)",
    "discard": "use remove(colecao, valor)", "delete": "use remove(colecao, valor) ou, para um arquivo, delete_file(caminho)",
    **dict.fromkeys(("unlink", "remove_file", "rm", "erase_file"), "use delete_file(caminho)"),
    **dict.fromkeys(("rename", "rename_file", "mv", "move"), "use move_file(origem, destino)"), "intersect": "use intersection(a, b)",
    "enumerate": "use for posicao, valor in lista", "strip": "use trim(texto)", "sorted": "use sort(lista)",
    "reversed": "use reverse(lista)", "clone": "use copy(valor)", "each": "use for valor in lista",
}
TYPES = {
    **dict.fromkeys(("str", "String", "char", "text"), "use string"),
    **dict.fromkeys(("number", "num"), "use int ou float"),
    **dict.fromkeys(("Int", "integer", "Integer", "long", "i32", "i64"), "use int"),
    **dict.fromkeys(("Float", "double", "Double", "f64"), "use float"),
    **dict.fromkeys(("Bool", "boolean", "Boolean"), "use bool"),
    **dict.fromkeys(("array", "Array", "List", "Vec", "vector"), "use list[tipo]"),
    **dict.fromkeys(("map", "Map", "HashMap", "Dict", "object"), "use dict[chave, valor]"),
    **dict.fromkeys(("void", "None", "null", "unit"), "uma função sem resultado não declara o tipo dele"),
    **dict.fromkeys(("tuple", "Tuple", "pair", "Pair"), "use (tipo, tipo)"),
    **dict.fromkeys(("Set", "HashSet"), "use set[tipo]"),
}
STATEMENTS = {
    **dict.fromkeys(("elif", "elsif", "elseif"), "use else if"),
    **dict.fromkeys(("def", "func", "function", "fun", "sub"), "use fn nome(...) { ... }"),
    **dict.fromkeys(("throw", "raise"), "use fail(mensagem)"),
    **dict.fromkeys(("var", "val", "mut"), "use let nome = valor"),
    **dict.fromkeys(("test", "describe", "it"), 'use test "nome" { ... }'),
    "typedef": "use type Nome = tipo", "alias": "use type Nome = tipo",
    "class": "use struct", "switch": "use match", "foreach": "use for", "loop": "use while true",
    "except": "use catch", "del": "use remove(lista, posicao) ou remove(dicionario, chave)",
}
OPERATORS = {("*", "*"): "use pow(base, expoente)", ("+", "+"): "use nome += 1", ("-", "-"): "use nome -= 1"}


COMPARISONS = {"==", "!=", "<", "<=", ">", ">="}


def advice(table, name):
    return f"; {table[name]}" if name in table else ""


def syntax_advice(tokens, index, wanted=""):
    """Return what to write in place of the token that the parser did not expect."""
    token, before = tokens[index].value, tokens[index - 1] if index else None
    if token == "..":
        return "; use range(inicio, fim), que para antes do fim"
    if token == "=>":
        return "; o bloco de um caso vem logo depois dele, sem =>" if wanted == "'{'" else "; use fn(x) => valor"
    if before is None:
        return ""
    if token in COMPARISONS and compared(tokens, index):
        return "; compare duas vezes, como em 1 < x and x < 3"
    if token == "=" and wanted == "'{'":
        return "; para comparar, use =="
    if token == "=" and before.value == "for" or token == "=" and index > 1 and tokens[index - 2].value == "for":
        return "; para contar, use for i in range(fim)"
    if token == ":" and before.kind == "NAME" and index + 1 < len(tokens) and tokens[index + 1].value == "=":
        return f"; use let {before.value} = valor"
    if before.value == "f" and tokens[index].kind == "STRING":
        return '; use $"{valor}"'
    if token == "as":
        return "; use as_float(numero), floor(numero) ou $\"{valor}\""
    if before.value == ")" and wanted == "'{'":
        return "; os comandos ficam sempre entre chaves"
    if before.value == "print":
        return "; use print(valor)"
    if token == "for" and wanted.endswith("')'"):
        return "; um for dentro de um valor cria uma lista, entre colchetes, como em [x * 2 for x in xs]"
    if before.value == "." and tokens[index].kind == "NUMBER":
        return "; para ler um valor de uma tupla, use nome[0]"
    if before.value == "case" and wanted == "'{'":
        return "; escreva o valor direto, sem case"
    if before.value == "new":
        return "; escreva Nome(...), sem new"
    if token == "if" and before.line == tokens[index].line:
        return "; use if condicao { a } else { b }"
    if before.value == "?" and any(item.value == ":" and item.line == before.line for item in tokens[index:]):
        return "; use if condicao { a } else { b }"
    if token == "let" and before.value == "(":
        return "; para contar, use for i in range(fim)"
    if token == "{" and before.value == "let":
        return "; para separar uma estrutura, leia cada campo, como em let nome = pessoa.nome"
    if token == "," and wanted == "'='":
        return "; para vários nomes, use let [a, b] = lista ou let (a, b) = tupla"
    if token == "{" and before.kind == "NAME" and wanted != "'{'":
        return f"; para criar uma estrutura, use {before.value}(campo: valor)"
    if before.value == "[" and token == "]" and index > 1 and tokens[index - 2].kind == "NAME":
        return f"; use list[{tokens[index - 2].value}]" if "tipo" in wanted else ""
    # The parser refuses the second + of i++, but only what comes after i--.
    return advice(OPERATORS, (before.value, token)) or advice(OPERATORS, (tokens[index - 2].value if index > 1 else "", before.value))


def compared(tokens, index):
    """Tell whether another comparison comes before this one in the same expression."""
    depth = 0
    for item in reversed(tokens[:index]):
        if item.value in (")", "]"):
            depth += 1
        elif item.value in ("(", "["):
            depth -= 1
        if depth < 0 or item.kind == "NEWLINE" or not depth and item.value in ("{", "}", ";", ",", "and", "or", "not", "=", "if", "while"):
            return False
        if not depth and item.value in COMPARISONS:
            return True
    return False
