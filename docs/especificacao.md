# Especificação do Mini 2.7

Este contrato descreve a linguagem fonte e a VM. O [backend C](backend-c.md)
implementa um subconjunto. Alterações incompatíveis exigem uma nova versão
da especificação e testes de regressão. O bytecode tem versionamento próprio.

## Regras verificáveis

- `int` é assinado de 64 bits. Overflow gera erro em execução.
- `float` é binário de 64 bits e deve ser finito. Divisão por zero gera erro.
- Operações numéricas exigem operandos do mesmo tipo. A divisão retorna float.
- `%` retorna o resto da divisão, com o tipo dos operandos e o sinal do divisor:
  `-7 % 3` é `2` e `7 % -3` é `-2`. Divisor zero gera erro.
- `//` exige `int` e arredonda para baixo: `-7 // 2` é `-4`. Para `b` diferente de
  zero, `a // b * b + a % b` é igual a `a`.
- `valor[inicio:fim]` exige lista ou string e cria uma cópia. Posições negativas
  contam do final, e as que passam do tamanho são ajustadas.
- `round`, `floor` e `ceil` exigem `float` e retornam `int`. `round` escolhe o par
  mais próximo no meio exato. `round(valor, casas)` retorna `float`.
- `match` avalia o valor uma vez e executa um único caso. Os casos devem ser do
  mesmo tipo do valor, sem repetição, e cobrir todas as possibilidades; `else`
  só pode ser o último. Sem isso, o programa é recusado antes de rodar.
- Um valor de `enum` tem uma única variante e não muda depois de criado. Dois
  valores são iguais se têm a mesma variante e campos iguais. Variáveis não
  podem ter o nome de um enum.
- Um módulo exporta funções, estruturas e enums, usados como `modulo.nome`. Tipos
  com o mesmo nome em módulos diferentes são diferentes.
- `x += v` equivale a `x = x + v`, e assim para `-=`, `*=`, `/=`, `//=` e `%=`. O
  recipiente e o índice do destino são avaliados uma vez.
- Campos de estruturas são mutáveis e compartilhados, como listas e dicionários.
  Um valor não pode conter a si mesmo.
- `in` exige `string`, `list`, `dict` ou `Frozen` à direita e retorna `bool`.
- Strings são ordenadas pelos pontos de código Unicode.
- Em `$"..."`, cada expressão deve ter tipo primitivo e vira texto como em `to_string`.
- Uma função sem tipo de retorno não produz valor e não pode ser usada em expressões.
- `fail` encerra a execução com a mensagem recebida, que `catch` recebe sem posição.
- `const` impede reatribuição do vínculo. `freeze` cria uma cópia imutável
  profunda de listas e dicionários de valores primitivos. `thaw` cria uma cópia
  mutável independente.
- A CLI nega acesso a arquivos, rede, processos, ambiente e FFI por padrão.
  `--policy` concede capacidades específicas. `--unsafe` libera acesso irrestrito.
- O backend C aceita um subconjunto da linguagem e não aplica as políticas da VM.
  A geração nativa exige `--unsafe`.

## Léxico

Arquivos usam UTF-8. Identificadores usam letras ASCII, dígitos e
sublinhado e não podem começar com dígito. Comentários começam com `#`.
Strings usam aspas duplas e escapes JSON. Números decimais usam ponto, aceitam
`_` entre dígitos e expoente com `e`, que produz `float`.

## Gramática resumida

```ebnf
    programa     = { separador | declaracao | comando } ;
    declaracao   = funcao | estrutura | enumeracao | externo | importacao ;
    funcao       = "fn" nome [ tipos_genericos ] "(" [ parametros ] ")"
                   [ "->" tipo ] bloco ;
    estrutura    = "struct" nome "{" { parametro separador } [ parametro ] "}" ;
    campo        = nome ":" tipo ;
    enumeracao   = "enum" nome "{" variante { separador variante } "}" ;
    variante     = nome [ "(" [ campo { "," campo } ] ")" ] ;
    externo      = "extern" "fn" nome "(" [ parametros ] ")" "->" tipo
                   "from" string [ "as" string ] ;
    importacao   = "import" nome ;
    tipos_genericos = "[" nome { "," nome } "]" ;
    parametros   = parametro { "," parametro } ;
    parametro    = nome ":" tipo [ "=" expressao ] ;
    tipo         = nome [ "." nome ] [ "[" tipo { "," tipo } "]" ] ;
    bloco        = "{" { separador | comando } "}" ;
    comando      = declaracao | ("let" | "const") nome [ ":" tipo ] "=" expressao
                 | destino atribuicao expressao | "print" "(" expressao ")"
                 | condicional | selecao
                 | "while" expressao bloco | "for" nome [ "," nome ] "in" expressao bloco
                 | "try" bloco ( "catch" nome bloco [ "finally" bloco ]
                              | "finally" bloco )
                 | "break" | "continue" | "return" [ expressao ] | expressao ;
    atribuicao   = "=" | "+=" | "-=" | "*=" | "/=" | "//=" | "%=" ;
    destino      = nome | expressao "[" expressao "]" | expressao "." nome ;
    interpolada  = "$" '"' { texto | "{" expressao "}" } '"' ;
    condicional  = "if" expressao bloco [ "else" ( bloco | condicional ) ] ;
    selecao      = "match" expressao "{" caso { caso } "}" ;
    caso         = padrao bloco ;
    padrao       = constante { "," constante } | "else" | "Nothing" [ "(" ")" ]
                   | ( "Some" | "Ok" | "Err" ) "(" nome ")"
                   | nome "(" [ nome { "," nome } ] ")" | nome { "," nome } ;
    constante    = [ "-" ] inteiro | string | "true" | "false" ;
    chamada      = nome_qualificado "(" [ argumentos ] ")" ;
    argumentos   = argumento { "," argumento } ;
    argumento    = [ nome ":" ] expressao ;
    separador    = quebra_de_linha | ";" ;
```

Os campos de uma estrutura e as variantes de um enum também podem ser separados
por vírgula.

Expressões incluem literais, nomes, chamadas, listas, dicionários, acesso por índice e acesso a campos. A precedência, da menor para a maior, é or, and, not, comparação e pertinência (`in` e `not in`), soma e subtração, multiplicação, divisão, divisão inteira e resto, negação e acesso por índice ou campo.

O operador postfixo `?` tem a mesma precedência de acesso por índice e
campo. Ele extrai um `Ok` ou retorna um `Err` da função atual.
A função deve retornar `Result` com tipo de erro compatível.
O retorno executa os blocos `finally` envolvidos.

## Tipos e execução

Os tipos básicos são `int`, `float`, `bool`, `string` e `json`.
Coleções usam `list[T]` e `dict[K, V]`. Tarefas usam `Task[T]`.
Estruturas têm tipos nominais. A CLI verifica tipos por padrão.
Anotações explícitas também são verificadas em execução.

Argumentos são avaliados da esquerda para a direita. Argumentos nomeados
vêm após os posicionais. Os valores padrão que faltam são avaliados depois deles,
a cada chamada, e não podem usar variáveis, funções nem `?`. `and` e `or` usam curto-circuito.
Laços percorrem uma cópia dos elementos de listas e strings ou das chaves
de dicionários. Com dois nomes, o primeiro recebe a chave ou a posição, a partir
de zero, e o segundo recebe o valor. `break` e `continue` afetam o laço mais próximo.
Blocos criam escopos locais. `catch` recebe a mensagem do erro em uma
variável local. `finally` executa ao sair do bloco.

`import` carrega módulos locais ou pacotes instalados. `extern` declara
funções C com tipos primitivos e exige uma assinatura compatível com a ABI.
Erros de execução incluem posição e chamadas quando disponíveis.

## Compatibilidade

O runtime lê bytecode nas versões 1 a 9 e grava na versão 9.
Arquivos antigos podem violar as regras numéricas atuais. Instruções novas
exigem uma nova versão do formato. Consulte [instalação](instalacao.md) para
plataformas e [segurança](seguranca.md) para limites de execução.
