# Contribuição

Consulte a [arquitetura](arquitetura.md) para localizar o código e a
[especificação](especificacao.md) para verificar o contrato da linguagem.
Adicione testes de regressão em `tests/` ao corrigir um defeito. Mudanças
incompatíveis exigem revisão da versão da especificação e, quando aplicável,
do formato de bytecode.

Os diretórios de `tests/` seguem os pacotes de `mini_runtime`. Testes de
permissões e isolamento ficam em `security/` e programas completos em
`integration/`. Auxiliares comuns, como `output` e `run_typed`, ficam em
`tests/support.py`. Use `python -m unittest discover` para executar todos.

Antes de enviar uma alteração, execute os testes descritos em
[ferramentas](ferramentas.md). Para mudanças no backend, compare também a
saída da VM e do C. Para mudanças de permissões, teste casos permitidos
e negados e considere os limites de isolamento documentados em
[segurança](seguranca.md).
