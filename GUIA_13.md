# Verificação de bytecode e editor

Ao carregar bytecode, o Mini verifica os caminhos alcançáveis, incluindo a
altura da pilha, os escopos e os iteradores. Saltos inválidos, estados
incompatíveis e retornos inválidos são rejeitados. Isso não torna bytecode de
origem desconhecida seguro para executar sem isolamento.

O servidor de linguagem resolve variáveis, parâmetros e funções por escopo.
Conclusão, navegação, referências e renomeação trabalham com os símbolos do
documento. A renomeação de estruturas e de funções referenciadas por nome em
operações dinâmicas é recusada. A renomeação entre arquivos ainda não é suportada.
Se o documento estiver incompleto, a conclusão usa uma lista de declarações
obtida dos tokens.

Os erros exibem a localização no código quando disponível. No terminal, o
diagnóstico pode mostrar um trecho sublinhado. No editor, erros de módulos
importados incluem uma localização relacionada.

Para validar a instalação, execute

    python -m unittest discover
    python ci_verify.py
