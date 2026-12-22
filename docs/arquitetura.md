# Arquitetura do Mini

## Fluxo

O lexer produz tokens, o parser constrói a árvore sintática e o linker resolve imports.
O checker verifica tipos antes de o compiler gerar bytecode. A VM executa esse bytecode.

## Pacotes

| Diretório | Responsabilidade |
| --- | --- |
| `mini_runtime/frontend` | Tokens, AST, expressões, comandos, linker e compilador |
| `mini_runtime/semantics` | Tipos e verificação estática |
| `mini_runtime/runtime` | VM, operadores, coleções, tarefas, funções embutidas e permissões |
| `mini_runtime/tooling` | Bytecode, depurador, LSP, registro e backend C |
| `tools` | Verificação de CI, publicação e ferramentas de desenvolvimento |
| `tests` | Testes automatizados |

O backend C coordena a geração em `tooling/native.py`. Expressões, comandos
e conversões de tipos ficam em `native_expr.py`, `native_statements.py` e
`native_types.py`. O runtime está em `native_runtime.py` e a invocação
do compilador em `native_build.py`. A interface `emit_c` e `build`
permanece disponível em `tooling/native.py`.

As funções embutidas aceitas em C ficam na tabela de `native_builtins.py`.

O runtime C é montado em `native_runtime.py` a partir dos fragmentos
`native_runtime_*.py`. O servidor LSP e o adaptador DAP trocam mensagens com
`framing.py`. O adaptador delega o protocolo a `dap_protocol.py` e as
requisições a `dap_requests.py`.

O parser usa `ast_nodes.py` para representar a árvore e `expressions.py` para a gramática de expressões.
Parser, verificador, compilador e backend C têm um método por tipo de nó,
escolhido por `NodeVisitor`. Para acrescentar um nó, crie o método em cada etapa.

Os tipos e a compatibilidade entre eles ficam em `semantics/type_algebra.py`.
Nomes, assinaturas e regras das funções embutidas ficam em
`builtin_catalog.py` e `builtin_signatures.py`. A execução fica em
`runtime/builtin_runtime.py` e `runtime/stdlib`. Uma função embutida nova
precisa de uma entrada em cada tabela.

A VM delega instruções de coleções a `collections_ops.py` e operadores a `operations.py`.
Em `collections_ops.py`, `COLLECTION_OPS` associa cada instrução à sua função.
Escopos e validação de mutações ficam em `runtime_values.py`.

O verificador em `semantics/checker.py` coordena os módulos
`checker_expressions.py`, `checker_statements.py` e
`checker_declarations.py`. Escopos estáticos e sugestões ficam em
`checker_scope.py`. A VM delega chamadas a `runtime/vm_calls.py`.

A classe `Policy` em `runtime/policy.py` reúne permissões de arquivos,
processos e rede nos módulos `policy_files.py`, `policy_access.py` e
`policy_network.py`. A leitura da configuração fica em `policy_config.py`.

Com uma política ativa, `secure_files.py`, `scoped_directories.py` e
`atomic_files.py` abrem cada componente do caminho sem seguir links. No
Windows, isso fica em `windows_files.py` e `windows_directories.py`.
Manifestos, pacotes e cache são gravados por `replace_file`, de
`atomic_files.py`, que nunca expõe um arquivo incompleto.

Os argumentos mutáveis de `parallel_map` são copiados para cada tarefa.
Efeitos externos continuam compartilhados com o sistema operacional.

## Compatibilidade

Os pequenos módulos na raiz, como `compiler.py`, `parser.py`, `vm.py`,
`typesystem.py` e `bytecode.py`, encaminham imports antigos aos pacotes
atuais. Novos módulos devem importar diretamente de `mini_runtime`.
Os lançadores da raiz preservam comandos como `python mini.py` e
`python ci_verify.py`.

O comando instalado `mini` usa `mini_runtime.entry`.

## Verificação e editor

`tooling/bytecode_verifier.py` verifica o estado da pilha, dos escopos e dos
iteradores nos caminhos alcançáveis ao carregar bytecode. A verificação estrutural
não substitui as políticas de execução ou o isolamento do sistema operacional.

`tooling/symbols.py` resolve símbolos por escopo para o servidor LSP.
`tooling/runner.py` prepara e executa programas para `mini` e `main.py`.
`tooling/packages.py` cuida de projetos e pacotes e `frontend/formatter.py`
formata o código fonte.
A extensão do VS Code registra os recursos do editor em `vscode/extension.js`
e conversa com o servidor LSP em `vscode/client.js`.
`frontend/diagnostics.py` reúne a localização e a apresentação dos erros.
As funções da biblioteca padrão ficam em `runtime/stdlib`, separadas por função.

## Instalação e verificação

    python install.py
    python -m unittest discover
    python ci_verify.py

O instalador cria `.venv` por padrão. Use `--venv CAMINHO` para escolher outro diretório
ou `--user` para instalar no ambiente de usuário do Python.
