# Arquitetura do Mini

## Fluxo

O lexer produz tokens, o parser constrói a árvore sintática e o linker resolve imports. Nele, o que é de um módulo recebe o
nome do módulo na frente, e as constantes dos módulos ficam antes dos comandos do programa.
O checker verifica tipos antes de o compiler gerar bytecode. A VM executa esse bytecode.

## Pacotes

| Diretório | Responsabilidade |
| --- | --- |
| `mini_runtime/frontend` | Tokens, AST, expressões, comandos, linker, compilador e formatador |
| `mini_runtime/semantics` | Tipos e verificação estática |
| `mini_runtime/bytecode` | Formato, verificação, otimização e cache de bytecode |
| `mini_runtime/runtime` | VM, operadores, coleções, tarefas e funções embutidas |
| `mini_runtime/runtime/files` | Acesso restrito a arquivos e gravação atômica |
| `mini_runtime/runtime/policy` | Permissões de arquivos, processos, rede e ambiente |
| `mini_runtime/runtime/processes` | Execução e encerramento de processos |
| `mini_runtime/runtime/stdlib` | Funções da biblioteca padrão |
| `mini_runtime/native` | Backend C |
| `mini_runtime/packages` | Projetos, pacotes, registro e assinaturas |
| `mini_runtime/editor` | Servidor LSP, adaptador DAP e depurador |
| `mini_runtime/tooling` | Execução de programas, REPL e medições |
| `sandbox` | Imagem Docker, política e exemplos do contêiner |
| `tools` | Verificações de CI, fuzzing, comparações e publicação |
| `tests` | Testes automatizados |
| `vscode` | Extensão do VS Code |

O backend C coordena a geração em `native/generator.py`, que oferece `emit_c`
e `build`. Expressões, comandos e conversões de tipos ficam em
`expressions.py`, `functions.py`, `statements.py` e `types.py`. O compilador C é chamado em
`build.py`.

As funções embutidas aceitas em C ficam na tabela de `native/builtins.py`.

O runtime C é montado em `native/runtime.py` a partir dos fragmentos
`runtime_*.py`. O servidor LSP e o adaptador DAP trocam mensagens com
`framing.py`. O adaptador delega o protocolo a `dap_protocol.py` e as
requisições a `dap_requests.py`.

O parser usa `ast_nodes.py` para representar a árvore. `cursor.py` lê os tokens, `expressions.py` e
`declarations.py` têm a gramática das expressões e das declarações, e `parser.py`, a dos comandos.
`hints.py` tem as dicas para quem escreve algo de outra linguagem.
Os nós que declaram nomes guardam os tokens deles, que o editor usa para localizar e renomear.
Parser, verificador, compilador e backend C têm um método por tipo de nó,
escolhido por `NodeVisitor`. Para acrescentar um nó, crie o método em cada etapa.
`parser.py` escreve `if let` e `while let` como um `match` de dois casos, e `modules.py` troca cada nome dado com `type`
pelo tipo dele, então as etapas seguintes não os conhecem.
`lowering.py` traduz `match`, `+=` e `$"..."` para nós mais simples, e a VM e o
backend C usam a mesma tradução. As regras dos casos de `match` ficam em `matching.py`,
onde `Cases` decide pelo tipo o que cada nome é, e em `coverage.py`, que encontra o que falta e recusa o caso que nunca
seria escolhido. `Coverage` trata os casos como linhas de uma tabela com uma coluna para cada valor de dentro. O
verificador chama `Cases` com os tipos e, no modo dinâmico, o compilador a chama com o que as declarações informam.
Um `if` ou `match` usado como valor é o mesmo nó do comando. `block_values.py` confere os blocos e troca a última
expressão de cada um por `BlockValue`, que deixa o valor na pilha da VM ou o guarda em uma variável em C.
`closures.py` decide se um nome é variável ou função e encontra as variáveis que cada função anônima guarda.
O linker e o compilador a chamam antes de qualquer outra etapa.
Um método é uma função de nome `Tipo.metodo`, que o parser coloca logo depois da estrutura ou do enum. O verificador
escreve em cada chamada o método que ela usa, e a partir daí ela é uma chamada comum na VM e em C. No modo dinâmico, sem
verificador, o compilador emite `METHOD` e `CALL_METHOD`, que escolhem o método em execução. As regras comuns ficam em
`methods.py`.
Um tipo genérico é o texto `Nome[int]`. `checker_types.py` troca os parâmetros pelos argumentos nos campos e nas variantes.
Quando só o contexto informa o tipo de uma expressão, o verificador o escreve no nó, em `full_type`, para o backend C.
Na VM, um valor guarda em `Record.bindings` os tipos que seus campos mostram, com `?` para os que ainda não aparecem. Em C, há
uma única estrutura para cada declaração, e seus campos são `MiniValue`.
`defaults.py` completa as chamadas e os valores de estruturas com os valores padrão antes da verificação e da compilação.
Antes disso, põe nos valores padrão o valor das constantes que eles usam, para que uma variável local não as esconda.

Os tipos e a compatibilidade entre eles ficam em `semantics/type_algebra.py`.
Nomes, assinaturas e regras das funções embutidas ficam em
`builtin_catalog.py` e `builtin_signatures.py`. A execução fica em
`runtime/builtin_runtime.py` e `runtime/stdlib`. Uma função embutida nova
precisa de uma entrada em cada tabela.

A VM delega instruções de coleções a `collections_ops.py` e operadores a `operations.py`.
Em `collections_ops.py`, `COLLECTION_OPS` associa cada instrução à sua função.
Escopos ficam em `environment.py`, a validação de mutações em `mutations.py`
e os erros com posição e pilha de chamadas em `errors.py`.
O texto de um valor, em `print`, nos erros e no depurador, vem de `display.py`, e a comparação, de `equality.py`. Os dois
percorrem o valor com uma lista do que falta, sem recursão, para que uma estrutura encadeada não tenha limite de tamanho.
`depth.py` diz quantas chamadas podem ficar abertas, e `lazy.py` só carrega um módulo do Python quando um programa o usa.

O verificador recusa tipos incompletos e parâmetros sem tipo, então um programa aprovado por ele não precisa de outra
conferência em execução. `Code.typed` guarda essa aprovação, e a VM usa `TypedEnvironment`, que não percorre os elementos de
uma coleção. Sem ela, no modo dinâmico, `Environment` e `mutations.py` conferem cada valor e cada mudança. As tarefas seguem o
programa que as criou. Um arquivo `.mbc` só é aceito como aprovado a partir de `TRUSTED_VERSION`, em `bytecode/format.py`.
Um ciclo entre coleções é recusado nos dois casos.

O verificador em `semantics/checker.py` coordena os módulos
`checker_expressions.py`, `checker_calls.py`, `checker_functions.py`,
`checker_statements.py` e `checker_declarations.py`. Escopos estáticos e sugestões ficam em
`checker_scope.py`. A VM delega chamadas a `runtime/vm_calls.py`.

O interpretador, a classe `Machine` em `runtime/vm.py`, define o que cada instrução faz. Um laço ou uma função que se repete `HOT` vezes em um
programa aprovado pelo verificador é traduzido por `runtime/translator.py` para uma função Python, que roda no lugar dele.
`translated_operations.py` tem a tradução de cada operação, com o caso comum escrito no lugar e o resto em uma chamada às
mesmas funções do interpretador. `hot_code.py` conta as repetições e guarda as traduções, uma para cada combinação de tipos.
A tradução cobra as mesmas instruções e para no mesmo erro. As partes de um `try` entram nela depois do fim do código, e
`break`, `continue` e `return` viram saídas diretas. Um `finally` que sai antes do fim e o que ela não conhece continuam no
interpretador, assim como o depurador e o modo dinâmico. O código gerado não contém nenhum texto do programa: nomes e
constantes chegam a ele como valores. Para uma instrução nova, comece pelo interpretador e só depois a acrescente à tradução,
que até lá recusa o código que a usa.

A classe `Policy` em `runtime/policy/capabilities.py` reúne permissões de arquivos,
processos e rede nos módulos `files.py`, `access.py` e `network.py`.
A leitura da configuração fica em `config.py`.

Com uma política ativa, `secure.py`, `directories.py` e `atomic.py`, em
`runtime/files`, abrem cada componente do caminho sem seguir links. No
Windows, isso fica em `windows.py` e `windows_directories.py`.
Manifestos, pacotes e cache são gravados por `replace_file`, de
`atomic.py`, que nunca expõe um arquivo incompleto.

Os argumentos mutáveis de `parallel_map` são copiados para cada tarefa.
Efeitos externos continuam compartilhados com o sistema operacional.

## Comandos

`mini.py` inicia a CLI a partir do código e equivale ao comando instalado
`mini` e a `python -m mini_runtime`. `main.py` mantém a interface por opções,
usada pelo modo dinâmico. As ferramentas de desenvolvimento
são executadas com `python -m tools.NOME`.

## Verificação e editor

`bytecode/verifier.py` verifica o estado da pilha, dos escopos e dos
iteradores nos caminhos alcançáveis ao carregar bytecode. A verificação estrutural
não substitui as políticas de execução ou o isolamento do sistema operacional.

`editor/symbols.py` resolve símbolos por escopo para o servidor LSP, com os tipos que o próprio arquivo informa
(`local_types.py`).
`tooling/runner.py` prepara e executa programas para `mini` e `main.py`, que leem as opções.
`tooling/testing.py` encontra e executa os testes de `mini test`. Fora dele, do `mini check` e do editor, o `Linker` descarta os blocos `test`.
`packages/project.py` cuida de projetos e pacotes e `frontend/formatter.py`
formata o código fonte.
A extensão do VS Code registra os recursos do editor em `vscode/extension.js`
e conversa com o servidor LSP em `vscode/client.js`.
`frontend/diagnostics.py` reúne a localização e a apresentação dos erros.
As funções da biblioteca padrão ficam em `runtime/stdlib`, separadas por função.

## Instalação e verificação

    python install.py
    python -m unittest discover
    python -m tools.ci_verify

O instalador cria `.venv` por padrão. Use `--venv CAMINHO` para escolher outro diretório
ou `--user` para instalar no ambiente de usuário do Python.
