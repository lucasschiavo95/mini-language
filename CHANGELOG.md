# Alterações do Mini

## 2.57.0

- Uma tupla de `int`, `bool`, `string` ou outras tuplas assim serve de chave de dicionário e de valor de conjunto, como em
  `dict[(int, int), string]` e `set[(string, int)]`, na VM e em C. `for (x, y), valor in mapa` separa a chave.
- Uma função pode chamar a si mesma até 3000 vezes, e não 200. Quem precisa do limite antigo usa `--max-depth 200`. No Python
  3.10, o limite continua em 200.
- Uma lista encadeada com milhares de nós pode ser comparada, mostrada e mudada na VM. Antes, dava "Limite de recursão atingido".
- Em C, uma recursão sem fim para com `Limite de chamadas atingido` e a linha. Antes, o executável caía sem dizer nada.
- Os executáveis são compilados com `-O2`, e os números de funções sem `try` ficam em registradores. Um laço de contas roda 4
  vezes mais rápido que antes.
- Na VM, um programa começa 20% mais rápido, contar em um dicionário leva um terço do tempo, e chamadas de funções, `map` e
  `sort_by` levam cerca de um quarto a menos.
- Novos avisos, que não impedem a execução: um comando que nunca é executado, uma variável local que nada lê, uma função `main`
  que ninguém chama e um tipo que nenhum valor pode ter.
- O código aceita cerca de 240 `else if` seguidos, e não 61, e contas com cerca de 490 partes, e não 126.
- Os erros de tipo apontam para o tipo, e não para o começo do comando. Há dicas novas para `1 < x < 3`, `if x = 1`, `x := 1`,
  `f"..."`, `int[]`, `x as float`, `print "a"`, `for i = 0; ...` e para um nome solto em `match`.
- Em C, `unwrap` mostra o erro também quando ele é uma estrutura, um enum ou uma lista.
- Um erro com a mensagem vazia, `fail("")`, chega vazio ao `catch`. Antes, chegava com a linha na frente quando passava por uma função.

## 2.56.0

- Uma falha ignorada gera um aviso. Em `delete_file("nada.txt")`, um `Err` que ninguém olha passava em silêncio. Agora
  `mini run`, `mini check`, `mini build` e o editor mostram onde isso acontece, e o programa continua rodando. O aviso sai na
  saída de erros e não muda o código de saída. Vale para qualquer função que retorna `Result`, inclusive as do programa.
- `let _ = valor` ignora o valor de propósito e pode se repetir. Antes, a segunda vez dava "variável já declarada".
  `_` não guarda o valor, então um programa que declara `let _ = valor` e depois lê `_` precisa dar um nome à variável.

## 2.55.0

- `true` e `false` saem sempre em minúsculas: `print([true])` mostra `[true]`, `print(Some(true))` mostra `Some(true)`, e o
  mesmo vale para campos, tuplas, erros e o depurador, na VM e em C. Antes, dentro de outro valor saía `True` ou `False`,
  e só o valor sozinho saía certo. Um programa que lê esse texto precisa ser ajustado.
- Chamadas de métodos, funções anônimas e funções que recebem estruturas, enums, listas ou tuplas são de 10 a 25% mais rápidas na VM.
- As sugestões reconhecem palavras trocadas: `text_split` sugere `split_text`. Também há dicas para `file_read`, `parse_date`
  e outros nomes de datas e arquivos, para `cond ? a : b`, para `for (let i = 0; ...)` e para `let {a, b} = valor`.
- O erro de uma chave que não pode ser usada em dicionário ou conjunto diz qual é o tipo e, para uma tupla, o que escrever no lugar.
- O que o backend C não aceita, como `parallel_map` e `spawn`, é indicado com a linha e a coluna.
- As mensagens concordam com o número, como em `P espera 1 campo`.

## 2.54.0

- Os laços e as funções que se repetem rodam de 2 a 20 vezes mais rápido na VM. Um laço de um milhão de voltas, que
  levava de 4 a 5 segundos, leva cerca de 0,3. O resultado e os erros são os mesmos, mas a linha indicada quando o
  limite de instruções é atingido pode ser a do início do laço.
- Isso inclui os laços com `try`, `catch` e `finally`. Só um `finally` com `break`, `continue` ou `return` continua na velocidade de antes.
- O limite padrão de instruções passa de 10 para 50 milhões, e `range` aceita até 1 milhão de elementos, também em C.
  Antes, eram 100.000. `--max-steps` e `--max-range` mudam os dois na VM.

## 2.53.0

- As falhas de arquivos, programas e rede são explicadas em português, com o mesmo texto na VM e no C,
  como em `Arquivo ou pasta não existe: nada.txt`. Antes, vinha o texto do sistema em inglês. Um programa que procura
  o texto antigo na mensagem precisa ser ajustado.
- `parse_csv` também explica em português o que está errado no texto.
- Uma permissão negada diz o que foi pedido e como liberar: `Permissão de leitura negada: vendas.csv; libere com --policy ou --unsafe`.
- `run_process` sem permissão para o programa, como as outras funções. Antes, retornava `Err`.
- `split_text` com um separador vazio para o programa, como `replace`. Antes, retornava `Err`.
- A documentação diz quando uma função retorna `Err` e quando ela para o programa.

## 2.52.0

- `from_json(texto)` lê um JSON direto para uma estrutura, como em `let lido: Result[Pedido, string] = from_json(texto)`. Também aceita um valor `json` e lê listas, dicionários e tipos básicos.
- O tipo vem do contexto, inclusive em `unwrap(from_json(texto))`, `value_or(from_json(texto), padrao)` e `from_json(texto)?`.
- Um campo que falta usa o valor padrão da estrutura, ou `Nothing` se for `Option`. O erro diz o caminho, como em `itens[2].preco: esperado float, recebido string`.
- Uma função anônima com `=>` passa o tipo esperado do resultado para a chamada que ela faz.
- O exemplo `examples/integracao/pedidos.mini` usa `from_json`.

## 2.51.0

- `json_stringify` aceita estruturas e `Option`. Uma estrutura vira um objeto, e `Nothing` vira `null`.
- Um literal escrito onde o programa espera `json` pode misturar tipos, como em `let t: json = {"titulo": "x", "feita": true}`.
- `to_json(valor)` converte um valor para `json`.
- O erro de um valor que não vira JSON diz qual tipo é recusado e o que usar no lugar.
- `json_stringify` recusa um valor com mais de 500 níveis, o mesmo limite de `json_parse`, que não conseguiria ler o texto.
- O exemplo `examples/integracao/exportar.mini` lê um CSV e grava um JSON.

## 2.50.0

- `move_file(origem, destino)` move um arquivo ou muda o nome dele, também para outro disco. Nunca substitui um arquivo que já existe.
- `delete_file(caminho)` apaga um arquivo. Não apaga pastas e, de um link, apaga só o link.
- As duas retornam `Result`, seguem a política de permissões e funcionam no backend C.
- O exemplo `examples/automacao/organizar.mini` separa os arquivos de uma pasta pela extensão.

## 2.49.1

- A mensagem de um `int` no lugar de um `float` ensina a correção mais simples: `escreva 1.0` para um número escrito no programa
  e `use as_float(...)` para os outros valores. Antes, ela sugeria `to_float`, que exige tratar um `Result`.

## 2.49.0

- `run_process` também funciona no backend C, com os resultados, os limites e as mensagens de erro da VM. Como na VM, o programa
  não lê a entrada do Mini, e os programas que ele deixou abertos são encerrados.
- `run_process` com um nome de programa vazio retorna `Err(Comando vazio)`. Antes, a mensagem vinha do sistema.

## 2.48.0

- `now_utc`, `date_add_days`, `date_diff_seconds`, `log_info`, `log_warn`, `log_error` e `env` também funcionam no backend C, com os
  resultados e as mensagens de erro da VM.
- As funções de datas leem os mesmos formatos em todas as versões do Python, e a documentação diz quais são. Antes, por exemplo,
  o Python 3.10 recusava `20260131` e `2026-01-31T10:20:30.5`.
- Os erros de datas estão em português e mostram o texto recebido.
- As funções de datas recusam textos malformados que algumas versões do Python aceitavam, como `2026-01-31x10:20`.
- `env` dá um erro claro para uma variável que não está em UTF-8, que antes interrompia o programa ao ser impressa.

## 2.47.0

- `json_as_list` lê uma lista de um JSON, para percorrer com `for`, e `json_keys` dá os nomes dos campos de um objeto.
- `json_as_float` e `json_as_bool` leem os outros valores. `json_as_float` também aceita um número sem casas decimais, como `8`.
- As quatro funções retornam `Option`, como `json_as_int`, e também funcionam no backend C. Um programa que já declara uma
  função com um desses nomes continua usando a dele.
- O exemplo `pedidos.mini` soma os valores de um arquivo JSON.

## 2.46.0

- `json_parse`, `json_stringify`, `json_get`, `json_as_string`, `json_as_int` e o tipo `json` também funcionam no backend C, com os
  resultados e as mensagens de erro da VM. Os inteiros de um JSON mantêm todos os dígitos, mesmo fora de 64 bits.
- As mensagens de erro de `json_parse` estão em português, com a linha e a coluna, e são as mesmas em todas as versões do Python.
- `json_stringify` aceita `json` dentro de listas e dicionários, que antes davam erro ao executar.
- Uma lista ou estrutura com `json` é impressa com o texto do JSON, e não mais com `JsonValue(value=...)`.
- `json_parse` retorna `Err` para um texto com metade de um caractere Unicode, como `"\ud800"`, que antes interrompia o programa ao
  ser impresso, e para um JSON com mais de 500 níveis. O limite antes dependia da versão do Python.
- Em um JSON, `true` não é mais igual a `1`, nem `false` a `0`.
- `starts_with` em C não percorre mais o texto inteiro.

## 2.45.0

- `list_dir`, `make_dir`, `copy_file`, `glob_files`, `join_path`, `path_name`, `path_parent`, `write_text_atomic` e `cwd` também
  funcionam no backend C, com os resultados e as mensagens de erro da VM. Os exemplos `backup.mini`, `inventario.mini` e
  `opcoes.mini` já viram executáveis.
- Os erros de `write_text_atomic` mostram o caminho que o programa passou, e não o do arquivo temporário.
- `copy_file` sem política dá as mesmas mensagens em todos os sistemas e versões do Python, em português quando a origem e o destino
  são o mesmo arquivo ou a pasta de destino não existe.

## 2.44.0

- `args`, `exit`, `eprint`, `parse_options`, `has_flag` e `options_help` também funcionam no backend C: um executável recebe
  argumentos da linha de comando, escreve na saída de erro e termina com um código. Como na VM, `exit` executa os blocos `finally`
  e não passa por `catch`.

## 2.43.0

- `upper`, `lower`, `read_text`, `try_read_text`, `write_text`, `file_exists` e `file_is_file` também funcionam no backend C, com os
  resultados e as mensagens de erro da VM. O executável acessa os arquivos sem a política da VM.
- Ler um arquivo que não está em UTF-8 dá a mensagem "O arquivo não está em UTF-8", no lugar da mensagem em inglês do Python.
- `file_exists` e `file_is_file` retornam `false` quando o sistema não deixa consultar o caminho, em todas as versões do Python.

## 2.42.0

- `regex_test`, `regex_find`, `regex_find_all` e `regex_replace` também funcionam no backend C, com os resultados e as mensagens de
  erro da VM. O motor só entra no executável de um programa que usa uma delas.

## 2.41.0

- `parse_int(texto, base)` lê um inteiro em outra base, de 2 a 36: `parse_int("ff8800", 16)`. Na base 16, o texto pode começar com
  `0x`; na 8, com `0o`; e na 2, com `0b`. Sem a base, nada muda.
- `hex(n)`, `bin(n)` e `oct(n)`, que não existem, agora sugerem o formato equivalente, como `$"{numero:x}"`.
- `parse_int` e `to_int` aceitam um número com mais de 4.300 zeros à esquerda, que dava uma mensagem em inglês.

## 2.40.0

- Operadores de bits para `int`: `&`, `|`, `^`, `~`, `<<` e `>>`, e as atribuições `&=`, `|=`, `^=`, `<<=` e `>>=`. Eles vêm
  antes das comparações, então `valor & LER != 0` dispensa parênteses.
- Números em hexadecimal, binário e octal: `0xFF`, `0b1010` e `0o17`.
- `{valor:x}`, `{valor:X}`, `{valor:b}` e `{valor:o}` mostram um `int` nessas bases, e `{valor:02x}` completa com zeros.
- `&&` e `||` continuam recusados, com a sugestão de usar `and` e `or`.
- O formato do bytecode é a versão 23. As anteriores continuam sendo lidas.

## 2.39.0

- Separador de milhar nos textos: `$"{valor:.,2}"` mostra `1.234.567,50`, e `$"{valor:,.2}"` mostra `1,234,567.50`. O primeiro
  sinal separa os milhares, e o segundo vem antes das casas decimais.
- `{valor:.}` e `{valor:,}` só separam os milhares, também de um `int`, e `{valor:,2}` só troca o ponto decimal por vírgula.
- O formato do bytecode é a versão 22. As anteriores continuam sendo lidas.

## 2.38.0

- Um `for` entre chaves cria um dicionário: `{a.nome: a.nota for a in alunos if a.nota >= 7.0}`. Ele aceita o mesmo que o `for`
  entre colchetes. Uma chave repetida fica com o último valor.
- `{x for x in xs}` é recusado com uma mensagem que mostra como criar um conjunto.
- O formato do bytecode é a versão 21. As anteriores continuam sendo lidas.

## 2.37.0

- Um `for` entre colchetes cria uma lista: `[a.nome for a in alunos if a.nota >= 7.0]`. Ele aceita as mesmas formas do comando
  `for`, mais de um `if` e mais de um `for`.
- O formato do bytecode é a versão 20. As anteriores continuam sendo lidas.

## 2.36.0

- Um laço pode ter um nome, para `break` e `continue` agirem nele de dentro de outro laço: em
  `linhas: for linha in tabela { ... }`, `break linhas` sai dos dois, e `continue linhas` vai para a próxima linha.
- O editor encontra e renomeia o nome de um laço.
- O formato do bytecode é a versão 19. As anteriores continuam sendo lidas.
- Correção no backend C: um `break` ou `continue` dentro de `finally` agia no laço errado quando a saída vinha de um laço
  dentro do `try`, como em `for a in x { try { for b in y { return b } } finally { break } }`.

## 2.35.0

- `sort_by` aceita uma função que retorna uma tupla, para ordenar por mais de um critério: em
  `sort_by(alunos, fn(a) => (a.turma, a.nome))`, o nome decide quando a turma empata.
- `sort`, `min`, `max`, `unique`, `<`, `<=`, `>` e `>=` também aceitam tuplas de `int`, `float`, `string` e outras tuplas com
  eles, como em `(2, 9, 1) < (2, 10, 0)`.
- O formato do bytecode é a versão 18. As anteriores continuam sendo lidas.

## 2.34.0

- Tuplas: `("Ana", 30)` leva juntos de 2 a 8 valores de tipos diferentes, com o tipo `(string, int)`. Uma função pode
  devolver mais de um valor, como em `return (quociente, resto)`, sem precisar de uma estrutura.
- `let (a, b) = tupla`, `for (a, b) in lista` e os casos do `match` separam os valores, `(a, b) = (b, a)` troca duas
  variáveis e `pessoa[0]` lê um valor. Uma tupla não muda depois de criada.
- `zip(nomes, notas)` junta duas listas em uma lista de tuplas, para percorrer as duas ao mesmo tempo. Uma função do programa
  com o nome `zip` continua valendo no lugar da nova.
- O formato do bytecode é a versão 17. As anteriores continuam sendo lidas.

## 2.33.0

- Blocos de teste: `test "soma" { assert(soma(2, 2) == 4) }` fica no mesmo arquivo da função, em um programa ou módulo.
  `mini test` executa cada bloco com sua própria cópia das variáveis. `mini run`, `mini build` e o backend C os ignoram.
- `mini test` aceita uma pasta ou um arquivo. Quando `assert(a == b)` falha, o relatório mostra o trecho e os dois valores.
- O relatório de `mini test` conta testes em vez de arquivos: `3/3 testes passaram`. Os arquivos `test_*.mini` continuam
  valendo.
- `test` continua disponível como nome de variáveis, funções e tipos.

## 2.32.0

- Conjuntos: `let vistos = set([3, 1, 3])` guarda valores `int`, `bool` ou `string` sem repetição, com o tipo `set[int]`.
  `add` e `remove` dizem se o conjunto mudou, e `in`, `len`, `for`, `==`, `copy` e `values` também os aceitam.
- `union`, `intersection` e `difference` combinam dois conjuntos.
- Uma função do programa com o nome `add`, `set` ou outro desses continua valendo no lugar da nova. Uma `struct` ou um `enum`
  não pode mais se chamar `set`.
- Em C, um dicionário criado vazio dentro de uma lista ou de um `if`, como em `[{}, {"a": 1}]`, voltou a encontrar as chaves
  de texto guardadas nele. Antes, `in` e `get` podiam não achá-las.
- `remove` ficou rápido em dicionários grandes. Tirar 100 mil chaves e pôr outras levava 20 segundos na VM e agora leva 2.
  Em C, tirar 60 mil chaves levava 35 segundos e agora é imediato.
- Em C, uma função genérica que usaria como chave um valor de outro tipo é recusada, em vez de dar um resultado errado.
- O formato do bytecode é a versão 16. As anteriores continuam sendo lidas.

## 2.31.1

- Passar, devolver ou guardar uma lista ou um dicionário leva o mesmo tempo com qualquer tamanho. Antes, a VM conferia de
  novo o tipo de cada elemento, embora o verificador já o tivesse provado.
- `append`, `insert` e a troca de um elemento também não percorrem mais as outras listas do programa.
- O modo dinâmico de `main.py` e o bytecode de versões anteriores à 2.28 continuam com a conferência em execução.

## 2.31.0

- `if let Some(x) = valor { ... } else { ... }` roda o bloco se o valor servir no caso, e `while let` repete enquanto
  servir, como em `while let Some(linha) = read_line() { ... }`.
- `type Notas = dict[string, list[float]]` dá outro nome a um tipo, também para quem importa o módulo.
- `min` e `max` aceitam uma lista e também textos.
- Novas funções `unique`, `repeat`, `count`, `char_code` e `char_from_code`, também em C. Uma função do programa com um
  desses nomes continua valendo no lugar da nova.
- O erro de um caso como `if let x = busca` diz como escrever `Some(x)`.

## 2.30.1

- `main.py` diz quais opções de saída não podem ser usadas juntas.
- O código foi reorganizado, sem mudança na linguagem.

## 2.30.0

- As opções de um caso do `match` podem dar os mesmos nomes a valores, como em `Saque(v), Envio(_, v) { ... }`.
- Os erros dizem o que escrever no lugar do que outras linguagens têm, como `elif`, `null`, `i++`, `0..3` ou
  `Ponto { x: 1 }`.
- O limite padrão de instruções passou de 100 mil para 10 milhões, também no depurador. `--max-steps 100000` volta ao
  anterior.
- O erro do limite de instruções mostra o limite e como mudá-lo.
- Um programa que esgota a memória termina com um erro, sem o traceback do Python.

## 2.29.0

- Um caso do `match` pode ter outros dentro, como `Some(Circulo(Ponto(0, y), raio))`, e também aceita estruturas.
- Um caso aceita faixas de inteiros, como `1..5`, com os dois extremos.
- `copy(conta, saldo: 10)` cria uma cópia de uma estrutura com campos trocados. `copy` também copia listas e dicionários.
- O `match` recusa um caso que nunca seria escolhido e mostra por inteiro o que falta, como `Some(false)`.
- Dentro de um caso, um nome igual ao de uma variante do enum daquele lugar agora é a variante, e não um nome novo.
- Uma função pode terminar com um `while true` sem `break`, sem precisar de um `return` depois.
- O erro de usar um `Option` ou `Result` sem abri-lo diz como obter o valor.

## 2.28.0

- Um caso do `match` pode ter uma condição, como em `Some(n) if n > 10 { ... }`.
- `?` também aceita `Option`: extrai o valor de um `Some` ou retorna `Nothing` da função.
- Novas funções `sum`, `any` e `all` para listas, e `read_line` para ler o que a pessoa digita ou a saída de outro programa.
- Em C, `parse_int` e `parse_float` são aceitos.
- O formato do bytecode é a versão 15. As anteriores continuam sendo lidas.

## 2.27.1

- Depois de um ponto, o editor oferece os campos e métodos pelo tipo do que vem antes, como em `notas[0].`, na variável
  de um `for` ou no resultado de uma função, inclusive com tipos de módulos.
- Os erros dos programas em C têm os textos e as posições da VM, como em `Linha 3, coluna 9: divisão por zero`.
- Um produto muito grande dá o mesmo erro que qualquer resultado fora de 64 bits.

## 2.27.0

- `let Nota(nome, valor) = nota` cria uma variável para cada campo de uma estrutura, também com `const` e em
  `for Nota(nome, valor) in notas`.
- O formato do bytecode é a versão 14. As anteriores continuam sendo lidas.

## 2.26.0

- `for [a, b] in listas` separa cada elemento em variáveis, e `for i, [a, b] in listas` também dá a posição ou a chave.

## 2.25.0

- O valor padrão de um parâmetro ou campo pode usar constantes, inclusive de módulos, como em
  `fn buscar(limite: int = LIMITE)`. A constante precisa ter número, texto, `bool`, função ou variante.
- O erro de um valor padrão com uma variável sugere declará-la com `const`.

## 2.24.0

- `struct` e `enum` podem ser genéricos, como em `struct Pilha[T] { itens: list[T] = [] }`, usado como `Pilha[int]`.
- O erro de um tipo incompleto mostra como escrevê-lo, como em `let xs: list[int]`.
- Em C, `print([])`, `[] == []`, `map([], funcao)` e chamadas de funções genéricas que não informam o tipo passam a
  funcionar. Uma função genérica que chama a si mesma com tipos cada vez maiores gera um erro em vez de não terminar.
- `let [a, b]: Frozen = valor` gera um erro comum em vez de um erro interno.
- O formato do bytecode é a versão 13. As anteriores continuam sendo lidas.

## 2.23.0

- `struct` e `enum` podem ter métodos, como em `conta.depositar(10)`. O primeiro parâmetro, sem tipo, recebe o
  valor antes do ponto.
- O erro de um método que não existe aponta para o nome dele e sugere um parecido, ou a função a usar.
- O editor completa os campos e métodos depois do ponto.
- A verificação e a geração de C de chamadas encadeadas, como `a.f(1).f(2).f(3)`, não ficam mais lentas a cada uma.
- O formato do bytecode é a versão 12. As anteriores continuam sendo lidas.

## 2.22.0

- `pow(base, expoente)` calcula potências de `int` e de `float`.
- `random_int`, `random_float`, `random_item` e `shuffle` sorteiam valores, e `random_seed` repete os mesmos
  sorteios, iguais na VM e em C.
- `regex_test`, `regex_find`, `regex_find_all` e `regex_replace` usam expressões regulares. O tempo da busca não
  explode com nenhuma expressão e conta no limite de instruções. Uma expressão inválida escrita no código é
  apontada antes de o programa rodar.
- O erro de escape inválido em uma string diz como escrever uma barra invertida.

## 2.21.0

- `if` e `match` podem ser usados como valores, como em `let nivel = if nota >= 7.0 { "alto" } else { "baixo" }`.
  O resultado é o último valor do bloco executado.
- `match` aceita um valor que começa com parênteses ou colchetes e continua, como em `match (a + b) % 2 { ... }`
  e `match [1, 2][i] { ... }`.

## 2.20.1

- A VM executa laços, contas, chamadas e mudanças em listas mais rápido, com os mesmos resultados, limites e
  erros.
- O erro de uma lista com elementos de tipos diferentes mostra esses tipos, e não só o do primeiro.
- O editor conhece o tipo de uma lista escrita no código, inclusive em `let [a, b] = [...]`.

## 2.20.0

- `+` junta duas listas em uma nova, e `+=` faz o mesmo com a variável à esquerda.
- `let [a, b] = lista` declara uma variável para cada elemento, com `_` para ignorar um deles. Sem `let`, a
  forma muda variáveis, índices e campos, e `[a, b] = [b, a]` troca os valores.
- O formato do bytecode passa para a versão 11. Arquivos das versões anteriores continuam aceitos.

## 2.19.0

- Os valores em `$"..."` aceitam um formato, como `{preco:.2}` para duas casas decimais, `{nome:10}` e
  `{valor:>8}` para largura e alinhamento e `{n:05}` para completar com zeros.
- Textos de várias linhas ficam entre `"""`, com ou sem `$`. A indentação do código não entra no texto.
- O erro de um escape inválido aponta o escape, não o começo do texto.

## 2.18.0

- Módulos podem ter constantes, como `const taxa = 2`, usadas como `modulo.taxa`.
- `import modulo as apelido` dá outro nome ao módulo no arquivo que o importa.
- Um módulo não acessa mais as variáveis, funções e tipos do programa que o importa. Antes, uma função
  de módulo podia ler e alterar por engano uma variável do programa.
- Atribuir a algo de um módulo, como em `modulo.funcao += 1`, mostra um erro claro em vez de falhar por dentro.
- Os erros dentro de um módulo citam os nomes como estão escritos nele, e a falta de um `import` é
  apontada também para funções e constantes.
- O registro de pacotes aceita módulos com estruturas, enums e constantes.
- No editor, o que vem depois de `modulo.` é completado com os nomes do módulo, e constantes e apelidos
  podem ser localizados e renomeados em todos os arquivos.

## 2.17.1

- O editor localiza a declaração e os usos de funções `extern`.

## 2.17.0

- Listas, dicionários, chamadas, parâmetros, tipos e expressões entre parênteses podem ocupar várias
  linhas, e o último item pode ter vírgula.
- O erro de um parêntese, colchete ou chave sem fechar informa a linha em que ele foi aberto.
- `mini fmt` indenta também o conteúdo de parênteses e colchetes.

## 2.16.0

- Funções são valores: podem ficar em variáveis, coleções e campos, ser recebidas e retornadas.
  O tipo é escrito como `fn(int) -> int`.
- Funções anônimas, como `fn(n) => n + 1` e `fn(n: int) -> int { ... }`, que guardam o valor das
  variáveis em volta delas.
- Novas funções `map`, `filter`, `sort_by` e `reduce`. Programas que já declaram funções com esses
  nomes continuam usando as deles.
- `spawn` e `parallel_map` aceitam o nome da função sem aspas, inclusive de um módulo.
- O backend C e o editor aceitam funções como valores.
- O bytecode passa para a versão 10 e lê as anteriores.

## 2.15.0

- `for` com dois nomes, como em `for chave, valor in dicionario` e `for posicao, item in lista`.
- `//` divide inteiros e arredonda para baixo; há também `//=`.
- Fatias de listas e strings, como `lista[1:3]`, `lista[:2]` e `texto[-1:]`.
- Novas funções `insert`, `reverse`, `find`, `values`, `round`, `floor`, `ceil` e `as_float`.
  Programas que já declaram funções com esses nomes continuam usando as deles.
- O bytecode passa para a versão 9 e lê as anteriores.
- Corrige um erro interno do editor em parâmetros com valor padrão e sem tipo.

## 2.14.0

- Campos de estruturas podem ter valor padrão, como em `struct Conta { saldo: int = 0 }`.
- O erro de quantidade de campos diz quais faltam.

## 2.13.0

- Parâmetros de funções podem ter valor padrão, como em `fn saudar(nome: string = "mundo")`.
  O valor é criado de novo a cada chamada.
- O erro de quantidade de argumentos diz quais faltam.

## 2.12.0

- Módulos podem declarar `struct` e `enum`, usados como `geometria.Ponto(1, 2)`,
  `geometria.Forma.Vazia` e `list[geometria.Ponto]`.
- No editor, renomear e localizar campos, variantes e tipos alcança todos os arquivos
  do projeto e segue os tipos do verificador. Antes, um campo lido dentro de um laço
  ficava com o nome antigo.
- Recusa uma estrutura com o nome de uma função da linguagem usada por um módulo
  importado, que passava a chamar a estrutura.
- O bytecode passa para a versão 8. As versões 1 a 7 continuam legíveis.

## 2.11.0

- Adiciona `enum`, com variantes simples ou com campos, como `Pagamento.Pix("chave")`.
  `match` seleciona a variante, lê os campos e avisa quando falta uma.
- Mostra estruturas e variantes dentro de listas e dicionários como `[P(x=1)]` e
  `[Some(1)]`, em vez do formato interno do Python. O backend C passa a aceitar essa
  impressão e a de estruturas que contêm o próprio tipo.
- Corrige a compilação em C de estruturas com nomes como `alloc` e `bucket`.
- Corrige a renomeação no editor de estruturas usadas em dicionários, que alterava o
  mesmo lugar duas vezes.
- O bytecode passa para a versão 7. As versões 1 a 6 continuam legíveis.

## 2.10.0

- Adiciona `+=`, `-=`, `*=`, `/=` e `%=` e a troca de campos, como em `conta.saldo += 5`.
- Adiciona strings com valores, como em `$"{nome}: {total}"`.
- Adiciona `in` e `not in` e a comparação de strings com `<`, `<=`, `>` e `>=`.
- Funções podem não retornar valor. Basta omitir `->`.
- Adiciona `fail`, `sort`, `slice`, `remove`, `replace`, `min`, `max` e o passo de `range`.
  Um programa que já declara uma função com um desses nomes continua usando a dele.
- Aceita números como `1_000` e `1e3`.
- Explica melhor os erros de quem vem de outras linguagens, como `&&` e `lista.append(x)`.
- Corrige `mini build --native` e `--emit-c`, que recusavam programas com números negativos.
- O backend C passa a recusar um valor que contém a si mesmo, como a VM.
- O bytecode passa para a versão 6. As versões 1 a 5 continuam legíveis.

## 2.9.0

- Adiciona `match`, para constantes e para as variantes de `Option` e `Result`, na VM e no
  backend C. O verificador recusa um `match` que não trate todos os casos.
- Adiciona `else if`.
- Funções genéricas aceitam listas e dicionários literais, como em `f([1, 2])`.
- O modo interativo mostra o valor de uma expressão.
- Corrige os exemplos `recursos.mini` e `tipagem.mini`, que o verificador recusava.

## 2.8.0

- Adiciona o operador `%`, o resto da divisão, para `int` e `float`, na VM e no backend C.
  O sinal acompanha o divisor: `-1 % 5` é `4`.
- O bytecode passa à versão 5; arquivos das versões 1 a 4 continuam sendo lidos.

## 2.7.1

- `import`, `struct` ou `extern` dentro de um bloco mostra um erro com posição, em vez de uma
  falha interna que também encerrava o servidor do editor.
- Um pedido malformado deixa de encerrar o servidor do editor e o depurador.
- O modo interativo numera as linhas a partir de cada entrada e mostra o trecho com erro.
- Módulos ausentes, circulares ou inválidos indicam a linha do `import`.
- Erros de operador citam os tipos, como em `< não aceita int e string`.
- `print` de uma tarefa mostra `Task[int]`, e não o endereço de um objeto interno.
- `tools.fuzz` altera programas reais e percorre verificador e compilador.

## 2.7.0

- `mini build` aceita `--emit-c` e `--native`, com `--unsafe`, para gerar C ou um executável.
- `mini fmt` recusa bytecode, que antes era regravado, e só grava o arquivo quando algo muda.
- `mini fmt` aceita separadores de linha Unicode dentro de strings e mantém a quebra de linha
  do arquivo; `mini fmt --check` reprovava todo arquivo com CRLF.
- Salvar bytecode exige a extensão `.mbc`; com outra, o arquivo não podia ser executado.
- Erros de arquivo ausente, diretório, permissão e codificação aparecem em português.
- Erros em linhas muito longas mostram só o trecho ao redor da falha.
- `mini registry --help` mostra a ajuda do registro.

## 2.6.1

- Atualizações de listas e dicionários ficam mais rápidas.
- Separa escopos, validação de mutações e erros da VM em módulos próprios.
- Define a versão do pacote em um único arquivo.
- Agrupa os testes por assunto, na mesma estrutura de `mini_runtime`.

## 2.6.0

- Organiza `mini_runtime` em pacotes por assunto: `bytecode`, `native`,
  `packages`, `editor`, `runtime/files`, `runtime/policy` e `runtime/processes`.
  Código Python que importa módulos internos precisa usar os novos caminhos.
- Remove da raiz os atalhos `bench.py`, `bytecode.py`, `ci_verify.py`,
  `compiler.py`, `fuzz.py`, `parser.py`, `sandbox_run.py`, `sandbox_smoke.py`,
  `typesystem.py` e `vm.py`. Use `mini bench` ou `python -m tools.NOME`.
- Remove `publicar_mini.py`, substituído pela publicação automática.
- Reúne em `sandbox/` os arquivos do contêiner.
- `python -m mini_runtime` executa a CLI.
- O pacote fonte inclui todos os arquivos usados pelos testes.
- Reescreve o README com instalação, exemplos e permissões.

## 2.5.0

Correções

- `write_text_atomic`, `mini.json` e `mini.lock` mantêm as permissões do arquivo.
  Antes, o arquivo ficava legível só para o dono.
- `run_process` não entrega a entrada do Mini ao programa executado em Linux e
  macOS, como já ocorria no Windows. O programa consumia a entrada do script
  ou as mensagens do depurador.
- `mini build`, `-o`, `--emit-c` e `--native` recusam gravar sobre o código fonte.
- `exit(código)` em uma tarefa encerra o programa com o código em `join_task`.
- `parse_int` e `parse_float` seguem as regras de `to_int` e `to_float`. Textos
  como `"1_000"` ou com algarismos de outros alfabetos agora retornam `Err`.
- `json_parse` retorna `Err` para números que não cabem em float, como `1e999`.
- Links simbólicos em ciclo geram um erro do Mini com uma política ativa.
- A pilha de chamadas de uma recursão profunda mostra só o início e o fim.
- No REPL, Ctrl+C durante a execução volta à entrada e mantém o estado.
- `write_text` grava as mesmas quebras de linha no Windows com e sem política.
- A instalação interrompida de um pacote não deixa arquivos incompletos.
- O registro responde a cabeçalhos com caracteres não ASCII em vez de cair.
- A extensão do VS Code se recupera de mensagens inválidas e da falta do servidor.

Melhorias

- A extensão do VS Code encontra referências e destaca `try`, `catch`,
  `finally`, `extern`, `from`, `as`, `Frozen` e `json`.
- Remove `tools.profile_performance` e `tools.bench_budget`, que comparavam a VM
  com implementações antigas.

## 2.4.0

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
