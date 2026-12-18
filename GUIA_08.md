# Mini 0.8

## Laços

for percorre listas, strings e chaves de dicionários. A iteração usa uma cópia dos elementos existentes no início do laço.

    for numero in range(1, 5) {
        print(numero)
    }

range(fim) e range(inicio, fim) produzem listas de inteiros. O limite final é exclusivo. A lista pode conter até 100.000 elementos.

break encerra o laço mais próximo. continue avança para a próxima iteração. Ambos funcionam em for e while.

## Coleções mutáveis

Use append para adicionar um item à lista. Atribua por índice para alterar um item ou inserir uma chave no dicionário.

    let valores: list[int] = [1, 2]
    append(valores, 3)
    valores[0] = 10

    let contagem: dict[string, int] = {"ok": 0}
    contagem["ok"] = 1
    contagem["erro"] = 2

O verificador estático confere os tipos dos elementos. Na máquina virtual, alterações também verificam as anotações visíveis no escopo atual.

## Argumentos nomeados

Funções e construtores de estruturas aceitam argumentos pelo nome. Argumentos posicionais devem vir antes dos nomeados.

    fn soma(a: int, b: int) -> int {
        return a + b
    }
    print(soma(b: 2, a: 1))

Funções C declaradas com extern também aceitam nomes de parâmetros. Funções internas ainda recebem argumentos posicionais.

## Datas e logs

now_utc() retorna uma data ISO 8601 em UTC. date_add_days(data, dias) e date_diff_seconds(a, b) retornam Result. Datas sem fuso são interpretadas como UTC.

    let proxima_data: Result[string, string] = date_add_days("2026-01-01", 1)
    if is_ok(proxima_data) {
        log_info(unwrap(proxima_data))
    }

log_info, log_warn e log_error escrevem mensagens com horário UTC na saída de erro.

## Erros

Erros de execução incluem a posição no código e os nomes das chamadas que levaram à falha.

## Executar o exemplo

    python mini.py run automacao/lotes.mini

Os novos comandos funcionam na máquina virtual. O backend C ainda não gera código para coleções, for ou argumentos nomeados.



