# Mini 1.1 — qualidade e execução

## Limites configuráveis

Os limites são opções globais da CLI e aparecem antes do comando.

    mini --max-steps 1000000 --max-depth 100 run exemplo.mini
    mini --max-tasks 4 --workers 2 --max-range 10000 run exemplo.mini
    python main.py --max-steps 500000 -f exemplo.mini

Por padrão, a VM permite 100.000 instruções, 200 chamadas aninhadas, 32 tarefas simultâneas, 8 workers por parallel_map e 100.000 elementos em range. Use --max-steps 0 para desativar o limite de instruções. O orçamento de instruções é compartilhado entre a execução principal e suas tarefas. No REPL, ele vale para a sessão inteira.

A execução encerra solicitando o cancelamento das tarefas pendentes e aguardando até dois segundos. A VM verifica o cancelamento entre instruções. Chamadas bloqueantes de I/O, processos e código nativo podem continuar até retornar. O encerramento cooperativo não desfaz efeitos externos. Execute programas não confiáveis em um ambiente isolado com limites de sistema operacional. Os limites da VM não controlam memória, acesso a arquivos, rede ou código C.

Coleções com anotações explícitas são verificadas após mutações, inclusive por aliases em chamadas ativas e dentro de campos de estruturas. Uma mutação inválida é revertida. Coleções cíclicas são rejeitadas.

## Testes e fuzzing

    python -m unittest -v
    python fuzz.py --cases 3000 --seed 20261217

Os testes gerativos comparam expressões aritméticas com resultados calculados independentemente, com e sem otimização. O fuzzing determinístico exercita o parser e o carregador de bytecode com entradas variadas. Ele não executa bytecode corrompido. Uma semente permite reproduzir a sequência.

## Benchmarks

    mini bench --repeat 3
    mini bench --repeat 5 --output resultados.json
    python bench.py --repeat 3

Os workloads verificam seus resultados e medem separadamente compilação e execução. O relatório registra a plataforma, a versão do Python e a mediana em milissegundos. Inclui laços, funções, coleções, parallel_map, arquivos e processos. O arquivo benchmark-windows.json registra uma execução local de referência. Tempos variam conforme hardware, carga e sistema.

## Plataformas

A matriz de CI cobre Windows, Linux e macOS com Python 3.10, 3.12 e 3.13. A validação local desta entrega foi feita no Windows com Python 3.11.6. A execução da matriz depende do serviço de CI. Recursos de FFI e compilação nativa dependem das bibliotecas e ferramentas disponíveis no sistema.

