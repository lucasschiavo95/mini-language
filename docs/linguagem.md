# Linguagem Mini

O Mini é uma linguagem de scripts com tipagem estática por padrão na CLI.
Use `mini check arquivo.mini` para verificar um programa. A interface
`main.py` mantém um modo dinâmico quando `--typed` não é informado.

## Valores e expressões

Os tipos básicos são `int`, `float`, `bool`, `string` e `json`.
Strings usam aspas duplas e escapes JSON. Comentários começam com `#`.
Comandos terminam em quebra de linha ou ponto e vírgula. Operadores lógicos
usam curto-circuito. `/` divide e sempre retorna `float`; `%` retorna o resto,
com o sinal do divisor, o que serve para testar múltiplos e percorrer listas
em círculo. Consulte a [especificação](especificacao.md) para as
regras numéricas e a gramática.

## Variáveis e controle de fluxo

```mini
const limite: int = 3
let total = 0
for n in range(limite) {
    total = total + n
}
if total > 0 {
    print(total)
}
```

Blocos criam escopos locais. `const` impede a reatribuição do vínculo.
Há também `else if`, `while`, `break`, `continue` e `return`.

`match` escolhe um bloco pelo valor. Ele aceita constantes `int`, `string` e
`bool`, várias por caso, e as variantes de `Option` e `Result`.

```mini
fn tipo_de_dia(dia: int) -> string {
    match dia {
        0, 6 { return "descanso" }
        else { return "trabalho" }
    }
}
match parse_int("42") {
    Ok(numero) { print(numero) }
    Err(erro) { print(erro) }
}
```

O nome entre parênteses guarda o valor da variante e só existe no bloco do
caso. Todas as possibilidades devem ser tratadas: as duas variantes, `true` e
`false`, ou um `else` no final. O verificador informa o caso que falta.
`match` continua válido como nome de variável, função e campo.

## Funções e tipos genéricos

```mini
fn identidade[T](valor: T) -> T {
    return valor
}
print(identidade(42))
```

Os tipos genéricos são inferidos pelos argumentos. Parâmetros e retornos
de funções exigem tipos na verificação estática. Estruturas usam `struct`
e têm tipos nominais. Argumentos posicionais precedem os nomeados.

```mini
fn soma(a: int, b: int) -> int {
    return a + b
}
print(soma(b: 2, a: 1))
```

## Coleções e erros

Listas usam `list[T]` e dicionários usam `dict[K, V]`. Use `append`
ou atribuição por índice para alterar coleções. `get` retorna uma
`Option` para chaves ausentes. `freeze` cria uma cópia imutável profunda
de listas e dicionários com valores primitivos. `thaw` cria uma cópia
mutável independente.

```mini
let resultado: Result[int, string] = parse_int("42")
if is_ok(resultado) {
    print(unwrap(resultado))
} else {
    print(unwrap_err(resultado))
}
```

`Option[T]` usa `Some` ou `Nothing`. `Result[T, E]` usa `Ok`
ou `Err`. `try`, `catch` e `finally` tratam erros de execução.
O bloco `finally` também executa em saídas por `return`, `break` e
`continue`.

## Conversões e biblioteca

`to_int`, `to_float` e `to_string` retornam `Result`.
Conversões numéricas rejeitam booleanos e valores não finitos.
`len`, `keys`, `upper`, `lower`, `trim`, `sqrt` e `abs` oferecem
operações básicas. `json_parse` retorna `Result`, enquanto `json_get`,
`json_as_string` e `json_as_int` retornam `Option`.
Veja [automação](automacao.md) para arquivos, processos e integração C.

## Texto para automação

`starts_with(texto, prefixo)` e `ends_with(texto, sufixo)` retornam bool.
`split_text(texto, separador)` retorna `Result[list[string], string]` e
rejeita separadores vazios ou resultados acima do limite de coleção.
`join_text(lista, separador)` retorna string e respeita o limite de tamanho.

```mini
let partes = split_text("um,dois", ",")
if is_ok(partes) {
    print(join_text(unwrap(partes), " / "))
}
```

Essas funções também são suportadas pelo backend C.

## Result e propagação

O operador postfixo `?` extrai o valor de um `Ok` ou retorna o mesmo
`Err` da função atual. A função deve retornar `Result` com o mesmo tipo
de erro. Blocos `finally` são executados durante a propagação.

```mini
fn numero(texto: string) -> Result[int, string] {
    let n = result_context(to_int(texto), "número inválido")?
    return Ok(n + 1)
}
print(numero("41"))
```

`result_context(resultado, mensagem)` acrescenta contexto a erros string.
`error_info(codigo, mensagem)` cria um `dict[string, string]` para uso
como erro estruturado em `Result[T, dict[string, string]]`.

`now_utc` retorna uma data ISO 8601 em UTC. `date_add_days` e
`date_diff_seconds` retornam `Result`. Datas sem fuso são interpretadas
como UTC. `log_info`, `log_warn` e `log_error` escrevem na saída de erro.
