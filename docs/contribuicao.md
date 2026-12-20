# Contribuição

Consulte a [arquitetura](arquitetura.md) para localizar o código e a
[especificação](especificacao.md) para verificar o contrato da linguagem.
Adicione testes de regressão em `tests/` ao corrigir um defeito. Mudanças
incompatíveis exigem revisão da versão da especificação e, quando aplicável,
do formato de bytecode.

Organize os testes em `frontend/`, `runtime/`, `security/`, `native/`
ou `tooling/`, dentro de `tests/`. Use
`python -m unittest discover` para executar todos os grupos.

Antes de enviar uma alteração, execute os testes descritos em
[ferramentas](ferramentas.md). Para mudanças no backend, compare também a
saída da VM e do C. Para mudanças de permissões, teste casos permitidos
e negados e considere os limites de isolamento documentados em
[segurança](seguranca.md).
