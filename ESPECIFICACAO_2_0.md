# Contrato da linguagem Mini 2.0

Este documento registra as regras de compatibilidade da versão 2.0. A gramática
e os recursos estão descritos em [ESPECIFICACAO.md](ESPECIFICACAO.md).

## Regras verificáveis

- `int` é assinado de 64 bits. Overflow gera erro em execução.
- `float` é binário de 64 bits e deve ser finito. Divisão por zero gera erro.
- Operações numéricas exigem operandos do mesmo tipo. A divisão retorna float.
- `const` impede reatribuição do vínculo. `freeze` cria uma cópia imutável
  profunda de listas e dicionários de valores primitivos. `thaw` cria uma cópia
  mutável independente.
- A CLI nega acesso a arquivos, rede, processos, ambiente e FFI por padrão.
  `--policy` concede capacidades específicas. `--unsafe` libera acesso irrestrito.
- O backend C aceita um subconjunto da linguagem e não aplica as políticas da VM.
  A geração nativa exige `--unsafe`.

Alterações incompatíveis exigem uma nova versão da especificação e casos de
regressão. O formato de bytecode tem versionamento próprio. Arquivos antigos
podem falhar se violarem as regras numéricas atuais.

## Verificação

    python -m tools.check_spec
    python -m tools.check_conformance
    python -m unittest discover
