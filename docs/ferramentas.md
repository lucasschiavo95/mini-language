# Ferramentas e validação

## Editor e depuração

Abra a pasta `vscode` no VS Code e pressione F5 para iniciar a extensão
de desenvolvimento. Configure `mini.pythonPath` e `mini.launcherPath`
quando necessário. O LSP oferece conclusão, navegação, referências,
renomeação e diagnósticos de documentos abertos. A renomeação é limitada
pelos símbolos que o servidor consegue resolver.

Diagnósticos de tipos, campos e funções desconhecidos podem sugerir nomes
próximos. A CLI mostra a posição e destaca o trecho quando disponível.

Alterações incrementais usam posições UTF-16. Documentos abertos ainda não
salvos participam dos diagnósticos. Quando a sintaxe está incompleta, a
conclusão pode usar declarações obtidas dos tokens. Depois de um ponto, ela
usa o tipo do que vem antes, como em `notas[0].` ou na variável de um `for`,
e oferece os campos e métodos, ou as variantes de um enum.

    mini debug examples/automacao/lotes.mini --break 6
    mini debug examples/automacao/lotes.mini
    python mini.py debug-adapter

No terminal, use `s` para avançar, `c` para continuar, `vars` para
listar variáveis, `p nome` para consultar e `q` para sair. O depurador
do terminal acompanha a VM principal. O adaptador DAP integra o editor.
Use `b linha` para adicionar um ponto de parada, `d linha` para removê-lo,
`breaks` para listar os pontos e `h` para consultar os comandos.
Use `n` para avançar sem entrar em funções e `out` para sair da função atual.

## Compilação incremental

    python mini.py build examples/linguagem/exemplo.mini -o exemplo.mbc --incremental

Execute o arquivo gerado com `python mini.py run exemplo.mbc`.

O cache `.mini-cache` fica ao lado do arquivo de entrada. Mudanças no
código, dependências ou opções geram outra chave. Entradas corrompidas
são recompiladas. O compilador ainda resolve módulos para descobrir
dependências antes de consultar o cache.

## Testes e desempenho

    python -m unittest discover
    python -m tools.ci_verify
    python -m tools.check_spec
    python -m tools.run_native_tests
    python -m tools.check_conformance
    python -m tools.audit_native_memory
    python -m tools.fuzz --cases 3000 --seed 20261217
    python -m tools.fuzz_semantics --cases 1000 --seed 20261217
    python mini.py bench --repeat 3

Os testes da extensão do VS Code exigem Node.js e são pulados sem ele.
O fuzzing de entrada exercita o parser e o carregador de bytecode sem
executar bytecode corrompido. Os testes semânticos comparam resultados
gerados com e sem otimização. Os benchmarks medem compilação e execução
separadamente. Tempos variam conforme a máquina e a carga.
O verificador de bytecode confere a pilha, os escopos e os iteradores nos
caminhos alcançáveis e rejeita saltos e estados inválidos.

## Integração contínua

O fluxo `.github/workflows/ci.yml` roda em pull requests e em pushes para
`main`. Um push novo cancela a rodada anterior da mesma branch. Ele testa
Windows e Linux com Python 3.10 a 3.13. Valida o wheel em ambiente virtual e publica relatórios JSON.
O fluxo `.github/workflows/macos.yml` testa o macOS com as mesmas versões em
uma máquina Apple Silicon e uma Intel, em pushes para `main` que alteram o código. A espera por
máquinas macOS pode ser longa, por isso ele não bloqueia o merge nem a release.
Verifique o resultado dele e corrija falhas em uma versão PATCH.
Quando o GitHub cancela o teste por falta de máquina, `macos-retry.yml` tenta de
novo, até seis tentativas no total. Uma falha de verdade não é repetida.
O job Linux também constrói e testa o contêiner. O fluxo de segurança
executa verificações agendadas. Docker é necessário para testar o
isolamento do contêiner localmente.
O relatório local fica em `reports/ci/ci-report.json`.

A CI também mede cobertura de linhas e ramificações com coverage.py.
O relatório JSON é publicado como artefato. Para medir localmente, instale
`coverage>=7.10,<8` em um ambiente virtual e execute

    python -m coverage run -m unittest discover
    python -m coverage combine
    python -m coverage report

## Comparação de desempenho

Gere relatórios na mesma máquina, com a mesma versão do Python e o mesmo
número de repetições. Na revisão anterior, execute

    python mini.py bench --repeat 7 --output antes.json

Na revisão atual, execute

    python mini.py bench --repeat 7 --output depois.json
    python -m tools.compare_benchmarks antes.json depois.json

Os resultados variam com a carga do sistema. Repita as medições antes de
concluir que houve ganho ou regressão.

Os testes semânticos geram casos de aritmética, coleções, funções e exceções.
Use `python -m tools.fuzz_semantics --cases 1000 --seed 20261220` para
comparar execução otimizada e sem otimização com uma semente reproduzível.

`python -m tools.fuzz_loops --cases 1000 --seed 20261231` gera programas com laços e funções e
compara o interpretador com a tradução dos trechos que se repetem: a saída, o erro e o número de instruções.

Para cargas maiores da VM, use `python -m tools.bench_vm --repeat 5`.
Esse benchmark descarta uma execução de aquecimento por padrão. Use
`--warmup 2` para ajustar a quantidade. O relatório inclui a mediana e o
percentil 95 do tempo de execução. Compare relatórios com o mesmo aquecimento.
Para localizar custos da VM, execute
`python -m cProfile -s cumulative -m tools.bench_vm --repeat 1 --warmup 0`.
O perfil inclui o custo das importações e da instrumentação.
