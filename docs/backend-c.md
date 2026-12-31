# Backend C

O backend C suporta um subconjunto da VM. A geração exige `--unsafe`
e o executável resultante não aplica políticas nem limites da VM.
Use um compilador C instalado para gerar um executável.

    mini --unsafe build examples/nativo/nativo.mini --emit-c programa.c
    mini --unsafe build examples/nativo/nativo.mini --native programa.exe

## Recursos e limites

O backend aceita valores escalares, strings UTF-8, listas tipadas,
dicionários, conjuntos, tuplas, estruturas e enums, inclusive genéricos, funções genéricas especializadas, Option, Result,
argumentos nomeados, funções como valores e parte das funções externas primitivas.
Comparações de coleções e estruturas tipadas e as funções de texto
`starts_with`, `ends_with`, `split_text`, `join_text`, `replace` e `trim` são suportadas,
assim como `sort`, `slice`, `insert`, `remove`, `reverse`, `find`, `values`, `min`, `max`, `copy`,
`set`, `add`, `union`, `intersection`, `difference`, `zip`,
`round`, `floor`, `ceil`, `as_float`, `pow`, `map`, `filter`, `sort_by`, `any`, `all`,
`reduce`, `sum`, `parse_int`, `parse_float`, `read_line` e `fail`. Em C, `read_line` recusa uma linha com o caractere nulo.
`random_int`, `random_float`, `random_item`, `shuffle` e `random_seed` dão os mesmos valores que a VM para a
mesma semente. As funções `regex_...` dão os mesmos resultados e erros da VM,
em um tempo que cresce com o tamanho do texto e nunca de forma exponencial. As letras e os dígitos que `\w` aceita são os
da versão do Python que gerou o código C, como as letras que `upper` e `lower` trocam.
`read_text`, `try_read_text`, `write_text`, `file_exists` e `file_is_file` dão os mesmos resultados e erros da VM com `--unsafe`:
o executável lê e grava qualquer arquivo que o usuário que o executa puder acessar. Em C, um arquivo com o caractere nulo dá erro
ao ser lido, e o tamanho do arquivo só é limitado pela memória.
`args`, `exit`, `eprint`, `parse_options`, `has_flag` e `options_help` também são suportadas. O executável recebe os argumentos
sem o `--` que o comando `mini run` usa, como em `./relatorio vendas.csv saida.txt`, e recusa um argumento que não esteja em UTF-8.
`list_dir`, `make_dir`, `copy_file`, `move_file`, `delete_file`, `glob_files`, `join_path`, `path_name`, `path_parent`, `write_text_atomic` e `cwd` também dão
os resultados da VM com `--unsafe`. Em C, `list_dir` e `glob_files` recusam um nome de arquivo que não esteja em UTF-8, e
`copy_file` copia o conteúdo, as datas e as permissões, mas não os atributos estendidos do Linux.
`json_parse`, `json_stringify`, `to_json`, `from_json`, `json_get`, `json_keys` e as funções `json_as_...` dão os resultados e os erros da VM. Em C, `json_parse`
retorna `Err` para um texto com `\u0000`.
`now_utc`, `date_add_days`, `date_diff_seconds`, `log_info`, `log_warn`, `log_error` e `env` também são suportadas.
`run_process` dá os resultados e os erros da VM, com os limites de 30 segundos e de 1 MB para cada saída. Em C, retorna `Err`
quando a saída tem um caractere nulo.
Uma função genérica que compara valores é recusada quando recebe funções. Também é recusada a que chama a si mesma
com tipos cada vez maiores, como `f([x])` dentro de `f[T](x: T)`.
O operador `?`, `result_context` e `error_info` também são suportados. Rede (`http_get`) e
tarefas (`spawn`, `join_task`, `cancel_task` e `parallel_map`) ainda exigem a VM.
O backend C também suporta `parse_csv`, `format_csv`, `path_stem`,
`path_suffix` e `path_is_absolute`. Caminhos seguem o sistema operacional
do executável.
As conversões `to_string`, `to_int` e `to_float` aceitam os quatro tipos
primitivos. Conversões inválidas retornam `Err`. Para `to_int` e `to_float`,
`bool` produz `Err`. Strings numéricas seguem a gramática decimal da VM.
Alguns formatos de impressão de valores compostos também são limitados, como o
de valores `Frozen` dentro de coleções.
O compilador rejeita operações sem suporte.

## Memória e otimização

O runtime usa coleta de lixo por marcação e varredura. O código gerado
registra raízes em variáveis, parâmetros e temporários. A análise
conservadora pode reter objetos enquanto referências temporárias estiverem
registradas. As alocações restantes são liberadas ao encerrar.
Os erros têm os textos e as posições da VM, também em `catch`. O programa em C
não mostra a sequência de chamadas nem o trecho do código, e indica um módulo só
pelo nome do arquivo.
Exceções usam `setjmp` e `longjmp`, e só nas funções com `try` os números ficam em variáveis voláteis.
O executável é gerado com `-O2` (`/O2` no Visual Studio). Ao compilar por conta própria o arquivo de `--emit-c`, use também
`-fno-strict-aliasing` no gcc e no clang.

Uma recursão sem fim para o programa com `Limite de chamadas atingido`, como na VM, antes de esgotar a pilha do sistema. O
limite depende do tamanho da pilha, de 8 MB no executável do Windows e do que o sistema der nos outros. Mostrar ou comparar
uma estrutura com dezenas de milhares de níveis, um dentro do outro, também pode atingi-lo.

Com `--optimize`, o compilador simplifica a AST e o bytecode, combina
constantes e remove código inalcançável. Erros em operações constantes
permanecem para a execução.

## Verificação

    python -m tools.run_native_tests
    python -m tools.check_conformance
    python -m tools.audit_native_memory

A auditoria exige um compilador com sanitizador de memória. No Linux,
também solicita verificação de comportamento indefinido e vazamentos.
