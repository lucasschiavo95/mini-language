# Backend nativo e otimizações

O backend C executa try, catch e finally com propagação de erros e execução
de finally nas saídas por return, break e continue. O código usa setjmp e
longjmp. As variáveis automáticas que atravessam esses pontos são voláteis.

O runtime nativo usa coleta de lixo por marcação e varredura. O coletor
percorre raízes registradas pelo código gerado e libera alocações inacessíveis
quando o limite de memória é atingido. As alocações restantes são liberadas
ao encerrar o processo. Consulte GUIA_17.md para detalhes e limites.

Com --optimize, o compilador simplifica a AST e o bytecode. A etapa de
bytecode remove operações sem efeito e combina constantes, realocando saltos.
Erros de operações constantes permanecem para a execução.

Mutações de coleções verificam a estrutura inserida e as restrições dos
aliases da coleção alterada. Valores complexos ainda exigem percorrer a
estrutura inserida e procurar aliases nos escopos ativos.

Para comparar a VM com executáveis nativos

    python -m tools.run_native_tests
    python -m unittest discover
    python -m tools.profile_performance --case nested --size 1000 --repeat 3

O primeiro comando procura um compilador disponível e também tenta localizar
o MSVC instalado no Windows. A matriz de CI executa os testes nativos em
Windows, Linux e macOS.

O backend ainda cobre um subconjunto das funções da VM. Comparações de
coleções e estruturas ainda são rejeitadas. A impressão de alguns valores
compostos em contextos aninhados também é limitada.
Políticas de execução da VM não se aplicam aos executáveis nativos.
