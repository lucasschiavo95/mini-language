# Características do Mini

O Mini é uma linguagem de scripts orientada à automação, com sintaxe textual
e execução por máquina virtual. O compilador também pode gerar código C para
um subconjunto da linguagem.

## Linguagem

| Característica | Funcionamento |
| --- | --- |
| Tipagem | Estática com inferência e anotações explícitas. A interface de baixo nível também oferece execução dinâmica. |
| Valores | `int`, `float`, `bool`, `string` e valores JSON na VM. |
| Coleções | Listas e dicionários com índices, mutação e tipos de elementos verificados no modo estático. |
| Estruturas | Tipos nominais declarados com `struct`, campos nomeados e acesso por ponto. |
| Funções | Declarações com `fn`, parâmetros, retorno, argumentos nomeados e genéricos inferidos. |
| Controle de fluxo | `if`, `else`, `while`, `for`, `break`, `continue` e `return`. |
| Erros | `try`, `catch`, `finally`, além de `Option[T]` e `Result[T, E]` com variantes. |
| Módulos | `import` para arquivos e pacotes locais, com resolução de dependências. |
| Concorrência | Tarefas com `spawn`, `join_task`, `cancel_task` e `parallel_map` na VM. |

## Automação e ferramentas

- A biblioteca da VM oferece operações de arquivos, caminhos, processos,
  ambiente, HTTP, JSON, texto e matemática.
- A declaração `extern` permite chamar funções C com assinaturas primitivas.
- A CLI inclui verificação de tipos, formatação, REPL, compilação para
  bytecode, cache incremental e ferramentas de pacotes.
- Há servidor LSP e adaptador de depuração para integração com VS Code.
- Políticas e limites de execução da VM podem restringir operações e consumo.

## Exemplo

```mini
fn identidade[T](valor: T) -> T {
    return valor
}

let resultado: Result[int, string] = parse_int("42")
if is_ok(resultado) {
    print(identidade(unwrap(resultado)))
} else {
    print(unwrap_err(resultado))
}
```

Execute com `python mini.py run exemplo.mini`.

## Limites atuais

O backend C oferece coleta de lixo e suporta parte dos tipos e operações.
Recursos de automação da VM e algumas operações com valores compostos ainda
não têm equivalente nativo. As políticas da VM não protegem executáveis C.
Consulte [GUIA_17.md](GUIA_17.md) para detalhes do backend e do depurador.
