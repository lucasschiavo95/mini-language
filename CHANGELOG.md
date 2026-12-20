# Alterações do Mini

## 2.1.0

- Funções de texto `starts_with`, `ends_with`, `split_text` e `join_text`
  na VM.
- Sugestões para tipos, campos e funções desconhecidos.
- Testes adicionais de bytecode inválido, permissões e compatibilidade.
- Política de versões e fluxo de release por tag com wheel, arquivo fonte
  e somas SHA-256.
- Teste com bytecode real do Mini 1.2.0, integração de relatório e cobertura na CI.
- `starts_with` e `ends_with` também funcionam no backend C.
- Cobertura de subprocessos, testes de sessões das ferramentas e exemplo
  de inventário com permissões limitadas.
- Licença MIT incluída nas distribuições.

Os novos nomes de funções são reservados. Revise scripts que já declarem
funções com esses nomes antes de atualizar.

## 2.0.0

- Tipagem estática por padrão na CLI e regras numéricas de 64 bits.
- Políticas de capacidades para acesso ao sistema e limites da VM.
- Backend C parcial, ferramentas de edição e distribuição Python.
