# Tipagem estática no Mini

O Mini usa inferência em declarações como `let idade = 20`. Funções exigem
tipos nos parâmetros e no retorno. Coleções precisam de elementos compatíveis.
O tipo `any` foi retirado. Use `json` para dados JSON externos e tipos
concretos para valores conhecidos.

## Conversões

As funções `to_int`, `to_float` e `to_string` retornam `Result`.

```mini
let entrada = "42"
let convertido = to_int(entrada)
if is_ok(convertido) {
    print(unwrap(convertido))
}
```

Conversões numéricas aceitam números ou strings decimais. A conversão para
inteiro exige um número integral e rejeita bool. A conversão para float rejeita
valores não finitos. A conversão para string aceita valores primitivos e
representa booleanos como `true` e `false`.

## Módulos e backend

As assinaturas dos módulos são verificadas pelo compilador. O backend C
ainda não suporta as novas conversões. Use a VM para executá-las.

    python -m unittest tests.test_static_typing -v
    python -m unittest discover
