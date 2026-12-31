# Linguagem Mini

O Mini é uma linguagem de scripts com tipagem estática por padrão na CLI.
Use `mini check arquivo.mini` para verificar um programa. A interface
`main.py` mantém um modo dinâmico quando `--typed` não é informado.

## Valores e expressões

Os tipos básicos são `int`, `float`, `bool`, `string` e `json`.
Strings usam aspas duplas e escapes JSON. Comentários começam com `#`.
Números aceitam `1_000_000` e `1.5e3`, e um `int` também pode ser escrito em hexadecimal, `0xFF`, binário, `0b1010`, ou octal, `0o17`.
Comandos terminam em quebra de linha ou ponto e vírgula. Listas, dicionários, chamadas e
expressões entre parênteses podem ocupar várias linhas, e o último item pode ter vírgula.

```mini
let precos = {
    "café": 12,
    "chá": 8,
}
print(max(
    precos["café"],
    precos["chá"],
))
```

`1` é sempre `int` e `1.0` é sempre `float`. Os dois não se misturam: com um `float`, escreva `preco * 2.0` ou converta o `int` com
`as_float(quantidade)`.

Operadores lógicos usam curto-circuito. `/` divide e sempre retorna `float`; `//` divide inteiros e
arredonda para baixo; `%` retorna o resto, com o sinal do divisor, o que serve para testar múltiplos e percorrer listas
em círculo. Consulte a [especificação](especificacao.md) para as
regras numéricas e a gramática.

Uma string iniciada por `$` recebe valores entre chaves. Cada valor deve ser
`int`, `float`, `bool` ou `string`. Escreva `{{` e `}}` para ter uma chave.

```mini
let nome = "Ana"
let notas = [7.5, 9.0]
print($"{nome} tem {len(notas)} notas, a maior é {max(notas[0], notas[1])}")
```

Depois do valor, `:` e um formato definem as casas decimais e a largura:

| Formato | Resultado | Significado |
| --- | --- | --- |
| `{12.5:.2}` | `12.50` | Duas casas decimais, só para `float` |
| `{7:5}` | `    7` | Ao menos 5 caracteres, com números à direita |
| `{"chá":5}` | `chá  ` | Ao menos 5 caracteres, com textos à esquerda |
| `{"chá":>5}` | `  chá` | Alinhado à direita; `<` alinha à esquerda e `^` centraliza |
| `{7:03}` | `007` | Completado com zeros |
| `{12.5:8.2}` | `   12.50` | Largura e casas decimais |
| `{1234.5:.,2}` | `1.234,50` | Ponto nos milhares e vírgula nas casas decimais |
| `{1234.5:,.2}` | `1,234.50` | Vírgula nos milhares e ponto nas casas decimais |
| `{1234567:.}` | `1.234.567` | Só o separador de milhar, `.` ou `,`, também para `int` |
| `{1234.5:,2}` | `1234,50` | Vírgula nas casas decimais, sem separar os milhares |
| `{255:x}` | `ff` | Hexadecimal, só para `int`; `X` usa maiúsculas, `b` é binário e `o` é octal |
| `{10:02x}` | `0a` | Hexadecimal completado com zeros |

O separador de milhar vem depois da largura, como em `{total:>12.,2}`, e não se combina com zeros à esquerda.
O formato é escrito no próprio texto e não aceita variáveis. Para casas decimais de um `int`, converta-o
com `as_float`.

Um texto de várias linhas fica entre `"""`, também com `$` na frente:

```mini
fn recibo(nome: string, total: float) -> string {
    return $"""
        Cliente: {nome}
          Total: {total:.2}
        Volte "sempre"!
        """
}
print(recibo("Ana", 12.5))
```

O texto começa na linha seguinte à da abertura e termina na anterior à do fechamento. A indentação do
`"""` final é retirada de todas as linhas, então o texto acompanha o código sem ganhar espaços: aqui, só a
linha do total mantém dois. Aspas não precisam de `\`, e `mini fmt` move o texto junto com o código.

`in` e `not in` procuram um elemento em uma lista, uma chave em um dicionário
ou um trecho em uma string. `<`, `<=`, `>` e `>=` também comparam strings, pela
ordem dos caracteres Unicode: maiúsculas vêm antes de minúsculas e letras
acentuadas vêm depois de `z`.

## Variáveis e controle de fluxo

```mini
const limite: int = 3
let total = 0
for n in range(limite) {
    total += n
}
if total > 0 {
    print(total)
}
```

Blocos criam escopos locais. `const` impede a reatribuição do vínculo.
`+=`, `-=`, `*=`, `/=`, `//=` e `%=` alteram variáveis, índices e campos.
Há também `else if`, `while`, `break`, `continue` e `return`.

`break` e `continue` agem no laço mais próximo. Para agir em um laço de fora, dê um nome a ele:

```mini
let tabela = [[1, 2], [3, 4], [5, 6]]
linhas: for i, linha in tabela {
    for j, valor in linha {
        if valor == 3 {
            print($"achei em {i}, {j}")
            break linhas
        }
    }
}
```

`break linhas` termina os dois laços. `continue linhas` passaria para a próxima linha da tabela.
O nome fica na mesma linha do `for` ou `while` e só vale dentro dele, na mesma função.

Um `for` com dois nomes percorre as chaves e os valores de um dicionário, ou as
posições e os elementos de uma lista ou string.

```mini
let precos = {"café": 12, "chá": 8}
for produto, preco in precos {
    print($"{produto} custa {preco}")
}
for posicao, nome in ["Ana", "Bia"] {
    print($"{posicao + 1}. {nome}")
}
```

`match` escolhe um bloco pelo valor. Ele aceita constantes `int`, `string` e
`bool`, faixas de inteiros, estruturas, tuplas e as variantes de `Option`, `Result` e `enum`. Um caso pode ter várias opções.

```mini
fn tipo_de_dia(dia: int) -> string {
    match dia {
        0, 6 { return "descanso" }
        1..5 { return "trabalho" }
        else { return "dia inválido" }
    }
}
match parse_int("42") {
    Ok(numero) { print(numero) }
    Err(erro) { print(erro) }
}
```

Uma faixa como `1..5` inclui os dois extremos, ao contrário de `range(1, 5)`, que para antes do 5.

O nome entre parênteses guarda o valor da variante e só existe no bloco do
caso. Todas as possibilidades devem ser tratadas: as duas variantes, `true` e
`false`, ou um `else` no final. O verificador informa o caso que falta.
`match` continua válido como nome de variável, função e campo.

Um caso pode ter uma condição, escrita com `if` depois dele. Se ela for falsa, o `match` tenta os próximos casos.

```mini
fn avaliar(nota: Option[float]) -> string {
    return match nota {
        Some(n) if n >= 7.0 { "aprovado" }
        Some(n) if n >= 5.0 { "recuperação" }
        Some(_) { "reprovado" }
        Nothing { "faltou" }
    }
}
print(avaliar(Some(8.5)))
print(avaliar(Some(3.0)))
```

Como a condição pode ser falsa, a mesma variante ainda precisa de um caso sem condição ou de um `else`.

Entre os parênteses pode haver outro caso, em qualquer profundidade. Uma estrutura é escrita com um valor, um nome
ou `_` para cada campo:

```mini
struct Ponto { x: int, y: int }
enum Forma { Circulo(centro: Ponto, raio: int), Linha(de: Ponto, ate: Ponto) }

fn descrever(forma: Option[Forma]) -> string {
    return match forma {
        Some(Circulo(_, 0)) { "vazio" }
        Some(Circulo(Ponto(0, 0), 1..9)) { "pequeno, na origem" }
        Some(Circulo(Ponto(x, y), _)) { $"círculo em {x}, {y}" }
        Some(Linha(_, _)) { "linha" }
        Nothing { "nada" }
    }
}
print(descrever(Some(Forma.Circulo(Ponto(3, 4), 2))))
```

Dentro de outro caso, um nome sozinho é uma variante se o tipo naquele lugar for um enum que a tenha, como em
`Some(Vermelho)`, e nos outros lugares guarda o valor. O verificador mostra o que falta por inteiro, como
`Some(Linha)`, e recusa um caso que nunca seria escolhido porque os anteriores já o cobrem.

As opções de um caso podem dar nomes a valores, desde que todas deem os mesmos nomes, com os mesmos tipos:

```mini
enum Operacao { Saque(valor: int), Envio(para: string, valor: int), Consulta }
fn custo(operacao: Operacao) -> int {
    return match operacao {
        Saque(valor), Envio(_, valor) { valor + 1 }
        Consulta { 0 }
    }
}
print(custo(Operacao.Envio("Ana", 10)))
```

Quando só um caso interessa, `if let` ocupa o lugar do `match`: o bloco roda se o valor servir no caso, com os nomes que
ele dá, e o `else` recebe o resto. `while let` repete enquanto o valor servir.

```mini
let precos = {"café": 12, "pão": 3}
if let Some(preco) = get(precos, "café") {
    print($"custa {preco}")
} else {
    print("não temos")
}

let pilha = [3, 2, 1]
fn tirar(itens: list[int]) -> Option[int] {
    return if len(itens) > 0 { Some(remove(itens, -1)) } else { Nothing() }
}
while let Some(item) = tirar(pilha) { print(item) }
```

O caso é escrito como no `match`, inclusive com várias opções, constantes e casos dentro de outros. O valor é
calculado de novo a cada volta do `while let`, o que serve para ler a entrada até o fim, como em
`while let Some(linha) = read_line() { ... }`. Depois de `else` pode vir outro `if` ou `if let`. Uma condição a mais vai
em um `if` dentro do bloco, ou em um `match` com `if` no caso.

`if` e `match` também podem ser usados como valores. O resultado é o último valor do bloco executado, que
pode ter outros comandos antes.

```mini
let nota = 6.5
let situacao = if nota >= 7.0 { "aprovado" } else if nota >= 5.0 { "recuperação" } else { "reprovado" }
print(situacao)
let dobro = match parse_int("21") {
    Ok(numero) {
        print($"li {numero}")
        numero * 2
    }
    Err(erro) { fail("número inválido: " + erro) }
}
print(dobro)
```

Usado assim, o `if` precisa de `else`, inclusive o `if let`, e todos os blocos devem dar valores do mesmo tipo. Um bloco também
pode terminar com `fail` ou `exit`. `return` e os `break` e `continue` de um laço de fora não são aceitos
dentro desses blocos.

## Funções e tipos genéricos

```mini
fn identidade[T](valor: T) -> T {
    return valor
}
print(identidade(42))
```

Os tipos genéricos são inferidos pelos argumentos. Parâmetros exigem tipos
na verificação estática. Argumentos posicionais precedem os nomeados.
Uma função sem `->` não retorna valor, e `return` sozinho sai dela.

```mini
fn soma(a: int, b: int) -> int {
    return a + b
}
print(soma(b: 2, a: 1))
```

Um parâmetro pode ter um valor padrão, usado quando a chamada não o informa.
Depois dele, todos os parâmetros também precisam de um.

```mini
fn saudar(nome: string, saudacao: string = "Olá", vezes: int = 1) {
    for i in range(vezes) { print($"{saudacao}, {nome}") }
}
saudar("Ana")
saudar("Ana", vezes: 2)
```

O valor padrão pode ter coleções, estruturas e variantes, mas não variáveis, chamadas de função
nem funções anônimas. Ele é criado de novo a cada chamada: uma lista padrão alterada em uma chamada
começa vazia na seguinte.

Ele também pode usar uma constante do arquivo ou de um módulo, o que evita repetir o mesmo valor.

```mini
const LIMITE = 10
const MAXIMO = LIMITE * 10

fn buscar(termo: string, limite: int = LIMITE) -> string {
    return $"{termo}: até {limite} de {MAXIMO}"
}
print(buscar("mini"))
print(buscar("mini", MAXIMO))
```

A constante precisa ter um valor que não muda: número, texto, `bool`, função ou variante. Listas, dicionários e
estruturas podem ser alterados, e por isso uma constante com eles não serve de valor padrão. Também não serve a que
chama uma função, como `const N = len(nomes)`.

Estruturas usam `struct` e têm tipos nominais. Os campos podem mudar, e a
mudança aparece em todas as variáveis que guardam o mesmo valor, como nas listas.

```mini
struct Conta {
    dono: string
    saldo: int
}
fn depositar(conta: Conta, valor: int) {
    conta.saldo += valor
}
let conta = Conta("Ana", 10)
depositar(conta, 5)
print(conta.saldo)
```

Os campos também podem ter valor padrão, com as mesmas regras dos parâmetros.

```mini
struct Tarefa {
    titulo: string
    feita: bool = false
    etiquetas: list[string] = []
}
print(Tarefa("comprar café"))
print(Tarefa("enviar relatório", etiquetas: ["trabalho"]))
```

O nome da estrutura à esquerda de `=` faz o inverso: cria uma variável para cada campo, na ordem da declaração.
`_` ignora um campo. Funciona com `let`, com `const` e no `for`.

```mini
struct Nota { aluno: string, valor: int, extra: bool = false }
let notas = [Nota("Ana", 9), Nota("Bia", 7, true)]

let Nota(aluno, valor, _) = notas[0]
print($"{aluno} tirou {valor}")

for i, Nota(nome, _, extra) in notas {
    print($"{i}: {nome} {extra}")
}
```

As variáveis são novas: mudar `valor` não altera o campo. É preciso um nome ou `_` para cada campo, e a estrutura de um
módulo leva o nome dele, como em `let geometria.Ponto(x, y) = ponto`. Para ler as variantes de um enum, use `match`.

Duas variáveis podem guardar a mesma estrutura, lista ou dicionário, e uma mudança feita por uma aparece na outra.
`copy` cria outro valor e pode trocar campos de uma estrutura:

```mini
struct Conta { dono: string, saldo: int }
let antes = Conta("Ana", 100)
let depois = copy(antes, saldo: 150)
print(antes.saldo)
print(depois)

let original = [1, 2]
let copia = copy(original)
append(copia, 3)
print(original)
```

A cópia é só do primeiro nível: uma lista guardada em um campo continua a mesma nos dois valores.

### Outros nomes para tipos

`type` dá um nome curto a um tipo comprido ou que se repete.

```mini
type Notas = dict[string, list[float]]
type Regra = fn(float) -> bool

fn aprovados(notas: Notas, regra: Regra) -> list[string] {
    let nomes: list[string] = []
    for nome, valores in notas {
        if regra(sum(valores) / as_float(len(valores))) { append(nomes, nome) }
    }
    return nomes
}
let turma: Notas = {"Ana": [9.0, 8.0], "Bia": [4.0, 5.5]}
print(aprovados(turma, fn(media) => media >= 7.0))
```

O nome novo e o tipo são a mesma coisa: um `Notas` pode ser usado onde se espera `dict[string, list[float]]`, e os erros
mostram o tipo por inteiro. Um nome dado a uma estrutura ou enum também cria os valores, como em `type P = Ponto` e
`P(1, 2)`. Um tipo não pode ser feito dele mesmo; para isso, use uma estrutura. `type` não aceita parâmetros
de tipo e continua válido como nome de variável.

### Métodos

Uma função declarada dentro da estrutura é um método, chamado com um ponto depois do valor. O primeiro
parâmetro recebe o valor que está antes do ponto. O nome dele é livre, e ele não leva tipo.

```mini
struct Conta {
    dono: string
    saldo: int = 0

    fn depositar(conta, valor: int) -> Conta {
        conta.saldo += valor
        return conta
    }

    fn resumo(conta, moeda: string = "R$") -> string {
        return $"{conta.dono} tem {moeda} {conta.saldo}"
    }
}
let conta = Conta("Ana")
conta.depositar(10).depositar(5)
print(conta.resumo())
print(conta.resumo(moeda: "US$"))
```

O resto segue as regras das funções: tipos genéricos, argumentos nomeados, valores padrão e chamadas a outros
métodos. Estruturas diferentes podem ter métodos com o mesmo nome, e o tipo do valor escolhe qual deles é
chamado. Um método não pode ter o nome de um campo. Ele também não é um valor: onde for preciso uma função,
escreva `fn(valor) => conta.depositar(valor)`.

Use um método para o que pertence à estrutura, e uma função para o que combina valores de vários tipos.

### Estruturas genéricas

Uma estrutura ou enum pode deixar um tipo em aberto, com um nome entre colchetes. Uma única `Pilha[T]` serve
para `Pilha[int]`, `Pilha[string]` e qualquer outro tipo.

```mini
struct Pilha[T] {
    itens: list[T] = []

    fn empilhar(pilha, item: T) -> Pilha[T] {
        append(pilha.itens, item)
        return pilha
    }

    fn topo(pilha) -> Option[T] {
        if len(pilha.itens) == 0 { return Nothing() }
        return Some(pilha.itens[-1])
    }

    fn converter[U](pilha, funcao: fn(T) -> U) -> Pilha[U] {
        return Pilha(map(pilha.itens, funcao))
    }
}

let numeros: Pilha[int] = Pilha()
numeros.empilhar(1).empilhar(2)
print(numeros.topo())
print(numeros.converter(fn(n) => $"n{n}"))

let nomes = Pilha(["Ana"])
print(nomes.topo())
```

O tipo vem dos valores, como em `Pilha(["Ana"])`. Se eles não bastam, como em uma pilha vazia, escreva-o na
variável. Pode haver mais de um tipo, como em `struct Par[A, B] { a: A, b: B }`. Os métodos usam os tipos da
estrutura sem declará-los de novo e podem ter outros, como `U` acima.

Dentro da estrutura, nada se sabe sobre `T`: seus valores podem ser guardados, comparados com `==`, mostrados e
passados adiante, mas não somados. Para isso, receba uma função, como em `converter`.

## Funções como valores

O nome de uma função, sem parênteses, é um valor. Ele pode ficar em uma variável, lista,
dicionário ou campo, ser recebido por outra função e ser retornado. O tipo é escrito com
os tipos dos parâmetros e o do resultado: `fn(int) -> int` recebe e retorna `int`, e
`fn(string)` não retorna valor.

```mini
fn dobro(n: int) -> int { return n * 2 }
fn aplicar(n: int, funcao: fn(int) -> int) -> int { return funcao(n) }
print(aplicar(4, dobro))
print(aplicar(4, fn(n) => n + 1))
```

`fn(n) => n + 1` é uma função anônima, que retorna a expressão depois de `=>`. Com mais de
um comando, use um bloco: `fn(n) { ... }`. O tipo do resultado pode faltar, e os dos parâmetros
também quando o contexto os informa, como na chamada acima. Sem contexto, escreva-os:

```mini
let soma = fn(a: int, b: int) => a + b
let sinal = fn(n: int) {
    if n < 0 { return "negativo" }
    return "positivo"
}
print(soma(1, 2))
print(sinal(-3))
```

Uma função anônima pode usar as variáveis em volta dela. As que são de uma função ou bloco têm
o valor guardado quando a função anônima é criada, e por isso não podem ser reatribuídas; o
programa é recusado se isso acontecer. Listas e estruturas guardadas continuam sendo as mesmas.

```mini
fn somar_com(parcela: int) -> fn(int) -> int {
    return fn(n) => n + parcela
}
let somar_dez = somar_com(10)
print(somar_dez(5))
```

Seis funções da linguagem recebem uma função para percorrer uma lista. Nenhuma altera a lista
original.

| Função | Resultado |
| --- | --- |
| `map(lista, funcao)` | Lista com o resultado da função para cada elemento |
| `filter(lista, funcao)` | Lista com os elementos para os quais a função retorna `true` |
| `sort_by(lista, funcao)` | Lista na ordem do `int`, `float`, `string` ou [tupla](#ordem-das-tuplas) que a função retorna; empates mantêm a ordem |
| `any(lista, funcao)` | `true` se a função retorna `true` para algum elemento |
| `all(lista, funcao)` | `true` se a função retorna `true` para todos os elementos |
| `reduce(lista, inicio, funcao)` | Um valor: a função recebe o resultado até ali e o próximo elemento |

```mini
struct Pessoa { nome: string, idade: int }
let pessoas = [Pessoa("Bia", 31), Pessoa("Ana", 25)]
print(map(sort_by(pessoas, fn(p) => p.idade), fn(p) => p.nome))
print(filter([1, 2, 3, 4], fn(n) => n % 2 == 0))
print(reduce([1, 2, 3], 1, fn(total, n) => total * n))
print(any(pessoas, fn(p) => p.idade > 30))
print(all(pessoas, fn(p) => p.idade > 30))
```

As funções da linguagem também servem de valor, como em `map(nomes, upper)`, e as de um módulo
são escritas `modulo.funcao`. Uma função genérica precisa de um contexto que defina os tipos. Uma
chamada por meio de uma variável recebe todos os argumentos, sem nomes nem valores padrão.
Funções não podem ser comparadas com `==`, e uma função anônima não chama a si mesma: para isso,
declare-a com um nome.

## Enums

Um `enum` reúne as formas que um valor pode ter. Cada variante pode levar
campos, e uma variante pode conter outros valores do mesmo enum.

```mini
enum Pagamento {
    Dinheiro
    Pix(chave: string)
    Cartao(numero: string, parcelas: int)
}
fn descrever(pagamento: Pagamento) -> string {
    match pagamento {
        Dinheiro { return "em dinheiro" }
        Pix(chave) { return $"Pix para {chave}" }
        Cartao(_, parcelas) { return $"cartão em {parcelas} vezes" }
    }
}
print(descrever(Pagamento.Dinheiro))
print(descrever(Pagamento.Cartao(numero: "1234", parcelas: 3)))
```

Para criar um valor, escreva o nome do enum e o da variante. No `match`, só o
da variante. Os campos são lidos pelos nomes entre parênteses, na ordem da
declaração; `_` ignora um campo, e sem parênteses todos são ignorados. Um caso
pode juntar variantes, como em `Dinheiro, Pix { ... }`. Se faltar uma variante
e não houver `else`, o programa é recusado.

Um enum também pode ter métodos, com as mesmas regras dos de uma estrutura.

```mini
enum Forma {
    Quadrado(lado: float)
    Circulo(raio: float)

    fn area(forma) -> float {
        return match forma {
            Quadrado(lado) { lado * lado }
            Circulo(raio) { 3.14 * raio * raio }
        }
    }
}
let formas = [Forma.Quadrado(2.0), Forma.Circulo(1.0)]
for forma in formas { print(forma.area()) }
```

Os valores de um enum não mudam depois de criados e podem ser comparados com
`==`. `enum` continua válido como nome de variável e função.

## Módulos

`import geometria` dá acesso às funções, estruturas, enums, tipos e constantes de
`geometria.mini`, na mesma pasta, sempre com o nome do módulo na frente.

    import geometria

    let ponto = geometria.Ponto(1, 2)
    let formas: list[geometria.Forma] = [geometria.Forma.Circulo(ponto, raio: 2)]
    match formas[0] {
        Circulo(_, raio) { print(raio) }
        Retangulo { print("retângulo") }
    }

Nos casos do `match`, escreva só o nome da variante. A estrutura de um módulo leva o nome dele, como em
`Circulo(geometria.Ponto(x, _), raio)`.

Com `as`, o módulo recebe outro nome no arquivo que o importa. Aí só o apelido vale:

    import geometria as geo

    print(geo.area(geo.Forma.Circulo(geo.Ponto(1, 2), raio: 2)))

As constantes de um módulo podem ser usadas pelas funções dele e por quem o importa:

    # precos.mini
    const taxa = 2
    fn total(valor: int) -> int { return valor * taxa }

    # loja.mini
    import precos
    print(precos.total(10) + precos.taxa)

Elas são calculadas uma única vez, antes do programa, mesmo que vários arquivos
importem o módulo. Como toda constante, não podem ser reatribuídas, mas uma lista
guardada em uma delas pode mudar e é a mesma para todos.

Um módulo contém apenas funções, estruturas, enums, tipos, constantes e importações, sem
`let` nem comandos soltos, e não enxerga as variáveis e funções de quem o importa.
Para escrever um tipo ou criar um valor, importe o módulo que o declara, mesmo
que outro módulo já o importe. Tipos de módulos diferentes são diferentes, ainda
que tenham o mesmo nome. Veja `examples/linguagem/modulos.mini`.

## Coleções e erros

Listas usam `list[T]`, dicionários usam `dict[K, V]` e [conjuntos](#conjuntos) usam `set[T]`. Use `append`
ou atribuição por índice para alterar coleções. `get` retorna uma
`Option` para chaves ausentes. `freeze` cria uma cópia imutável profunda
de listas e dicionários com valores primitivos. `thaw` cria uma cópia
mutável independente.

`+` junta duas listas do mesmo tipo em uma nova, e `+=` faz o mesmo com a variável à esquerda. As listas
originais não mudam. Para acrescentar um elemento à própria lista, `append` é mais rápido.

```mini
let pares = [2, 4]
let numeros = pares + [6] + pares
numeros += [8]
print(numeros)
```

`let [a, b] = lista` declara uma variável para cada elemento. A lista deve ter exatamente esse tamanho, ou o
programa para com um erro. O nome `_` ignora um elemento, e `const` e um tipo para a lista também são
aceitos, como em `const [x, y]: list[float] = ponto`.

```mini
fn dividir(a: int, b: int) -> list[int] { return [a // b, a % b] }

let [quociente, resto] = dividir(17, 5)
print($"{quociente} e sobram {resto}")
```

Sem `let`, a forma muda o que já existe, inclusive índices e campos. O lado direito é calculado antes, então
`[a, b] = [b, a]` troca os valores, e `[notas[0], notas[1]] = [notas[1], notas[0]]` troca dois elementos.
Como em toda lista, os elementos têm o mesmo tipo; para tipos diferentes, use uma [tupla](#tuplas) ou uma estrutura.

Um `for` separa cada elemento da mesma forma. Com um nome antes, ele também dá a posição ou a chave.

```mini
let notas = [["Ana", "9"], ["Bia", "7"]]
for [nome, nota] in notas {
    print($"{nome}: {nota}")
}

let medidas = {"sala": [4, 5], "quarto": [3, 3]}
for comodo, [largura, altura] in medidas {
    print($"{comodo} tem {largura * altura} m²")
}
```

| Função | Resultado |
| --- | --- |
| `sort(lista)` | Nova lista em ordem crescente, para `int`, `float`, `string` e [tuplas](#ordem-das-tuplas) |
| `slice(valor, inicio, fim)` | O mesmo que `valor[inicio:fim]`; o fim é opcional |
| `insert(lista, posicao, elemento)` | Coloca o elemento antes da posição; `len(lista)` coloca no final |
| `sum(lista)` | Soma dos números; `sum(lista, inicio)` começa de outro valor |
| `min(lista)` e `max(lista)` | Menor e maior elemento, para os mesmos tipos de `sort`; uma lista vazia gera erro |
| `unique(lista)` | Nova lista sem os repetidos, na ordem em que aparecem, para os mesmos tipos de `sort` |
| `repeat(valor, vezes)` | Nova lista ou string com o valor repetido; zero ou menos dá uma vazia |
| `reverse(valor)` | Nova lista ou string na ordem inversa |
| `find(lista, elemento)` ou `find(texto, trecho)` | `Option[int]` com a primeira posição |
| `values(dicionario)` ou `values(conjunto)` | Lista com os valores |
| `remove(lista, indice)` ou `remove(dicionario, chave)` | Retira e retorna o valor |
| `remove(conjunto, valor)` | Retira o valor e diz se ele estava no conjunto |
| `zip(a, b)` | Lista de [tuplas](#tuplas) com um elemento de cada lista, até o fim da menor |
| `range(inicio, fim, passo)` | Lista de inteiros; início e passo são opcionais |

```mini
let palavras = ["sol", "lua", "sol"]
print(unique(palavras))
print(max(map(palavras, len)))
print(repeat("-", 10))
let tabuleiro = map(range(3), fn(linha) => repeat([0], 3))
print(tabuleiro)
```

`repeat` não copia os elementos: `repeat([[0]], 3)` tem três vezes a mesma lista. Para listas diferentes, crie cada uma
com `map`, como no exemplo.

`valor[inicio:fim]` copia uma parte de uma lista ou string. O início e o fim são
opcionais, posições negativas contam do final e as que passam do tamanho são
ajustadas.

```mini
let notas = [7, 9, 4, 10]
print(notas[1:3])
print(notas[-2:])
print("Mini"[:1])
```

```mini
let resultado: Result[int, string] = parse_int("42")
if is_ok(resultado) {
    print(unwrap(resultado))
} else {
    print(unwrap_err(resultado))
}
```

`Option[T]` usa `Some` ou `Nothing`. `Result[T, E]` usa `Ok`
ou `Err`. `try`, `catch` e `finally` tratam erros de execução.
`fail(mensagem)` gera um erro, e `catch` recebe exatamente essa mensagem.
O bloco `finally` também executa em saídas por `return`, `break` e
`continue`.

As funções da biblioteca seguem uma regra para dizer que algo deu errado:

- Um dado que pode vir errado de fora, como um texto digitado, um arquivo ou a rede, dá `Err` ou `Nothing`. O programa decide
  o que fazer.
- Um erro do próprio programa, como um índice que não existe ou um separador vazio, para o programa e mostra a linha.
- Uma permissão negada também para o programa, mesmo em uma função que retorna `Result`.

`read_text` e `write_text` são a exceção: param o programa, para os casos em que não há o que fazer sem o arquivo. Use
`try_read_text` e `write_text_atomic` para receber `Result`.

Uma função que retorna `Result` não para o programa quando falha. Se ninguém usa o que ela retorna, a falha passaria em
silêncio, e a Mini avisa ao verificar, rodar ou compilar o programa. O aviso não impede nada. Diga o que fazer com a falha:

```mini
unwrap(make_dir("saida"))                 # para o programa se falhar
match delete_file("saida/antigo.txt") {   # trata a falha
    Ok(_) { print("apagado") }
    Err(erro) { print(erro) }
}
let _ = delete_file("saida/antigo.txt")   # ignora de propósito
```

A Mini também avisa sobre o que roda, mas dificilmente é o que se queria:

- um comando que nunca é executado, porque o anterior sempre sai, como depois de `return`, `break` ou `fail`;
- uma variável ou constante local que nada lê;
- uma função `main` que ninguém chama, já que o arquivo é executado de cima para baixo;
- um tipo que nenhum valor pode ter, como `struct No { proximo: No }`, que exige outro `No` já pronto.

O `try` não substitui o cuidado com os resultados: `catch` recebe erros que param o programa, e não um `Err`. O nome `_` não guarda o valor, então
`let _ = ...` pode se repetir.

### Listas e dicionários criados com `for`

Um `for` entre colchetes cria uma lista a partir de outra coleção. O `if` escolhe os elementos que entram.

```mini
struct Aluno { nome: string, nota: float }
let alunos = [Aluno("Ana", 9.5), Aluno("Rui", 5.0), Aluno("Bia", 7.0)]
let aprovados = [a.nome for a in alunos if a.nota >= 7.0]
print(aprovados) # ['Ana', 'Bia']
print([$"{i + 1}. {a.nome}" for i, a in alunos])
```

Ele aceita tudo o que o comando `for` aceita: listas, dicionários, conjuntos, textos, dois nomes e a separação de
tuplas, listas e estruturas. Os nomes só existem dentro dos colchetes.

Pode haver mais de um `for`, e o último é o que anda mais depressa. Cada um vê os nomes dos anteriores.

```mini
print([(x, y) for x in range(3) for y in range(x)]) # [(1, 0), (2, 0), (2, 1)]
print([[x * y for y in range(1, 4)] for x in range(1, 4)]) # uma lista de listas
```

Entre chaves, com `chave: valor`, o `for` cria um dicionário. Uma chave repetida fica com o último valor.

```mini
let preco_de = {nome: preco for (nome, preco) in zip(["café", "chá"], [12, 8])}
print(preco_de["chá"]) # 8
print({preco: nome for nome, preco in preco_de}) # {12: 'café', 8: 'chá'}
```

Para um conjunto, use `set([x % 3 for x in numeros])`. Se a conta de cada elemento não cabe bem em uma linha, um laço
com `append` é mais fácil de ler.

## Conjuntos

Um conjunto, `set[T]`, guarda valores `int`, `bool`, `string` ou [tuplas](#tuplas) deles sem repetição e responde rápido se um valor está nele. Os
valores ficam na ordem em que entraram. `set(lista)` cria um conjunto a partir de uma lista, e `set()` cria um vazio, com o
tipo informado na variável, no parâmetro ou no campo.

```mini
let vistos: set[string] = set()
for nome in ["Ana", "Rui", "Ana"] {
    if not add(vistos, nome) { print($"{nome} se repete") }
}
print(vistos)
print("Rui" in vistos)
print(len(vistos))
```

| Função | Resultado |
| --- | --- |
| `add(conjunto, valor)` | Acrescenta o valor e retorna `true` se ele ainda não estava lá |
| `remove(conjunto, valor)` | Retira o valor e retorna `true` se ele estava lá |
| `union(a, b)` | Novo conjunto com os valores dos dois |
| `intersection(a, b)` | Novo conjunto com os valores que estão nos dois |
| `difference(a, b)` | Novo conjunto com os valores de `a` que não estão em `b` |
| `values(conjunto)` | Lista com os valores, para usar com `sort`, `map` e outras funções de lista |

```mini
let manha = set(["Ana", "Rui", "Bia"])
let tarde = set(["Bia", "Leo"])
print(union(manha, tarde))
print(intersection(manha, tarde))
print(difference(manha, tarde))
print(sort(values(manha)))
print(set([1, 2]) == set([2, 1]))
```

`==` não depende da ordem. `for` e `copy` funcionam como em uma lista. Um conjunto não tem índices, e `append` é só para
listas. Para uma lista sem repetidos, sem criar um conjunto, use `unique(lista)`. Veja
`examples/linguagem/conjuntos.mini`.

## Tuplas

Uma tupla leva juntos de 2 a 8 valores, que podem ter tipos diferentes. O tipo de `("Ana", 30)` é `(string, int)`. Com ela,
uma função devolve mais de um valor sem precisar de uma estrutura.

```mini
fn dividir(a: int, b: int) -> (int, int) { return (a // b, a % b) }

let (quociente, resto) = dividir(17, 5)
print($"{quociente} e sobram {resto}")

let pessoa = ("Ana", 30)
print(pessoa)
print(pessoa[0])
```

`let (a, b) = tupla` declara uma variável para cada valor, e `_` ignora um deles. Sem `let`, a mesma forma muda o que já
existe: `(a, b) = (b, a)` troca os dois valores. A posição em `pessoa[0]` é um número escrito no código, para que o
verificador saiba o tipo do valor. Uma tupla não muda depois de criada, embora uma lista dentro dela possa mudar.

`zip(a, b)` junta duas listas em uma lista de tuplas e para no fim da menor. `for` separa cada tupla.

```mini
let nomes = ["Ana", "Rui", "Bia"]
let notas = [7.5, 4.0, 9.0]
for (nome, nota) in zip(nomes, notas) {
    print($"{nome}: {nota}")
}
for posicao, (nome, _) in zip(nomes, notas) {
    print($"{posicao + 1}. {nome}")
}
print(sort_by(zip(nomes, notas), fn(par) => par[1])[0])
```

Em um `match`, uma tupla permite decidir por vários valores de uma vez.

```mini
fn entrada(idade: int, socio: bool) -> string {
    return match (idade, socio) {
        (0..5, _) { "grátis" }
        (_, true) { "meia" }
        (_, false) { "inteira" }
    }
}
print(entrada(4, false))
print(entrada(30, true))
```

Duas tuplas do mesmo tipo são iguais se todos os valores são iguais. Uma tupla não vira JSON e não é
percorrida por `for`. Se os valores precisam de nomes, prefira uma estrutura. Veja `examples/linguagem/tuplas.mini`.

Uma tupla formada só por `int`, `bool`, `string` ou outras tuplas assim serve de chave de dicionário e de valor de conjunto.
Com ela, um tabuleiro guarda o que há em cada posição, e um agrupamento usa dois campos ao mesmo tempo.

```mini
let tabuleiro: dict[(int, int), string] = {}
tabuleiro[(0, 0)] = "torre"
tabuleiro[(0, 4)] = "rei"
for (linha, coluna), peca in tabuleiro {
    print($"{peca}: linha {linha}, coluna {coluna}")
}
print((0, 4) in tabuleiro)
```

### Ordem das tuplas

Para ordenar por mais de um critério, a função de `sort_by` retorna uma tupla. O primeiro valor decide, e o seguinte só conta
quando há empate. Um sinal de menos em um número inverte a ordem dele.

```mini
struct Aluno { turma: string, nome: string, nota: float }
let alunos = [Aluno("B", "Rui", 7.5), Aluno("A", "Bia", 9.0), Aluno("B", "Ana", 7.5)]

for aluno in sort_by(alunos, fn(a) => (a.turma, a.nome)) {
    print($"{aluno.turma} {aluno.nome}")
}
for aluno in sort_by(alunos, fn(a) => (-a.nota, a.nome)) {
    print($"{aluno.nota} {aluno.nome}")
}
```

`sort`, `min`, `max`, `unique` e os operadores `<`, `<=`, `>` e `>=` seguem a mesma ordem, como em
`(2, 9, 1) < (2, 10, 0)`. Os valores da tupla devem ser `int`, `float`, `string` ou outra tupla com eles. Veja
`examples/linguagem/ordem.mini`.

## Conversões e biblioteca

`to_int`, `to_float` e `to_string` retornam `Result`. Para ter o texto de um valor sem `Result`, use `$"{valor}"`.
Conversões numéricas rejeitam booleanos e valores não finitos.
`parse_int(texto)` e `parse_float(texto)` leem números de um texto e também retornam `Result`.
`parse_int(texto, base)` lê um inteiro em uma base de 2 a 36, como em `parse_int("ff", 16)`.
`as_float(inteiro)` converte `int` para `float` sem `Result`. No sentido contrário,
`floor` arredonda para baixo, `ceil` para cima e `round` para o inteiro mais próximo.
`round(valor, casas)` mantém de 0 a 15 casas e retorna `float`. No meio exato, `round`
escolhe o par: `round(2.5)` é `2` e `round(3.5)` é `4`.
`len`, `keys`, `upper`, `lower`, `trim`, `sqrt`, `abs`, `min` e `max` oferecem
operações básicas. `json_parse` e `from_json` leem JSON e retornam `Result`, e `json_stringify` faz o contrário.

`json_stringify` escreve texto, número, `bool`, lista, dicionário com chaves `string`, `Option`, `json` e estrutura, inclusive uns dentro dos outros.
Uma estrutura vira um objeto com os campos na ordem da declaração, e `Nothing` vira `null`. Conjunto, tupla e enum não viram JSON.
`to_json(valor)` aceita os mesmos valores e retorna uma cópia do tipo `json`.

```mini
struct Tarefa {
    titulo: string
    feita: bool
    prazo: Option[string]
}

let tarefas = [Tarefa("comprar café", true, Nothing()), Tarefa("ligar", false, Some("2026-02-01"))]
print(json_stringify(tarefas))
```

Os valores de uma lista ou de um dicionário têm todos o mesmo tipo. A exceção é um literal `[...]` ou `{...}` escrito onde o programa
espera `json`, `list[json]` ou `dict[string, json]`, ou dentro de `json_stringify` e `to_json`: ali cada valor é convertido e os tipos podem ser diferentes.

```mini
let resposta: json = {"total": len(tarefas), "ok": true, "itens": tarefas, "erro": Nothing()}
print(resposta)
print(json_stringify({"id": 7, "nome": "Ana", "notas": [9.5, "faltou"]}))
```

Fora de um literal, a conversão é escrita: `let n: json = to_json(5)`.

#### Ler uma estrutura

`from_json(texto)` lê um JSON para o tipo que o programa espera e retorna `Result`. O tipo vem da declaração, do retorno da função ou do parâmetro:

```mini
struct Produto {
    nome: string
    preco: float
    estoque: Option[int]
    ativo: bool = true
}

let lidos: Result[list[Produto], string] = from_json("[{\"nome\": \"café\", \"preco\": 12}, {\"nome\": \"chá\", \"preco\": \"8\"}]")
match lidos {
    Ok(produtos) { print(len(produtos)) }
    Err(erro) { print(erro) }  # [1].preco: esperado float, recebido string
}
```

- Um campo que falta no texto usa o valor padrão da estrutura. Sem valor padrão, um campo `Option` fica `Nothing`, e qualquer outro dá erro.
- `null` só é aceito em `Option` e em `json`. Nomes que a estrutura não tem são ignorados.
- Um `float` aceita um número sem casas decimais, como `12`. Um `int` não aceita `12.0`, e nenhum texto vira número.
- O tipo pode ter `int`, `float`, `bool`, `string`, `json`, listas, dicionários com chaves `string`, `Option` e estruturas.

`unwrap`, `value_or` e `?` passam adiante o tipo esperado, como em `let p: Produto = from_json(texto)?`.
`from_json` também aceita um valor `json`, para ler só uma parte dele. Veja `examples/integracao/pedidos.mini`.

#### Ler valor por valor

Para um JSON sem formato fixo, as funções abaixo leem um valor `json` e retornam `Option`, que é `Nothing` quando ele é de outro tipo:

| Função | Resultado |
| --- | --- |
| `json_get(valor, nome)` | O campo de um objeto, como `json` |
| `json_as_string(valor)` | Um texto |
| `json_as_int(valor)` | Um inteiro |
| `json_as_float(valor)` | Um número, com ou sem casas decimais |
| `json_as_bool(valor)` | `true` ou `false` |
| `json_as_list(valor)` | Uma nova lista `list[json]` |
| `json_keys(valor)` | Os nomes dos campos de um objeto, como `list[string]` |

O erro de `json_parse` diz a linha e a coluna, como em `JSON inválido na linha 1, coluna 4: esperado um valor`.
Um JSON pode ter até 500 níveis, ao ler, converter ou escrever. Um inteiro mantém todos os dígitos, e `json_as_int` retorna `Nothing` para um que não cabe em
64 bits. Dois valores `json` são iguais quando têm o mesmo conteúdo, sem importar a ordem dos nomes: `1` é igual a `1.0`, mas não a `true`.

```mini
let pedido = unwrap(json_parse("{\"cliente\": \"Ana\", \"itens\": [{\"nome\": \"café\", \"preço\": 12.5}, {\"nome\": \"chá\", \"preço\": 8}]}"))
fn preco(item: json) -> Option[float] { return json_as_float(json_get(item, "preço")?) }
let itens = value_or(json_as_list(unwrap(json_get(pedido, "itens"))), [])
for item in itens { print(json_stringify(item)) }
print(sum(map(itens, fn(item) => value_or(preco(item), 0.0))))  # 20.5
print(json_keys(pedido))
```

`pow(base, expoente)` calcula potências de dois `int` ou de dois `float`. Com `int`, o expoente
começa em 0, e um resultado fora de 64 bits gera erro.
Veja [automação](automacao.md) para arquivos, processos e integração C.

## Operadores de bits

Os operadores de bits trabalham com os 64 bits de um `int`:

| Operador | Resultado |
| --- | --- |
| `a & b` | Os bits ligados nos dois |
| `a \| b` | Os bits ligados em ao menos um |
| `a ^ b` | Os bits ligados em só um deles |
| `~a` | Todos os bits trocados, o mesmo que `-a - 1` |
| `a << n` | Os bits movidos `n` posições para a esquerda |
| `a >> n` | Os bits movidos `n` posições para a direita, mantendo o sinal |

```mini
const LER = 1 << 0
const GRAVAR = 1 << 1

let acesso = LER | GRAVAR
print(acesso & GRAVAR != 0) # true
acesso &= ~GRAVAR
print($"{acesso:04b}") # 0001

let cor = 0xFF8800
print(cor >> 8 & 0xFF) # 136
print($"#{cor:06x}") # #ff8800
print(unwrap(parse_int("ff8800", 16)) == cor) # true
```

`parse_int` com a base 16 lê um texto em hexadecimal, com ou sem `0x`, em maiúsculas ou minúsculas.

Eles vêm depois da soma e antes das comparações. Entre eles, a ordem é `<<` e `>>`, `&`, `^` e `|`. O deslocamento vai de 0 a 63,
e um `<<` cujo resultado não cabe em 64 bits gera erro, como na soma. Para `bool`, use `and`, `or` e `not`; para potências, `pow`.
Veja `examples/linguagem/bits.mini`.

## Sorteios

| Função | Resultado |
| --- | --- |
| `random_int(minimo, maximo)` | `int` entre os dois valores, que também podem sair |
| `random_float()` | `float` a partir de 0.0 e menor que 1.0 |
| `random_item(lista)` | Um elemento da lista; uma lista vazia gera erro |
| `shuffle(lista)` | Nova lista com os mesmos elementos em outra ordem |
| `random_seed(numero)` | Faz os próximos sorteios se repetirem para o mesmo número |

```mini
let dado = random_int(1, 6)
print(dado >= 1 and dado <= 6)
random_seed(7)
let primeiro = random_int(1, 100)
random_seed(7)
print(primeiro == random_int(1, 100))
```

Não use esses valores em senhas ou chaves: quem conhece alguns deles pode descobrir os próximos.

## Texto para automação

`starts_with(texto, prefixo)` e `ends_with(texto, sufixo)` retornam bool.
`split_text(texto, separador)` retorna `Result[list[string], string]`, com `Err` só para um resultado acima do limite de
coleção. Um separador vazio para o programa.
`replace(texto, procurado, novo)` troca todas as ocorrências.
`join_text(lista, separador)` retorna string e respeita o limite de tamanho.
`char_code(caractere)` dá o código Unicode de um caractere, e `char_from_code(codigo)` faz o contrário.

```mini
let partes = split_text("um,dois", ",")
if is_ok(partes) {
    print(join_text(unwrap(partes), " / "))
}
print(char_from_code(char_code("a") + 1))
```

Essas funções também são suportadas pelo backend C.

## Expressões regulares

| Função | Resultado |
| --- | --- |
| `regex_test(texto, expressao)` | Se a expressão ocorre em alguma parte do texto |
| `regex_find(texto, expressao)` | `Option[list[string]]` com a primeira ocorrência e o texto de cada grupo |
| `regex_find_all(texto, expressao)` | Lista com o texto de todas as ocorrências |
| `regex_replace(texto, expressao, novo)` | Texto com as ocorrências trocadas; `$1` é o primeiro grupo, `$0` a ocorrência e `$$` um `$` |

Em uma string, cada barra invertida é escrita duas vezes: `"\\d"` é a expressão `\d`.

```mini
let contato = "Ana: (21) 99999-1234"
print(regex_test(contato, "^\\w+:"))
match regex_find(contato, "\\((\\d+)\\) ([\\d-]+)") {
    Some(partes) { print($"DDD {partes[1]}, número {partes[2]}") }
    Nothing { print("sem telefone") }
}
print(regex_replace("2026-12-23", "(\\d+)-(\\d+)-(\\d+)", "$3/$2/$1"))
```

| Expressão | Significado |
| --- | --- |
| `.` | Qualquer caractere, menos a quebra de linha |
| `[abc]`, `[a-z]`, `[^0-9]` | Um dos caracteres, um intervalo ou qualquer outro |
| `\d`, `\w`, `\s` | Algarismo de 0 a 9; letra, número ou `_`; espaço. `\D`, `\W` e `\S` são o contrário |
| `*`, `+`, `?`, `{2}`, `{2,5}`, `{2,}` | Repetições; com `?` depois, a menor possível |
| `^`, `$`, `\b`, `\B` | Começo e fim do texto; limite de palavra e o contrário |
| `(...)`, `(?:...)`, `a\|b` | Grupo guardado, grupo sem guardar e alternativas |
| `\.` | O próprio caractere, no caso de símbolos como `.` e `(` |

O tempo da busca cresce com o texto e com a expressão, sem os casos que travam outros motores, e conta no
limite de instruções. Por isso não há referências a grupos (`\1`) nem `(?=...)`. Uma expressão inválida
escrita no código é apontada antes de o programa rodar. Essas funções exigem a VM.

## Result e propagação

O operador postfixo `?` extrai o valor de um `Ok` ou retorna o mesmo
`Err` da função atual. A função deve retornar `Result` com o mesmo tipo
de erro. Em uma função que retorna `Option`, ele extrai o valor de um `Some`
ou retorna `Nothing`. Blocos `finally` são executados durante a propagação.

```mini
fn numero(texto: string) -> Result[int, string] {
    let n = result_context(to_int(texto), "número inválido")?
    return Ok(n + 1)
}
print(numero("41"))

fn telefone_do_chefe(chefes: dict[string, string], telefones: dict[string, string], nome: string) -> Option[string] {
    let chefe = get(chefes, nome)?
    return get(telefones, chefe)
}
print(telefone_do_chefe({"Ana": "Bia"}, {"Bia": "555-1234"}, "Ana"))
```

`result_context(resultado, mensagem)` acrescenta contexto a erros string.
`error_info(codigo, mensagem)` cria um `dict[string, string]` para uso
como erro estruturado em `Result[T, dict[string, string]]`.

`now_utc` retorna uma data ISO 8601 em UTC. `date_add_days` e
`date_diff_seconds` retornam `Result`. Datas sem fuso são interpretadas
como UTC. `log_info`, `log_warn` e `log_error` escrevem na saída de erro.

Uma data pode ter estas partes, com os separadores ou sem nenhum deles, de `0001-01-01` a `9999-12-31`:

- o dia, como `2026-01-31` ou `20260131`, ou a semana, como `2026-W05-6` ou `2026-W05`, que é a segunda-feira dela;
- depois de `T` ou de um espaço, a hora, como `10`, `10:20`, `10:20:30` ou `10:20:30.5`. O que passa de microssegundos é ignorado;
- o fuso, como `Z`, `-03:00` ou `-03`.

```mini
print(date_add_days("2026-01-31", 1))  # Ok(2026-02-01T00:00:00+00:00)
print(date_add_days("2026-01-31T22:00-03:00", 0))  # Ok(2026-02-01T01:00:00+00:00)
print(date_diff_seconds("2026-01-02", "2026-01-01"))  # Ok(86400.0)
print(date_add_days("2026-02-30", 1))  # Err(A data não existe: "2026-02-30")
```

## Testes

Um bloco `test`, com um nome entre aspas, confere uma parte do programa. Ele fica no mesmo arquivo, fora de funções e
outros blocos:

    fn desconto(valor: int, porcento: int) -> int {
        return valor - valor * porcento // 100
    }

    test "desconto" {
        assert(desconto(1000, 10) == 900)
        assert(desconto(1000, 0) == 1000)
    }

`mini test` procura os testes da pasta atual e das que estão dentro dela. `mini test pasta` e `mini test arquivo.mini`
escolhem onde procurar. Quando um `assert` com uma comparação falha, o relatório mostra os dois valores:

    OK loja.mini: "soma"
    FALHOU loja.mini: "desconto"
      Linha 6, coluna 5: Falha de assert
            assert(desconto(1000, 10) == 900)
            ^^^^^^
      valores: 990 == 900
    1/2 testes passaram

- `mini run`, `mini build` e os executáveis em C ignoram os testes, até os que têm erros de tipo. `mini check` e o editor
  os verificam.
- `mini test` executa primeiro o programa, uma vez, e depois cada teste na ordem do arquivo. Um teste começa com as
  variáveis como o programa as deixou e não vê o que os outros mudaram.
- Um módulo também pode ter testes, que não rodam quando outro arquivo o importa.
- Um teste não recebe parâmetros nem retorna valor. No lugar de `?`, use `unwrap(valor)`, que falha se não houver o que
  extrair. Qualquer erro sem `catch` faz o teste falhar.
- Um arquivo `test_*.mini` roda mesmo sem blocos `test`, e então conta como um teste só.

Para conferir que uma função falha, guarde a mensagem do erro:

    test "desconto inválido" {
        let mensagem = ""
        try { desconto(1000, 101) } catch erro { mensagem = erro }
        assert(mensagem == "desconto inválido")
    }

Veja `examples/linguagem/testes.mini`.

## Nomes das funções da linguagem

Um programa não pode declarar funções com os nomes das funções da linguagem.
A exceção são as que chegaram depois da versão 2.9: `add`, `all`, `any`, `as_float`, `ceil`, `char_code`, `char_from_code`, `copy`, `count`, `delete_file`, `difference`, `fail`, `filter`,
`find`, `floor`, `from_json`, `insert`, `intersection`, `json_as_bool`, `json_as_float`, `json_as_list`, `json_keys`, `map`, `max`, `min`, `move_file`, `pow`, `random_float`, `random_int`, `random_item`,
`random_seed`, `read_line`, `reduce`, `regex_find`, `regex_find_all`, `regex_replace`, `regex_test`, `remove`, `repeat`, `replace`,
`reverse`, `round`, `set`, `shuffle`, `slice`, `sort`, `sort_by`,
`sum`, `to_json`, `union`, `unique`, `values` e `zip`. Se o programa declarar uma delas, vale a dele.
