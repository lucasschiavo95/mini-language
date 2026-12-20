# Especificação resumida do Mini 0.8

## Valores e comandos

Os valores básicos são int, float, bool e string. Strings usam aspas duplas e escapes JSON. Comentários começam com #. Comandos terminam em quebra de linha ou ponto e vírgula.

let declara uma variável. A atribuição altera uma variável existente. No modo dinâmico, uma atribuição também pode criar uma variável. Blocos entre chaves criam escopos locais.

    let idade: int = 18
    if idade >= 18 {
        print("Adulto")
    } else {
        print("Menor")
    }

Há operadores +, -, *, /, ==, !=, <, <=, >, >=, and, or e not. A divisão produz float. And e or interrompem a avaliação quando o resultado já é conhecido.

## Coleções

Listas usam [1, 2, 3]. Dicionários usam {"a": 1}. No modo estático, os elementos de uma coleção têm tipos homogêneos. Chaves de dicionário podem ser string, int ou bool. Índices negativos em listas e strings contam a partir do fim.

    let notas: dict[string, int] = {"Ana": 9}
    let nota: Option[int] = get(notas, "Ana")
    print(value_or(nota, 0))

O acesso por índice a uma chave inexistente gera erro. get retorna Nothing quando a chave não existe. Coleções vazias precisam de anotação em declarações estáticas.

## Tipos opcionais e erros

Option[T] representa Some(valor) ou Nothing(). Result[T, E] representa Ok(valor) ou Err(erro). O tipo ausente de cada variante vem da anotação ou do contexto da chamada.

Use is_some e is_ok para consultar variantes. unwrap extrai o valor de Some ou Ok e gera erro se não houver valor. unwrap_err extrai o erro de Err. value_or oferece um valor padrão.

    let r: Result[int, string] = parse_int("42")
    if is_ok(r) {
        print(unwrap(r))
    } else {
        print(unwrap_err(r))
    }

Esses recursos permitem tratar falhas explicitamente. Para erros de execução,
use try, catch e finally conforme os exemplos em GUIA_14.md.

## Funções genéricas

Parâmetros de tipo são declarados entre colchetes. O compilador infere os tipos a partir dos argumentos.

    fn identidade[T](valor: T) -> T {
        return valor
    }

O mesmo T precisa representar tipos compatíveis em todos os argumentos. Operações numéricas em um T genérico não são aceitas sem tipos numéricos concretos. Ainda não há restrições de tipo ou especialização.

## Biblioteca básica

- len, keys e get trabalham com coleções. upper, lower e trim trabalham com texto.
- sqrt e abs trabalham com números. parse_int e parse_float retornam Result com mensagem de erro.
- read_text e write_text acessam arquivos UTF-8 e podem gerar erro. try_read_text retorna Result[string, string].
- json_parse retorna Result[json, string]. json_get, json_as_string e json_as_int retornam Option. json_stringify converte valores compatíveis para texto.
- http_get retorna Result[string, string]. Aceita URLs HTTP ou HTTPS, usa tempo limite de cinco segundos e limita a resposta a 1 MB. A chamada depende da rede disponível.
- assert exige bool e gera erro quando o valor é false.

## Limites

O verificador estático é opcional na interface antiga e padrão em mini.py. Os tipos são nominais para estruturas. Funções e estruturas são declaradas no nível principal. Módulos locais exportam funções. Não há classes ou herança. parallel_map executa funções com cópias do ambiente global. Declarações extern permitem chamadas C com tipos primitivos.

A máquina virtual limita instruções e profundidade de chamadas. O backend C aceita
tipos primitivos, listas, dicionários e estruturas, com inteiros de 64 bits.
O formato .mbc é versionado e contém instruções para a máquina virtual.



## Automação

args() retorna os argumentos do script. env(nome) retorna Option[string]. exit(código) encerra o processo e eprint(texto) escreve na saída de erro.

A biblioteca inclui cwd, join_path, path_name, path_parent, file_exists, file_is_file, glob_files, list_dir, make_dir, copy_file e run_process. Consulte GUIA_AUTOMACAO.md para exemplos e limites.

Use extern fn nome(x: int) -> int from "./biblioteca.dll" as "simbolo" para declarar uma função C. int corresponde a int64_t. A assinatura deve corresponder à ABI da biblioteca.



## Controle e coleções

for item in coleção percorre listas, strings e chaves de dicionários. break e continue funcionam em for e while. append(lista, item) adiciona um elemento. Atribuições por índice alteram listas e dicionários.

Funções e estruturas aceitam argumentos nomeados, como soma(b: 2, a: 1). A biblioteca oferece now_utc, date_add_days, date_diff_seconds e logs com log_info, log_warn e log_error. Consulte GUIA_08.md.

