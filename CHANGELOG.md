# Alterações do Mini

## Não lançado

Correções

- `spawn` e `parallel_map` funcionam dentro de módulos importados.
- `mini test` não esconde falhas de arquivos executados depois de `exit(0)`.
- Recursão profunda, índices fora do intervalo, URLs malformadas e argumentos
  de tipo errado geram erros do Mini com posição, sem expor exceções do Python.
- Mensagens e pilhas de chamadas mostram o nome original das funções de módulos.
- `glob_files` com política retorna uma lista vazia quando o diretório não existe.
- Cada entrada do REPL recebe seu próprio limite de instruções.
- `join_text([], separador)` é aceito pela verificação de tipos.
- Um valor de tipo errado em `let` com anotação não gera erros de variável não declarada.
- `print` escreve o código de caracteres que a saída não representa, como emoji
  no Windows com a saída redirecionada, em vez de falhar.
- O registro de pacotes grava cada versão de uma vez, sem expor pacotes incompletos.
- O editor calcula posições corretas em arquivos com separadores de linha Unicode.

Melhorias

- `mini run` executa arquivos `.mbc`.
- Alterações em listas e dicionários deixam de percorrer a coleção inteira nos
  casos comuns, o que acelera laços que montam coleções grandes.
- Dicionários do backend C usam índice por hash e o coletor de lixo acompanha a
  quantidade de objetos.
- Reduz o custo de chamadas, laços e tarefas paralelas na VM.

## 2.3.0

- Adiciona escrita atômica, CSV, opções de scripts e consultas de caminhos.
- Permite propagar erros de `Result` com `?` e adicionar contexto.
- Exibe múltiplos erros de tipos quando a análise pode continuar.
- Amplia o backend C e grava bytecode na versão 4.
- Reduz a sincronização da contagem de instruções até o início de tarefas paralelas.
- Amplia a recuperação de diagnósticos em declarações e a cobertura de segurança de arquivos.
- Adiciona CSV e consultas de caminhos ao backend C, testes diferenciais e medição de memória.
- Reconhece só letras de A a Z como unidade em consultas de caminhos no Windows, em qualquer versão do Python.

## 2.2.0

- Amplia o backend C com operações de texto, incluindo divisão e junção.
- Reforça o acesso a arquivos e diretórios sob políticas de permissão e o
  encerramento de processos filhos no Windows e em sistemas POSIX.
- Separa responsabilidades do verificador, da VM e das políticas e amplia
  testes de segurança, geração de casos e benchmarks.
- Publica automaticamente versões ainda sem tag após a CI de `main` aprovar
  o mesmo commit.

As restrições de acesso podem rejeitar caminhos anteriormente aceitos. No
Windows, o acesso restrito a diretórios exige caminhos locais com unidade.
As políticas e o controle de processos não substituem o isolamento do sistema
operacional para executar código não confiável.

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
