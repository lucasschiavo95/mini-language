# Cargas maiores da VM

Windows, Python 3.11.6, cinco repetições. Comparação local com a revisão
`a373143`. Tempos medianos de execução em milissegundos.

| Carga | Antes | Depois |
| --- | ---: | ---: |
| Aritmética, 10.000 iterações | 228,272 | 209,711 |
| Funções, 3.000 chamadas | 138,225 | 134,909 |
| Coleções, 3.000 inclusões | 72,638 | 62,367 |

A decodificação de instruções evita a criação de uma lista de argumentos a
cada passo. A carga da máquina influencia os resultados. Repita a medição
antes de concluir que um ganho é consistente.
