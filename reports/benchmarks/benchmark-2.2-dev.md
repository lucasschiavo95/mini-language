# Medição local de desenvolvimento

Comparação da revisão `eeef0ec` com as alterações de desenvolvimento.
Windows 10, Python 3.11.6, sete repetições por carga. Valores medianos de
execução em milissegundos.

| Carga | Antes | Depois |
| --- | ---: | ---: |
| Aritmética | 24,228 | 22,447 |
| Atualizações por índice | 42,393 | 41,499 |
| Inclusões escalares | 36,234 | 33,776 |
| Funções | 31,003 | 24,916 |
| Arquivos | 13,766 | 21,201 |
| Processos | 82,350 | 140,152 |

A medição foi feita uma vez por revisão. Processos, arquivos e compilação
foram sensíveis à carga do sistema e à inicialização. A proteção adicional
de arquivos também pode aumentar o custo de acesso. Repita em condições
controladas antes de atribuir as diferenças às mudanças.
