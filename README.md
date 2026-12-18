# Mini 1.0 — automação e scripts

Mini é uma linguagem com compilador, verificação de tipos e máquina virtual. A versão atual inclui recursos para scripts de arquivos, processos e integração com bibliotecas C.

Requer Python 3.10 ou superior para executar a máquina virtual. Consulte DISTRIBUICAO.md para instalar o comando global mini.

## Começar

Na pasta do projeto, execute

    python mini.py run automacao/paralelo.mini
    python mini.py run automacao/backup.mini -- pasta_origem pasta_destino
    python mini.py check automacao/backup.mini
    python mini.py repl

No Windows, .\mini.cmd também inicia a ferramenta.

Leia GUIA_AUTOMACAO.md para arquivos e processos, GUIA_08.md para controle de fluxo e GUIA_10.md para tarefas e depuração. ESPECIFICACAO.md descreve a linguagem.

## Ferramentas

    python mini.py build automacao/paralelo.mini -o paralelo.mbc
    python main.py -f paralelo.mbc
    python mini.py fmt automacao/paralelo.mini --check
    python mini.py check automacao/backup.mini
    python mini.py init meu_projeto
    python mini.py pkg add matematica.mini

O comando pkg add instala um módulo local no projeto atual. O registro opcional permite publicar e instalar módulos por versão. Consulte o guia de automação.

## Recursos

- Tipagem estática por padrão em mini.py, com funções genéricas, Option e Result.
- Strings, listas, dicionários, estruturas, módulos e controle de fluxo.
- Argumentos, variáveis de ambiente, caminhos, arquivos e processos.
- JSON, HTTP e funções de texto e matemática.
- parallel_map, spawn, join_task e cancel_task para concorrência.
- Declarações extern para chamadas a funções C com tipos primitivos.
- Registro de módulos locais ou por servidor e extensão de desenvolvimento para VS Code.

## Código nativo

O backend C gera código para int, float, bool e string, com funções e controle de fluxo.

    python main.py -f nativo.mini --emit-c nativo.c
    python main.py -f nativo.mini --native programa.exe

A segunda opção exige um compilador C no PATH. Listas, estruturas, funções externas e operações de automação ainda usam a máquina virtual.

## Editor e testes

A pasta vscode contém a extensão de desenvolvimento para VS Code. Abra a pasta no editor e pressione F5. Configure mini.pythonPath e mini.launcherPath se necessário.

    python -m unittest -v










## Distribuição e compatibilidade

Consulte DISTRIBUICAO.md e COMPATIBILIDADE.md. O wheel em dist instala o comando mini em Windows, Linux e macOS. A configuração de CI inclui os três sistemas.

## Qualidade e limites na versão 1.1

Consulte [GUIA_11.md](GUIA_11.md) para limites de execução, testes gerativos, fuzzing e benchmarks.

    mini --max-steps 1000000 run exemplo.mini
    mini bench --repeat 3
    python fuzz.py --cases 3000



## Mini 1.2

Consulte [GUIA_12.md](GUIA_12.md) para políticas de execução, dependências transitivas, lockfile e diagnósticos.

    mini --policy politica.json run tarefa.mini
    mini pkg verify

## Validação e isolamento

Consulte [VALIDACAO_ISOLAMENTO.md](VALIDACAO_ISOLAMENTO.md) para executar a matriz de CI e o contêiner Linux restrito.
