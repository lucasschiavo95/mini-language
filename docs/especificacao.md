# Especificação do Mini 2.40

Este contrato descreve a linguagem fonte e a VM. O [backend C](backend-c.md)
implementa um subconjunto. Alterações incompatíveis exigem uma nova versão
da especificação e testes de regressão. O bytecode tem versionamento próprio.

## Regras verificáveis

- `int` é assinado de 64 bits. Overflow gera erro em execução.
- Um `int` pode ser escrito em hexadecimal, binário ou octal, com `0x`, `0b` ou `0o` em minúsculas. `_` separa dígitos.
- `&`, `|`, `^`, `~`, `<<` e `>>` exigem `int` e usam sua representação em complemento de dois. O deslocamento fica entre 0 e 63;
  fora disso há erro em execução. `a << n` vale `a` vezes 2 elevado a `n`, com erro de overflow, e `a >> n` arredonda para baixo.
- `parse_int(texto, base)` aceita um sinal e dígitos da base, de 2 a 36, com letras maiúsculas ou minúsculas. O prefixo `0x`, `0o`
  ou `0b` é aceito só na base 16, 8 ou 2. Um texto inválido ou fora de 64 bits dá `Err`; uma base inválida é um erro em execução.
- Uma função da biblioteca que recebe um dado inválido de fora retorna `Err` ou `Nothing`; `read_text` e `write_text` geram erro em execução.
  Um argumento que só pode ser erro do programa, como o separador vazio de `split_text`, gera erro em execução. Uma permissão negada
  gera erro em execução em qualquer função, mesmo nas que retornam `Result`.
- `float` é binário de 64 bits e deve ser finito. Divisão por zero gera erro.
- Operações numéricas exigem operandos do mesmo tipo. A divisão retorna float.
- `%` retorna o resto da divisão, com o tipo dos operandos e o sinal do divisor:
  `-7 % 3` é `2` e `7 % -3` é `-2`. Divisor zero gera erro.
- `//` exige `int` e arredonda para baixo: `-7 // 2` é `-4`. Para `b` diferente de
  zero, `a // b * b + a % b` é igual a `a`.
- `valor[inicio:fim]` exige lista ou string e cria uma cópia. Posições negativas
  contam do final, e as que passam do tamanho são ajustadas.
- `+` entre listas de tipos compatíveis cria uma lista com os elementos da esquerda e depois os da direita.
  `xs += ys` equivale a `xs = xs + ys` e não altera a lista que outras variáveis guardam.
- `let [a, b] = valor`, `const [a, b] = valor` e `[a, b] = valor` exigem `list` ou `Frozen` de lista com um
  elemento para cada destino; outro tamanho gera erro antes de qualquer atribuição. O valor é avaliado
  primeiro, e os destinos recebem os elementos da esquerda para a direita, cada um com seu índice ou campo
  avaliado nessa hora. `_` ignora o elemento.
- `for [a, b] in valor { ... }` equivale a percorrer `valor` e começar cada volta com `let [a, b] = elemento`. Um nome
  antes, como em `for i, [a, b] in valor`, recebe a posição ou a chave, que também pode ser separada, como em `for (x, y), v in valor`. Os nomes, exceto `_`, são diferentes entre si.
- `let Nome(a, b) = valor` e `const Nome(a, b) = valor` exigem um valor da estrutura `Nome` e um nome para cada campo,
  na ordem da declaração. `for Nome(a, b) in valor` faz o mesmo em cada volta. `_` ignora o campo.
- `round`, `floor` e `ceil` exigem `float` e retornam `int`. `round` escolhe o par
  mais próximo no meio exato. `round(valor, casas)` retorna `float`.
- `pow` exige dois `int` ou dois `float`. Com `int`, o expoente não pode ser negativo e `pow(0, 0)` é `1`.
- `random_int(a, b)` inclui `a` e `b`, com a mesma chance para cada valor. `shuffle` cria uma lista. Depois de
  `random_seed(n)`, os sorteios seguem o gerador SplitMix64 a partir de `n`, iguais na VM e em C.
- As funções `regex_...` procuram da esquerda para a direita e, em cada posição, preferem a primeira alternativa
  e a repetição maior, ou a menor quando seguida de `?`. As ocorrências não se sobrepõem; depois de uma vazia,
  a busca segue no próximo caractere. O trabalho da busca conta no limite de instruções.
- `match` avalia o valor uma vez e executa um único caso. Os casos devem ser do
  mesmo tipo do valor e cobrir todas as possibilidades; `else` só pode ser o último. Um caso ou opção cujos
  valores já são todos aceitos pelos anteriores sem condição é um erro. Sem isso, o programa é recusado antes de rodar.
- Em um caso, `a..b` aceita os `int` de `a` a `b`, inclusive os dois, e `a` não pode ser maior que `b`. Valores `int` e
  `string` sempre exigem `else`, ou `_` ou um nome dentro de outro caso.
- O que está dentro de `Some`, `Ok`, `Err`, de uma variante ou de uma estrutura é outro caso. Um nome sozinho ali é uma
  variante, se o tipo daquele lugar for um enum que a tenha, e senão guarda o valor. `_` aceita qualquer valor. Sem
  parênteses, uma variante ou estrutura com campos aceita qualquer conteúdo. As opções de um
  caso dão os mesmos nomes, com os mesmos tipos, e os valores vêm da primeira que servir, antes da condição do caso.
- Um caso do `match` pode ter uma condição `bool` depois de `if`, que usa os nomes do caso e só é avaliada se o valor
  servir. Se ela for `false`, os casos seguintes são tentados. Um caso com condição não conta para cobrir as
  possibilidades, e o mesmo valor pode aparecer em outros casos depois dele. `else` não aceita condição.
- `if let caso = valor bloco` equivale a `match valor { caso bloco else { ... } }`, em que o último bloco é o que vem
  depois de `else`, ou vazio. `while let caso = valor bloco` avalia o valor a cada volta e termina quando ele não serve no
  caso. Os nomes do caso só existem no primeiro bloco.
- Um `if` ou `match` usado como expressão tem o valor da última expressão do bloco executado, que também pode
  ser outro `if` ou `match`. O `if` exige `else`. Os blocos devem ter valores de um mesmo tipo, fora os que
  terminam com `fail` ou `exit`. `return`, e `break` ou `continue` de um laço externo, são recusados neles;
  `?` retorna da função como em qualquer expressão.
- `print` mostra um valor como ele é escrito, como `[true, 1.5]` e `Some(3)`. Um texto sozinho, em um campo ou em `Some`,
  `Ok` e `Err` sai sem aspas, e dentro de lista, dicionário, conjunto ou tupla sai entre aspas simples.
- `let _ = valor` e `_ = valor` calculam o valor e não o guardam. `_` não pode ser lido depois.
- Um comando que só calcula um `Result`, ou uma lista deles, gera um aviso, que não impede a execução.
  Também geram aviso um comando depois de outro que sempre sai, uma variável local que nada lê, uma função `main` que ninguém
  chama e um tipo que nenhum valor pode ter.
- Uma função pode chamar a si mesma, direta ou indiretamente. Quando as chamadas passam do limite, o programa para com
  `Limite de chamadas atingido`, que `catch` recebe. O limite é de 3000 na VM (200 no Python 3.10) e, em C, o do tamanho da pilha do sistema.
- Um valor dentro de outro não tem limite de profundidade: uma lista encadeada com milhares de nós pode ser comparada, mostrada
  e mudada como qualquer valor.
- No começo de um comando, `if` e `match` são comandos, e o valor dos blocos é ignorado.
- Um valor de `enum` tem uma única variante e não muda depois de criado. Dois
  valores são iguais se têm a mesma variante e campos iguais. Variáveis não
  podem ter o nome de um enum.
- `type Nome = tipo` declara outro nome para um tipo, igual a ele em todos os usos, mesmo antes da declaração. O nome não
  pode ser o de outra declaração nem o de um tipo da linguagem, e o tipo não pode conter o próprio nome. Se for o de uma
  estrutura ou enum sem argumentos, o nome também cria valores e aparece nos casos do `match`.
- Um módulo exporta funções, estruturas, enums, tipos e constantes, usados como `modulo.nome`,
  ou como `apelido.nome` depois de `import modulo as apelido`. Tipos com o mesmo nome em
  módulos diferentes são diferentes.
- As constantes de um módulo recebem seus valores uma única vez, antes do programa, na ordem
  das importações. Quem importa não pode reatribuí-las, e um módulo não acessa nomes de quem o importa.
- `x += v` equivale a `x = x + v`, e assim para `-=`, `*=`, `/=`, `//=` e `%=`. O
  recipiente e o índice do destino são avaliados uma vez.
- Campos de estruturas são mutáveis e compartilhados, como listas e dicionários.
  Um valor não pode conter a si mesmo.
- Um método é uma função declarada em uma estrutura ou enum. O primeiro parâmetro, escrito sem tipo e sem valor
  padrão, recebe o valor antes do ponto, avaliado antes dos argumentos. O tipo desse valor escolhe o método. O nome
  de um método não se repete na estrutura ou enum, nem é igual ao de um campo ou variante. Um método só pode ser
  chamado, como em `valor.metodo(...)`, e não serve de valor.
- `valor.nome(...)` chama o método ou, se não houver um, a função guardada no campo `nome`, que não aceita
  argumentos nomeados.
- `struct Nome[T]` e `enum Nome[T]` declaram tipos genéricos, usados com um argumento para cada parâmetro, como em
  `Nome[int]`. Os argumentos vêm dos valores dos campos ou do tipo esperado pelo contexto, e uma variável exige que
  todos sejam conhecidos. `Nome[int]` e `Nome[string]` são tipos diferentes e incompatíveis.
- Os métodos de um tipo genérico recebem os parâmetros dele e podem declarar outros, com nomes diferentes.
- Um tipo genérico pode conter a si mesmo, mas não com argumentos cada vez maiores, como `S[list[T]]` dentro de `S[T]`.
- `in` exige `string`, `list`, `dict`, `set` ou `Frozen` à direita e retorna `bool`.
- `set[T]` guarda valores sem repetição, e `T` é um tipo de chave: `int`, `bool`, `string` ou uma tupla só com tipos de chave.
  As chaves de `dict[K, V]` seguem a mesma regra. `(1, 2)` e `(1, true)` têm tipos diferentes, e por isso não se misturam. Os valores ficam na ordem em que entraram, e
  um valor retirado que volta vai para o final. Dois conjuntos são iguais se têm os mesmos valores, em qualquer ordem.
- `set(lista)` cria um conjunto, `set()` cria um vazio, `add` acrescenta um valor e retorna `true` se ele não estava lá, e
  `remove` retira um valor e retorna `true` se ele estava.
- `union`, `intersection` e `difference` criam outro conjunto. Primeiro vêm os valores do conjunto da esquerda, na ordem dele.
- Um conjunto não tem índices, não vira JSON e não é aceito por `freeze`.
- `(a, b)` cria uma tupla, de 2 a 8 valores, com o tipo `(A, B)`. Os valores são avaliados da esquerda para a direita e não
  podem ser trocados depois. `t[0]` lê um valor, e a posição é um inteiro escrito no código, a partir de zero. Duas tuplas do
  mesmo tipo são iguais se os valores são iguais. Uma tupla não é aceita à direita de `in` nem em `for`, `len`, JSON e `freeze`, mas a chave de um dicionário aceito por `freeze` pode ser uma tupla.
- Têm ordem os números, as strings e as tuplas formadas só por eles ou por outras tuplas com ordem. Duas tuplas do mesmo tipo são
  comparadas pelo primeiro valor em que diferem. `<`, `<=`, `>`, `>=`, `sort`, `sort_by`, `min`, `max` e `unique` seguem essa ordem.
- `let (a, b) = tupla`, `(a, b) = tupla` e `for (a, b) in lista` separam os valores como as formas entre colchetes fazem com
  uma lista, com o número de nomes conferido antes da execução. Um caso `(p, q)` do `match` tem outro caso em cada posição.
- `[valor for nome in colecao if condicao]` cria uma lista e a preenche como fariam os comandos `for` e `if` aninhados na ordem
  escrita, com `append(lista, valor)` no mais interno. Cada `for` declara nomes novos, que valem no que vem depois dele e no
  valor. A coleção de cada `for` é avaliada a cada volta dos anteriores. Um erro ou um `?` abandona a lista.
  `{chave: valor for nome in colecao if condicao}` cria um dicionário da mesma forma, com `dicionario[chave] = valor` no mais
  interno. A chave é avaliada antes do valor, e uma chave repetida mantém a posição da primeira e fica com o último valor.
- `zip(a, b)` cria uma lista de tuplas com os elementos que estão na mesma posição de duas listas, até o fim da menor.
- Strings são ordenadas pelos pontos de código Unicode.
- Em `$"..."`, cada expressão deve ter tipo primitivo e vira texto como em `to_string`.
  Depois de `:` vem um formato: alinhamento `<`, `>` ou `^`, ou um zero para completar números com
  zeros depois do sinal; largura mínima em caracteres, até 1000; separador de milhar `.` ou `,`; e
  `.` ou `,` com 0 a 15 casas decimais, só para `float`, arredondadas como em `round`. O separador de milhar é diferente do
  sinal decimal, exige um número e não se combina com o zero do alinhamento. Sem casas decimais, o sinal decimal de um `float`
  é o que não separa os milhares. Em notação científica, só a parte inteira antes do expoente é separada.
  `x`, `X`, `o` e `b` escrevem um `int` em outra base, com o sinal antes, e não se combinam com separadores nem casas. Sem alinhamento, números ficam à direita e o resto à
  esquerda. Um valor que as casas pedidas reduzem a zero não tem sinal.
- Um texto entre `"""` começa na linha seguinte à da abertura e termina antes da linha do fechamento, sem a
  última quebra de linha. A indentação do fechamento é retirada de cada linha, que deve começar com ela;
  linhas em branco ficam vazias. Aspas são livres, os escapes são os mesmos e as quebras viram `\n`.
- Uma função sem tipo de retorno não produz valor e não pode ser usada em expressões.
- O tipo de uma função é `fn(tipos) -> tipo`, ou `fn(tipos)` sem retorno. Dois tipos de função
  são compatíveis se têm os mesmos parâmetros e o mesmo resultado. Funções não podem ser comparadas.
- Uma função anônima guarda o valor das variáveis locais em volta dela quando é criada. Essas
  variáveis não podem ser reatribuídas em nenhum ponto. Variáveis globais são lidas a cada chamada.
- Os tipos que faltam nos parâmetros de uma função anônima vêm do tipo esperado naquele ponto. Sem
  ele, o programa é recusado. O do resultado vem do tipo esperado ou dos `return`, que devem concordar.
- Uma variável que guarda uma função tem precedência sobre uma função declarada com o mesmo nome.
- `map`, `filter`, `sort_by` e `reduce` percorrem uma cópia da lista, do início ao fim. `sort_by`
  chama a função uma vez por elemento e mantém a ordem dos empates.
- `count` chama a função para cada elemento da lista e retorna quantas vezes ela deu `true`.
- `min` e `max` aceitam dois valores ou uma lista com elementos. Entre valores iguais, vale o primeiro.
- `unique` mantém o primeiro dos elementos iguais, na ordem da lista. `repeat` não copia os elementos, e uma quantidade
  negativa equivale a zero.
- `char_code` exige um só caractere. `char_from_code` recusa o código 0, os de 55296 a 57343 e os maiores que 1114111.
- `any` e `all` chamam a função na ordem da lista e param no primeiro elemento que decide o resultado. Em uma lista
  vazia, `any` é `false` e `all` é `true`.
- `copy(valor)` cria uma lista, um dicionário, um conjunto ou uma estrutura com os mesmos elementos ou campos, que não são copiados.
  `copy(estrutura, campo: novo)` troca os campos indicados. O valor é avaliado primeiro, e os campos, na ordem escrita.
- Um `while true` sem um `break` que saia dele nunca termina, e a função não precisa de `return` depois dele.
- `sum` soma da esquerda para a direita, a partir de zero ou do segundo argumento, com os erros de `+`.
- `read_line` retorna uma linha da entrada padrão sem a quebra `\n` ou `\r\n`, ou `Nothing` no fim. Uma linha que
  não é UTF-8 gera erro, e a leitura pode continuar na seguinte.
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

Quebras de linha são ignoradas entre parênteses, entre colchetes e entre as chaves de um dicionário.
Dentro dos blocos `{ ... }` elas separam comandos, mesmo que o bloco esteja entre parênteses.
Uma string ocupa uma só linha, a não ser entre `"""`. Cada expressão de uma string com `$` ocupa uma só linha.

## Gramática resumida

```ebnf
    programa     = { separador | declaracao | comando } ;
    declaracao   = funcao | estrutura | enumeracao | outro_nome | externo | importacao ;
    funcao       = "fn" nome [ tipos_genericos ] "(" [ parametros ] ")"
                   [ "->" tipo ] bloco ;
    estrutura    = "struct" nome [ tipos_genericos ] "{" { metodo | parametro separador } [ parametro ] "}" ;
    metodo       = "fn" nome [ tipos_genericos ] "(" nome { "," parametro } ")"
                   [ "->" tipo ] bloco ;
    campo        = nome ":" tipo ;
    enumeracao   = "enum" nome [ tipos_genericos ] "{" { metodo | variante separador } [ variante ] "}" ;
    variante     = nome [ "(" [ campo { "," campo } ] ")" ] ;
    outro_nome   = "type" nome "=" tipo ;
    externo      = "extern" "fn" nome "(" [ parametros ] ")" "->" tipo
                   "from" string [ "as" string ] ;
    importacao   = "import" nome [ "as" nome ] ;
    tipos_genericos = "[" nome { "," nome } "]" ;
    parametros   = parametro { "," parametro } ;
    parametro    = nome ":" tipo [ "=" expressao ] ;
    tipo         = nome [ "." nome ] [ "[" tipo { "," tipo } "]" ]
                   | "(" tipo "," tipo { "," tipo } ")"
                   | "fn" "(" [ tipo { "," tipo } ] ")" [ "->" tipo ] ;
    bloco        = "{" { separador | comando } "}" ;
    comando      = declaracao | ("let" | "const") ( nome | nomes ) [ ":" tipo ] "=" expressao
                 | ("let" | "const") campos "=" expressao
                 | "[" destino { "," destino } "]" "=" expressao
                 | "(" destino "," destino { "," destino } ")" "=" expressao
                 | destino atribuicao expressao | "print" "(" expressao ")"
                 | condicional | selecao
                 | [ nome ":" ] "while" ( expressao | teste ) bloco
                 | [ nome ":" ] "for" ( nome [ "," ( nome | nomes | campos ) ] | nomes | campos ) "in" expressao bloco
                 | "try" bloco ( "catch" nome bloco [ "finally" bloco ]
                              | "finally" bloco )
                 | ( "break" | "continue" ) [ nome ] | "return" [ expressao ] | expressao ;
    nomes        = "[" nome { "," nome } "]" | "(" nome "," nome { "," nome } ")" ;
    campos       = nome [ "." nome ] "(" nome { "," nome } ")" ;
    atribuicao   = "=" | "+=" | "-=" | "*=" | "/=" | "//=" | "%="
                 | "&=" | "|=" | "^=" | "<<=" | ">>=" ;
    destino      = nome | expressao "[" expressao "]" | expressao "." nome ;
    interpolada  = "$" aspas { texto | "{" expressao [ ":" formato ] "}" } aspas ;
    aspas        = '"' | '"""' ;
    formato      = [ "<" | ">" | "^" | "0" ] largura [ sinais | base ] | sinais | base ;
    sinais       = [ "." | "," ] ( "." | "," ) casas | "." | "," ;
    base         = "x" | "X" | "o" | "b" ;
    teste        = "let" opcao { "," opcao } "=" expressao ;
    condicional  = "if" ( expressao | teste ) bloco [ "else" ( bloco | condicional ) ] ;
    selecao      = "match" expressao "{" caso { caso } "}" ;
    caso         = padrao [ "if" expressao ] bloco ;
    padrao       = "else" | opcao { "," opcao } ;
    opcao        = constante | [ "-" ] inteiro ".." [ "-" ] inteiro | "Nothing" [ "(" ")" ]
                   | ( "Some" | "Ok" | "Err" ) "(" opcao ")" | "(" opcao "," opcao { "," opcao } ")"
                   | nome [ "." nome ] "(" [ opcao { "," opcao } ] ")" | nome ;
    constante    = [ "-" ] inteiro | string | "true" | "false" ;
    chamada      = nome_qualificado "(" [ argumentos ] ")"
                   | expressao "." nome "(" [ argumentos ] ")"
                   | expressao "(" [ expressao { "," expressao } ] ")" ;
    valor_de_bloco = "if" ( expressao | teste ) bloco_com_valor "else" ( bloco_com_valor | valor_de_bloco )
                   | "match" expressao "{" caso_com_valor { caso_com_valor } "}" ;
    caso_com_valor = padrao [ "if" expressao ] bloco_com_valor ;
    bloco_com_valor = "{" { separador | comando } ( expressao | valor_de_bloco ) { separador } "}" ;
    lista_com_for = "[" expressao de { de | "if" expressao } "]" ;
    dicionario_com_for = "{" expressao ":" expressao de { de | "if" expressao } "}" ;
    de           = "for" ( nome [ "," ( nome | nomes | campos ) ] | nomes | campos ) "in" expressao ;
    anonima      = "fn" "(" [ nome [ ":" tipo ] { "," nome [ ":" tipo ] } ] ")" [ "->" tipo ]
                   ( bloco | "=>" ( expressao | "print" "(" expressao ")" ) ) ;
    tupla        = "(" expressao "," expressao { "," expressao } ")" ;
    argumentos   = argumento { "," argumento } ;
    argumento    = [ nome ":" ] expressao ;
    separador    = quebra_de_linha | ";" ;
```

Os campos de uma estrutura e as variantes de um enum também podem ser separados
por vírgula, que também pode vir depois de um método. Um enum exige ao menos uma variante.

Toda sequência separada por vírgulas entre parênteses, colchetes ou chaves aceita uma vírgula depois do
último item, assim como `print`. Ela não é aceita em uma sequência vazia, em uma expressão sozinha entre parênteses
nem em um índice.

Expressões incluem literais, nomes, chamadas, funções anônimas, `if` e `match` como valores, listas, dicionários, listas e dicionários com `for`, tuplas, acesso por índice e acesso a campos. A precedência, da menor para a maior, é or, and, not, comparação e pertinência (`in` e `not in`), `|`, `^`, `&`, deslocamentos (`<<` e `>>`), soma e subtração, multiplicação, divisão, divisão inteira e resto, negação (`-` e `~`) e acesso por índice ou campo.

O operador postfixo `?` tem a mesma precedência de acesso por índice e
campo. Ele extrai um `Ok` ou `Some`, ou retorna um `Err` ou `Nothing` da função atual.
A função deve retornar `Result` com tipo de erro compatível ou, para uma `Option`, outra `Option`.
O retorno executa os blocos `finally` envolvidos.

## Tipos e execução

Os tipos básicos são `int`, `float`, `bool`, `string` e `json`.
Onde se espera `json`, um literal de lista ou de dicionário com chaves `string` dá um valor `json`, e cada elemento dele, de qualquer tipo que vire JSON, é convertido.
O mesmo vale para os elementos de um literal onde se espera `list[json]` ou `dict[string, json]`. Nenhum outro valor é convertido sem `to_json`.
`from_json(valor)` exige `string` ou `json` e um tipo esperado `Result[T, string]`, dado pelo contexto; `unwrap`, `value_or` e `?` em volta esperam `T`. `T` é formado por tipos básicos, `list`,
`dict` com chaves `string`, `Option` e estruturas. O resultado é `Ok` só se cada valor tem o tipo do seu lugar: um número sem casas decimais serve para `float`, `null` só para `Option` e `json`,
e um campo ausente recebe o valor padrão, criado de novo, ou `Nothing` se for `Option` sem padrão. O `Err` diz o caminho e o primeiro problema, na ordem dos campos da estrutura.
Coleções usam `list[T]`, `dict[K, V]` e `set[T]`. Tuplas usam `(A, B)`. Tarefas usam `Task[T]`.
Estruturas têm tipos nominais. A CLI verifica tipos por padrão.
Anotações explícitas também são verificadas em execução.

Argumentos são avaliados da esquerda para a direita. Argumentos nomeados
vêm após os posicionais. Os valores padrão que faltam são avaliados depois deles,
a cada chamada, e não podem usar variáveis, chamadas de função além de `set`, funções anônimas nem `?`.
Uma constante declarada fora de blocos, no mesmo arquivo ou em um módulo importado, pode ser usada em um valor padrão
e equivale ao valor dela, mesmo que a declaração venha depois ou que uma variável de quem chama tenha o mesmo nome.
Esse valor segue as mesmas regras e não pode ter listas, dicionários, conjuntos nem estruturas. Um valor padrão não pode usar um
nome que também seja de um parâmetro da função. `and` e `or` usam curto-circuito.
Laços percorrem uma cópia dos elementos de listas, conjuntos e strings ou das chaves
de dicionários. Com dois nomes, o primeiro recebe a chave ou a posição, a partir
de zero, e o segundo recebe o valor. `break` e `continue` afetam o laço mais próximo
ou, com um nome, o laço em volta que tem esse nome, na mesma função. O nome de um laço não é uma variável, e um laço não pode
ter o nome de outro em volta dele. Cada `finally` entre o comando e o laço executa, do mais interno para o mais externo, e uma
saída dentro de `finally` substitui a que estava em andamento.
Blocos criam escopos locais. `catch` recebe a mensagem do erro em uma
variável local. `finally` executa ao sair do bloco.

`import` carrega módulos locais ou pacotes instalados. `extern` declara
funções C com tipos primitivos e exige uma assinatura compatível com a ABI.
Erros de execução incluem posição e chamadas quando disponíveis.

`test "nome" { ... }` declara um teste no nível principal de um programa ou módulo, com um nome que não se repete no
arquivo. O corpo segue as regras de uma função sem parâmetros e sem retorno, e não aceita `?`. A execução, o bytecode e o
backend C descartam os testes sem verificar seus tipos. `mini test` executa o programa e depois cada teste, com uma cópia
das variáveis. Só há um teste quando um texto vem depois de `test`, que continua disponível como nome.

## Compatibilidade

O runtime lê bytecode nas versões 1 a 23 e grava na versão 23.
Arquivos antigos podem violar as regras numéricas atuais. Instruções novas
exigem uma nova versão do formato. Consulte [instalação](instalacao.md) para
plataformas e [segurança](seguranca.md) para limites de execução.
