# Regras de segurança e consistência

## Números

`int` usa o intervalo de −2⁶³ a 2⁶³−1. Operações fora desse intervalo geram
erro. `float` usa valores binários de 64 bits finitos. Divisão por zero e
resultados não finitos geram erro.

Operações aritméticas e comparações numéricas exigem operandos do mesmo tipo.
Use `to_float` ou `to_int` e trate o `Result` para converter explicitamente.
A divisão de inteiros retorna float e converte os operandos para float antes
da divisão, o que pode perder precisão em inteiros grandes.

## Constantes

```mini
const limite: int = 10
```

Uma constante não pode ser reatribuída no mesmo escopo. A proteção se aplica
ao vínculo. Listas e dicionários referenciados por uma constante continuam
mutáveis conforme seus tipos.

## Validação

    python -m unittest discover
    python -m tools.check_conformance
    python -m tools.audit_native_memory

A auditoria exige um compilador com AddressSanitizer. Em Linux, também solicita
UndefinedBehaviorSanitizer e detecção de vazamentos. Os limites da VM e suas
políticas não se aplicam ao executável nativo.
