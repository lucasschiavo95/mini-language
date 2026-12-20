# Relatórios

`benchmarks/` e `history/` guardam medições históricas versionadas.
Os tempos dependem da máquina e das condições de execução.

`python ci_verify.py` grava o relatório atual em `ci/ci-report.json`.
Os diretórios `ci/` e `logs/` são locais e ignorados pelo Git.
O GitHub Actions publica o relatório da execução como artefato.
