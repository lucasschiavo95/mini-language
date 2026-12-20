# Extensões da linguagem

## Exceções

    try {
        print(1 / 0)
    } catch erro {
        print(erro)
    } finally {
        print("finalizado")
    }

É possível usar apenas catch ou apenas finally. A variável capturada é uma
string local ao bloco catch. O bloco finally também executa antes de return,
break e continue, inclusive quando há blocos try aninhados.

## Editor

O servidor LSP aceita alterações incrementais em UTF-16, mantém índices de
símbolos e procura funções exportadas entre arquivos do projeto. A renomeação
inclui parâmetros nomeados entre módulos e estruturas e seus campos locais.
Os diagnósticos de documentos abertos consideram alterações ainda não salvas.

## Backend C

Há suporte a listas tipadas, acesso por índice, atribuição por índice,
dicionários, estruturas, campos, argumentos nomeados e laços. Declarações
extern usam o carregador de bibliotecas do sistema. A memória das coleções
e estruturas permanece alocada até o fim do processo.

O backend continua restrito a um subconjunto da VM. Exceções, concorrência,
impressão de coleções e várias funções de automação exigem a VM.
Executáveis nativos não aplicam as políticas de execução da VM.

## Plataformas

A matriz em .github/workflows/ci.yml executa testes em Windows, Linux e macOS
com versões de Python de 3.10 a 3.13. A execução local cobre o sistema disponível.
Para validar os demais sistemas, execute o fluxo de CI no GitHub.
