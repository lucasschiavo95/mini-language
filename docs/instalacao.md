# Instalação e distribuição

## Instalar a partir do código

Na pasta do projeto, execute

    python -m pip install .

Depois execute

    mini --version
    mini run examples/automacao/paralelo.mini

O comando usa o diretório atual para resolver caminhos. Se o comando não estiver no PATH, use o ambiente virtual abaixo ou consulte o diretório de scripts da instalação Python.

## Instalação isolada

    python -m venv .venv

No Windows

    .\.venv\Scripts\python.exe -m pip install .
    .\.venv\Scripts\mini.exe --version

No Linux ou macOS

    .venv/bin/python -m pip install .
    .venv/bin/mini --version

O instalador Python cria e usa um ambiente virtual por padrão.

    python install.py
    python install.py --venv CAMINHO

Use `python install.py --user` para instalar no ambiente de usuário quando o sistema permitir.
Algumas distribuições Linux exigem um ambiente virtual para instalar pacotes Python.

## Gerar e instalar o wheel

    python -m pip wheel . --no-deps --no-build-isolation -w dist
    python -m pip install CAMINHO_DO_WHEEL

O pacote é Python puro e usa apenas a biblioteca padrão. O backend de build também usa a biblioteca padrão.

## Atualizar e remover

Use python -m pip install --upgrade CAMINHO_DO_WHEEL para atualizar e python -m pip uninstall mini-script-runtime para remover.

O registro de módulos é opcional. Consulte [automação](automacao.md).


## Requisitos e compatibilidade

A VM requer Python 3.10 ou superior. A CI cobre Windows, Linux e macOS
com Python 3.10 a 3.13. O backend C exige um compilador C e depende da ABI
da plataforma. A interface FFI exige assinaturas compatíveis com a biblioteca.
O formato de bytecode é versionado. Consulte a [especificação](especificacao.md).
