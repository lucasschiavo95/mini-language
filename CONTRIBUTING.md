# Contribuir com o Mini

Consulte o [guia de contribuição](docs/contribuicao.md) e a
[arquitetura](docs/arquitetura.md) antes de alterar o runtime.

Na raiz do projeto, execute

    python -m unittest discover
    python -m tools.ci_verify

Mudanças no backend C também devem passar por
`python -m tools.run_native_tests`. Para mudanças de segurança, consulte
[segurança e isolamento](docs/seguranca.md).
