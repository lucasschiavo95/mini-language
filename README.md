# Mini 2.3

Mini é uma linguagem tipada para automação e scripts, com compilador,
máquina virtual e backend C parcial. Requer Python 3.10 ou superior.

## Começar

Na pasta do projeto

    python mini.py run examples/automacao/paralelo.mini
    python mini.py check examples/linguagem/exemplo.mini
    python mini.py repl

Para scripts que acessam o sistema, configure uma política de permissões.
O acesso é negado por padrão.

    python mini.py --policy politica.json run examples/automacao/backup.mini -- origem destino

Para instalar o comando global `mini`, consulte [instalação](docs/instalacao.md).
Para código local confiável, `--unsafe` libera acesso irrestrito.

## Documentação

- [Linguagem](docs/linguagem.md)
- [Especificação](docs/especificacao.md)
- [Automação e pacotes](docs/automacao.md)
- [Segurança e isolamento](docs/seguranca.md)
- [Backend C](docs/backend-c.md)
- [Arquitetura](docs/arquitetura.md)
- [Ferramentas, editor e testes](docs/ferramentas.md)
- [Contribuição](docs/contribuicao.md)
- [Política de versões e releases](docs/versoes.md)
- [Changelog](CHANGELOG.md)
- [Segurança](SECURITY.md)
- [Licença MIT](LICENSE)

Exemplos estão em [examples/](examples/README.md). Relatórios históricos
e saídas de validação ficam em [reports/](reports/README.md).

## Verificação

    python -m unittest discover
    python ci_verify.py

A CI cobre Windows, Linux e macOS. Recursos nativos exigem compilador C.
O backend C não aplica as políticas de execução da VM.
