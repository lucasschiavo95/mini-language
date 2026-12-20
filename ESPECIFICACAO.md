# Especificação do Mini 1.0

## Escopo

Esta especificação descreve a linguagem fonte e a execução na máquina virtual. O backend C cobre um subconjunto e informa erro para recursos não suportados.

## Regras numéricas e constantes

`int` é um inteiro assinado de 64 bits. Overflow gera erro. `float` usa
valores binários de 64 bits finitos. Divisão por zero e resultados não finitos
geram erro. Operações e comparações numéricas exigem operandos do mesmo tipo.
A divisão de inteiros retorna float após converter os operandos para float.

`const nome = expressão` declara um vínculo que não pode ser reatribuído.
O conteúdo de coleções referenciadas continua mutável. Um vínculo local pode
sombrear uma constante de um escopo externo.

## Léxico

Arquivos usam UTF-8. Identificadores usam letras ASCII, dígitos e sublinhado e não podem começar com dígito. Comentários começam com # e terminam no fim da linha. Strings usam aspas duplas e escapes JSON. Números decimais usam ponto.

## Gramática resumida

    programa     = { separador | declaracao | comando } ;
    declaracao   = funcao | estrutura | externo | importacao ;
    funcao       = "fn" nome [ tipos_genericos ] "(" [ parametros ] ")"
                   [ "->" tipo ] bloco ;
    estrutura    = "struct" nome "{" { campo separador } [ campo ] "}" ;
    campo        = nome ":" tipo ;
    externo      = "extern" "fn" nome "(" [ parametros ] ")" "->" tipo
                   "from" string [ "as" string ] ;
    importacao   = "import" nome ;
    tipos_genericos = "[" nome { "," nome } "]" ;
    parametros   = parametro { "," parametro } ;
    parametro    = nome [ ":" tipo ] ;
    tipo         = nome [ "[" tipo { "," tipo } "]" ] ;
    bloco        = "{" { separador | comando } "}" ;
    comando      = declaracao | ("let" | "const") nome [ ":" tipo ] "=" expressao
                 | destino "=" expressao | "print" "(" expressao ")"
                 | "if" expressao bloco [ "else" bloco ]
                 | "while" expressao bloco | "for" nome "in" expressao bloco
                 | "try" bloco ( "catch" nome bloco [ "finally" bloco ]
                              | "finally" bloco )
                 | "break" | "continue" | "return" expressao | expressao ;
    destino      = nome | expressao "[" expressao "]" ;
    chamada      = nome_qualificado "(" [ argumentos ] ")" ;
    argumentos   = argumento { "," argumento } ;
    argumento    = [ nome ":" ] expressao ;
    separador    = quebra_de_linha | ";" ;

Expressões incluem literais, nomes, chamadas, listas, dicionários, acesso por índice e acesso a campos. A precedência, da menor para a maior, é or, and, not, comparação, soma e subtração, multiplicação e divisão, negação e acesso por índice ou campo.

## Tipos

Os tipos básicos são int, float, bool, string e json. Coleções usam list[T] e dict[K, V]. Tarefas usam Task[T]. Option[T] usa Some ou Nothing e Result[T, E] usa Ok ou Err. Estruturas têm tipos nominais. Parâmetros genéricos são inferidos na chamada.

O comando mini verifica tipos antes de executar. A interface main.py pode executar no modo dinâmico quando --typed não é usado. Anotações explícitas são verificadas também em execução.

## Execução

Os argumentos são avaliados da esquerda para a direita. Argumentos nomeados vêm depois dos posicionais e correspondem aos nomes declarados. And e or usam curto circuito. A divisão produz float.

Blocos criam escopos locais. For percorre uma cópia dos elementos de uma lista ou string, ou das chaves de um dicionário. Break e continue afetam o laço mais próximo. Atribuições por índice e append alteram coleções.

Erros de execução informam posição e chamadas Mini envolvidas. Result permite representar falhas esperadas em operações de biblioteca.

Catch recebe a mensagem do erro em uma variável local. Finally executa ao
sair do bloco, inclusive durante return, break e continue.

## Módulos e interoperabilidade

Import carrega funções de arquivos .mini ou de pacotes instalados com hash registrado em mini.json. Extern declara funções C com tipos primitivos e ABI compatível. A interface C exige assinaturas corretas.

## Limites de implementação

A máquina virtual limita instruções e profundidade de chamadas. Range limita
o número de elementos. O backend C aceita valores escalares, listas,
dicionários, estruturas, funções externas primitivas e laços. Consulte
GUIA_14.md para as limitações restantes.



## Tarefas e depuração

spawn, join_task e cancel_task fornecem tarefas com cancelamento cooperativo. A interface mini debug permite executar a máquina virtual com pontos de parada e inspeção de variáveis. Consulte GUIA_10.md.

