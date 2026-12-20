# Política de versões

O Mini usa versões `MAJOR.MINOR.PATCH`. A versão do pacote está em
`pyproject.toml` e `mini_build.py` e deve coincidir em ambos.

- MAJOR permite mudanças incompatíveis na sintaxe, semântica ou CLI pública.
- MINOR adiciona recursos compatíveis com o contrato documentado.
- PATCH corrige defeitos preservando o contrato, salvo correções de segurança
  que exijam comportamento mais restritivo. Essas exceções devem ser descritas
  nas notas da versão.

O formato de bytecode tem versão independente. O runtime atual lê versões
1, 2 e 3 e grava a versão 3. A leitura de um arquivo antigo não garante
compatibilidade com regras numéricas ou de segurança posteriores.
Novas instruções exigem incremento da versão do formato.

Os testes de compatibilidade incluem um arquivo gerado pelo compilador 1.2.0
e exemplos sintéticos do subconjunto comum.
Antes de cada release, acrescente casos reais de versões anteriores quando
houver mudanças no formato ou na semântica.

## Publicação

Atualize as versões, execute os testes e revise as notas da versão.
Uma tag `vMAJOR.MINOR.PATCH` dispara o fluxo de release. A tag precisa
corresponder à versão do pacote. O fluxo valida a instalação, gera wheel,
arquivo fonte e somas SHA-256 e cria uma release no GitHub.
O fluxo não publica no PyPI.

Para verificar a geração localmente

    python -m tools.build_release --tag v2.1.0

Os arquivos são gravados em `dist/`. Confira as somas antes de distribuir.
