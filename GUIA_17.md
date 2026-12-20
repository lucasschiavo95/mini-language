# Coleta de lixo, builds incrementais e depuração

## Backend nativo

O código C gerado registra raízes de valores vivos em variáveis, parâmetros
e temporários. O coletor marca objetos alcançáveis e recupera os demais
durante pontos de coleta em funções e laços. A análise conservadora pode
reter objetos enquanto referências temporárias permanecerem registradas.
O runtime libera as alocações restantes ao encerrar.

O backend passou a aceitar especialização de funções genéricas, Option,
Result, indexação de strings UTF-8 e impressão de várias coleções e estruturas.
A compatibilidade com a VM continua parcial. Comparações de coleções e
estruturas, alguns formatos de impressão aninhada e recursos de automação
da VM ainda não são suportados pelo backend C.

## Compilação incremental

    python mini.py build exemplo.mini -o exemplo.mbc --incremental

O comando usa o diretório .mini-cache ao lado do arquivo de entrada.
Alterações no código, dependências ou opções geram uma nova chave.
Entradas corrompidas são recompiladas. O compilador ainda lê e resolve os
módulos para descobrir dependências antes de consultar o cache.

## Depuração no VS Code

Abra a pasta vscode no VS Code e pressione F5 para iniciar a extensão em
uma janela de desenvolvimento. Na nova janela, abra um arquivo .mini e
inicie a depuração Mini. Use pontos de interrupção, avançar, entrar, sair
e continuar. O painel de variáveis mostra os valores do escopo.
Configure mini.pythonPath e mini.launcherPath se o Python ou mini.py não
forem encontrados. A avaliação no depurador aceita identificadores simples.

O adaptador também pode ser iniciado diretamente para integração com clientes DAP.

    python mini.py debug-adapter

## Validação

    python -m unittest discover
    python -m tools.run_native_tests

Os testes nativos comparam resultados com a VM e verificam a preservação
de referências e a recuperação de memória inacessível. A execução exige um
compilador C. Os testes foram executados localmente com MSVC no Windows.
