# Backend C

O backend C suporta um subconjunto da VM. A geração exige `--unsafe`
e o executável resultante não aplica políticas nem limites da VM.
Use um compilador C instalado para gerar um executável.

    python main.py --unsafe -f examples/nativo/nativo.mini --emit-c programa.c
    python main.py --unsafe -f examples/nativo/nativo.mini --native programa.exe

## Recursos e limites

O backend aceita valores escalares, strings UTF-8, listas tipadas,
dicionários, estruturas, funções genéricas especializadas, Option, Result,
argumentos nomeados e parte das funções externas primitivas.
Comparações de coleções e estruturas tipadas e as funções de texto
`starts_with`, `ends_with`, `split_text`, `join_text` e `trim` são suportadas. Parte da
automação da VM ainda exige a VM, assim como concorrência e algumas
operações de biblioteca.
As conversões `to_string` aceitam `int`, `bool` e `string`. `to_int` aceita
`int` e `bool`, e `to_float` aceita `int`, `float` e `bool`. Para as duas
últimas, `bool` produz `Err`, como na VM. Outras combinações são rejeitadas
na compilação nativa.
Alguns formatos de impressão de valores compostos também são limitados.
O compilador rejeita operações sem suporte.

## Memória e otimização

O runtime usa coleta de lixo por marcação e varredura. O código gerado
registra raízes em variáveis, parâmetros e temporários. A análise
conservadora pode reter objetos enquanto referências temporárias estiverem
registradas. As alocações restantes são liberadas ao encerrar.
Exceções usam `setjmp` e `longjmp` com variáveis automáticas voláteis
quando necessário.

Com `--optimize`, o compilador simplifica a AST e o bytecode, combina
constantes e remove código inalcançável. Erros em operações constantes
permanecem para a execução.

## Verificação

    python -m tools.run_native_tests
    python -m tools.check_conformance
    python -m tools.audit_native_memory

A auditoria exige um compilador com sanitizador de memória. No Linux,
também solicita verificação de comportamento indefinido e vazamentos.
