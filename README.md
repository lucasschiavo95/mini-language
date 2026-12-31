# Mini

[![CI](https://github.com/lucasschiavo95/mini-language/actions/workflows/ci.yml/badge.svg)](https://github.com/lucasschiavo95/mini-language/actions/workflows/ci.yml)
[![macOS](https://github.com/lucasschiavo95/mini-language/actions/workflows/macos.yml/badge.svg)](https://github.com/lucasschiavo95/mini-language/actions/workflows/macos.yml)
[![Licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-blue)](LICENSE)

Mini é uma linguagem de scripts para automação. Os tipos são verificados antes
da execução, e um script só acessa arquivos, rede ou processos que você permitir.

```mini
fn somar_vendas(caminho: string) -> Result[int, string] {
    let texto = try_read_text(caminho)?
    let linhas = parse_csv(texto)?
    let total = 0
    for linha in linhas {
        let valor = result_context(parse_int(linha[1]), "valor inválido")?
        total += valor
    }
    return Ok(total)
}

match somar_vendas("vendas.csv") {
    Ok(total) { print(total) }
    Err(erro) {
        eprint(erro)
        exit(1)
    }
}
```

O operador `?` devolve o erro a quem chamou a função. O `match` só é aceito
quando trata todos os casos.

## Instalação

Requer Python 3.10 ou superior e não tem outras dependências.

```bash
python -m pip install git+https://github.com/lucasschiavo95/mini-language
mini --version
```

Isso instala a versão em desenvolvimento. Os pacotes das versões publicadas
estão em [releases](https://github.com/lucasschiavo95/mini-language/releases).
Consulte [instalação](docs/instalacao.md) para usar um ambiente virtual.

## Primeiros passos

Salve como `ola.mini`

```mini
fn quadrado(n: int) -> int {
    return n * n
}
print(parallel_map("quadrado", [1, 2, 3, 4]))
```

e execute

```bash
mini run ola.mini
```

```text
[1, 4, 9, 16]
```

Se o programa chamar `quadrado("4")`, `mini check` aponta o erro sem executar nada

```text
Linha 4, coluna 16: esperado int, recebido string
  print(quadrado("4"))
                 ^^^
```

## Permissões

O acesso ao sistema é negado por padrão. Sem uma política, o exemplo das vendas
para na leitura do arquivo

```text
Erro: Linha 2, coluna 17: Permissão de leitura negada: vendas.csv; libere com --policy ou --unsafe
```

Para liberar só esse arquivo, crie `politica.json`

```json
{"read": ["vendas.csv"]}
```

```bash
mini --policy politica.json run vendas.mini
```

A política também controla escrita, hosts, comandos, bibliotecas C e variáveis
de ambiente. `--unsafe` libera tudo e serve apenas para código confiável.
A política não substitui o isolamento do sistema operacional. Para código de
terceiros, leia [segurança](docs/seguranca.md).

## Recursos

- Estruturas e enums com métodos e tipos genéricos, como `Pilha[int]`, módulos, `Option`, `Result` e `try`/`catch`
- Textos com valores formatados, como `$"{preco:.2}"`, e de várias linhas
- `match` com condições, como em `Some(n) if n > 10`, e verificação de casos esquecidos; `if let` e `while let` para um só caso
- Listas que se juntam com `+` e se separam com `let [a, b] = lista`
- Arquivos, processos, HTTP, CSV, JSON e datas na biblioteca padrão
- Tarefas e `parallel_map`, com limites de instruções, tarefas e tamanho de dados
- Pacotes com lockfile, hashes e assinaturas opcionais
- Bytecode verificado antes da execução
- Backend C para um [subconjunto da linguagem](docs/backend-c.md)
- Extensão do VS Code com diagnósticos, navegação e depuração

## Comandos

| Comando | O que faz |
| --- | --- |
| `mini run arquivo.mini` | Verifica os tipos e executa |
| `mini check arquivo.mini` | Verifica os tipos e avisa sobre falhas ignoradas e código sem efeito, sem executar |
| `mini fmt arquivo.mini` | Formata o código |
| `mini test` | Executa os blocos `test` e os arquivos `test_*.mini` |
| `mini repl` | Abre o modo interativo |
| `mini debug arquivo.mini` | Abre o depurador no terminal |
| `mini build arquivo.mini -o programa.mbc` | Gera bytecode |
| `mini --unsafe build arquivo.mini --native programa` | Gera um executável com o compilador C instalado |
| `mini init` e `mini pkg` | Criam projetos e gerenciam pacotes |

Sem instalar, use `python mini.py` no lugar de `mini` na pasta do projeto.

## Documentação

| Para | Consulte |
| --- | --- |
| Aprender a linguagem | [Linguagem](docs/linguagem.md) e [exemplos](examples/README.md) |
| Escrever scripts | [Automação e pacotes](docs/automacao.md) |
| Controlar permissões | [Segurança e isolamento](docs/seguranca.md) |
| Usar o editor e o depurador | [Ferramentas](docs/ferramentas.md) |
| Consultar as regras exatas | [Especificação](docs/especificacao.md) |
| Conhecer o código | [Arquitetura](docs/arquitetura.md) |
| Ver o que mudou | [Changelog](CHANGELOG.md) e [política de versões](docs/versoes.md) |

## Desenvolvimento

```bash
python -m unittest discover
```

A CI testa Windows, Linux e macOS com Python 3.10 a 3.13. Leia o
[guia de contribuição](CONTRIBUTING.md) antes de enviar uma alteração e
[SECURITY.md](SECURITY.md) para relatar uma vulnerabilidade.

Distribuído sob a [licença MIT](LICENSE).
