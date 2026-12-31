# Política de versões

O Mini usa versões `MAJOR.MINOR.PATCH`. A versão do pacote
é definida apenas em `mini_runtime/__init__.py`.

- MAJOR permite mudanças incompatíveis na sintaxe, semântica ou CLI pública.
- MINOR adiciona recursos compatíveis com o contrato documentado.
- PATCH corrige defeitos preservando o contrato, salvo correções de segurança
  que exijam comportamento mais restritivo. Essas exceções devem ser descritas
  nas notas da versão.

O formato de bytecode tem versão independente. O runtime atual lê versões
1 a 23 e grava a versão 23. A leitura de um arquivo antigo não garante
compatibilidade com regras numéricas ou de segurança posteriores.
Novas instruções exigem incremento da versão do formato.

Os testes de compatibilidade incluem arquivos gerados pelas versões 1.2.0, 2.7.1,
2.9.0, 2.10.0, 2.11.0, 2.14.0, 2.15.0, 2.17.1, 2.19.0, 2.22.0, 2.23.0, 2.26.0, 2.27.1, 2.31.0, 2.33.0, 2.34.0,
2.35.0, 2.36.0, 2.37.0, 2.38.0, 2.39.0, 2.40.0, 2.41.0, 2.42.0, 2.43.0, 2.44.0, 2.45.0, 2.46.0, 2.47.0, 2.48.0, 2.49.0, 2.49.1, 2.50.0, 2.51.0, 2.52.0, 2.53.0, 2.54.0, 2.55.0 e 2.56.0, além de exemplos sintéticos do subconjunto comum.
Antes de cada release, acrescente casos reais de versões anteriores quando
houver mudanças no formato ou na semântica.

## Publicação

Atualize a versão, execute os testes e revise as notas da versão.
Após a CI de Windows e Linux aprovar um push em `main`, o fluxo publica a versão do pacote se
a tag correspondente ainda não existir. Também é possível disparar o fluxo
com uma tag `vMAJOR.MINOR.PATCH` correspondente à versão do pacote e a um
commit com a CI de `main` aprovada. O fluxo valida a instalação, gera wheel,
arquivo fonte e somas SHA-256 e cria uma release no GitHub.
O fluxo não publica no PyPI.

Para verificar a geração localmente

    python -m tools.build_release --tag vMAJOR.MINOR.PATCH

Os arquivos são gravados em `dist/`. Confira as somas antes de distribuir.

## Verificação de consistência e desempenho

    python -m tools.check_differential --cases 100 --seed 20261221
    python -m tools.check_differential --cases 100 --native
    python -m tools.bench_memory --repeat 3 --output memoria.json
    python -m tools.bench_memory --repeat 3 --baseline memoria.json --max-increase 20

A medição de memória registra alocações Python com `tracemalloc`. Ela não
mede RSS nem a memória de executáveis C. Compare relatórios no mesmo ambiente.
Para tempos, use `python -m tools.compare_benchmarks antes.json depois.json
--max-increase 20` com relatórios gerados por `python mini.py bench --output`.
Os limites são opcionais e devem considerar a variação da máquina.
