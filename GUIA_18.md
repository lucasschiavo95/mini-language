# Qualidade e conformidade

## Comparar VM e C

    python -m tools.check_conformance

O comando compila uma coleção de programas e compara a saída com a VM.
Exige um compilador C. Os casos ficam em `tools/check_conformance.py`.
O backend C ainda não implementa toda a biblioteca de automação da VM.
Inteiros nativos têm 64 bits, enquanto a VM usa inteiros de precisão variável
sujeitos ao limite configurado. Programas fora do intervalo podem divergir.

## Tipos e biblioteca

Chaves de dicionário aceitam string, int ou bool. A verificação de tipos
rejeita anotações incompatíveis. A tabela de aridades das funções básicas
fica em `semantics/builtin_catalog.py` e é usada pelo verificador e pela VM.

## Otimização

O modo otimizado remove comandos inalcançáveis após return, break e continue
no mesmo bloco. A verificação de tipos ocorre antes dessa remoção.

## Limites da VM

Os limites adicionais podem ser ajustados antes do comando:

    python mini.py --max-string-length 100000 --max-int-bits 64 --max-collection-items 10000 run exemplo.mini

O limite de string usa caracteres, o de inteiro usa bits e o de coleção usa
quantidade de elementos. Leituras de texto e concatenações também verificam
o limite de string. Esses limites reduzem o consumo acidental e não substituem
o isolamento do sistema operacional. Executáveis C não aplicam limites da VM.

## Testes

    python -m unittest discover
    python -m tools.run_native_tests
    python fuzz.py --cases 3000
