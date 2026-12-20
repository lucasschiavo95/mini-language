# Medição local de acesso restrito

Windows, Python 3.11.6, sete repetições por carga. Comparação com a revisão
`c9000f9`. Tempos medianos de execução em milissegundos.

| Carga | Antes | Depois |
| --- | ---: | ---: |
| Arquivos | 13,938 | 17,344 |
| Processos | 70,014 | 69,264 |

A abertura de arquivos inclui verificações adicionais. A implementação evita
resolver o mesmo caminho duas vezes e reutiliza a inicialização da API Windows.
A busca de comandos absolutos autorizados também foi simplificada. Os tempos
dependem da inicialização do sistema e da carga da máquina. Esta medição
isolada não estabelece um ganho consistente.
