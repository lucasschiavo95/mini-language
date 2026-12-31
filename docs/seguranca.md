# Segurança e isolamento

A CLI e a VM negam por padrão acesso a arquivos, rede, processos, ambiente
e FFI. `--policy` recebe um arquivo JSON com capacidades específicas.
`--unsafe` e `Limits(policy=None)` liberam acesso irrestrito. Use-os apenas
com código confiável.

## Política

```json
{
  "read": ["entrada", "saida"],
  "write": ["saida"],
  "hosts": [],
  "commands": [],
  "libraries": [],
  "env": [],
  "timeout": 10
}
```

Os caminhos são relativos ao arquivo da política. Listas vazias negam a
operação correspondente. Hosts são nomes exatos e permitem qualquer porta.
Redirecionamentos HTTP são verificados novamente. Comandos são comparados
pelo executável resolvido. Bibliotecas FFI exigem o nome exato declarado.

    mini --policy politica.json run tarefa.mini

A leitura de fontes e módulos durante a compilação fica fora dessa política.
Leituras e escritas de arquivos regulares verificam o arquivo aberto.
Em sistemas POSIX, a abertura restrita percorre diretórios sem seguir links
simbólicos após resolver o caminho. No Windows, a abertura percorre diretórios
por handles, rejeita pontos de nova análise e cria o arquivo relativamente ao
diretório verificado. Os handles permanecem abertos durante a operação.
Acesso restrito a arquivos no Windows exige uma unidade local e rejeita
caminhos UNC. Listagem, criação e consultas de diretórios usam os mesmos
handles ou descritores ancorados. No POSIX, um diretório aberto pode ser
renomeado por outro processo com permissões suficientes. Use isolamento do
sistema operacional para diretórios controlados por terceiros. Comandos autorizados
herdam capacidades do sistema, e FFI executa código nativo. DNS, proxies e
argumentos de comandos exigem controles externos. A política da VM não
substitui isolamento do sistema operacional. Executáveis C não a aplicam.

## Limites da VM

Por padrão, a VM permite 50 milhões de instruções, 3000 chamadas aninhadas,
32 tarefas, 8 workers por chamada paralela e 1 milhão de elementos em `range`.
O orçamento de instruções é compartilhado com tarefas. As opções globais
vêm antes do comando.

    mini --max-steps 100000 --max-depth 100 run examples/linguagem/exemplo.mini
    mini --max-tasks 4 --workers 2 --max-range 10000 run examples/linguagem/exemplo.mini
    mini --max-string-length 100000 --max-int-bits 64 --max-collection-items 10000 run examples/linguagem/exemplo.mini

No Python 3.10, o limite é de 200 chamadas, porque cada uma ocupa a pilha do sistema.
O código fonte aceita até 128 parênteses, colchetes e chaves abertos ao mesmo tempo.

`--max-steps 0` desativa o limite de instruções. O padrão interrompe um laço
sem fim em alguns segundos, mas um programa que repete operações caras pode
levar alguns minutos. Nenhum desses limites controla a memória total: para
executar código que você não conhece, use um `--max-steps` menor e limite a
memória pelo sistema operacional.

O encerramento solicita
cancelamento e aguarda até dois segundos. Operações bloqueantes podem
continuar até retornar. O cancelamento não desfaz efeitos externos.
Processos têm timeout de até 30 segundos e limite de 1 MB por fluxo.
HTTP limita a resposta a 1 MB e usa timeout de socket. No Windows, processos
são associados a um Job Object antes de iniciar e encerrados ao fechar o job.
No POSIX, o grupo de processos é encerrado ao terminar a operação. Processos
que escapem do grupo no POSIX exigem isolamento externo.

## Contêiner

    docker build -f sandbox/Dockerfile -t mini-sandbox:2.0 .
    python -m tools.sandbox_run --timeout 30 caminho/script.mini
    python -m tools.sandbox_run --project-dir caminho/projeto caminho/projeto/main.mini

Por padrão, apenas o arquivo do script é montado. `--project-dir` expõe todo
o diretório informado para leitura. O contêiner limita CPU, memória e processos
e desabilita a rede. Para código hostil, use uma VM dedicada e mantenha o host
atualizado. O isolamento depende do Docker e do kernel.

## Pacotes assinados

Instale a dependência opcional com `python -m pip install ".[signatures]"`.
Gere chaves Ed25519 em local seguro.

    python -m mini_runtime.packages.signatures privada.pem publica.pem

O comando imprime a impressão digital. Copie a chave pública confiável para
o projeto e registre a impressão em `mini.trust.json`, por exemplo
`{"<impressão digital>": "publica.pem"}`. Proteja a chave privada. O arquivo
gerado não tem senha. Confirme a impressão por um canal independente.

    mini registry publish http://127.0.0.1:8765 modulo.mini 1.0.0 --signing-key privada.pem
    mini registry install http://127.0.0.1:8765 modulo 1.0.0

A publicação exige `MINI_REGISTRY_TOKEN`. A assinatura cobre nome, versão,
hash e dependências. Instalações remotas exigem assinatura confiável.
`--allow-unsigned` permite explicitamente pacotes sem assinatura. O lockfile
fixa o hash e a assinatura. Pacotes locais adicionados com `pkg add` dependem
da confiança no arquivo local.

## Validação

    python -m tools.check_spec
    python -m tools.fuzz --cases 20000 --seed 20261217
    python -m tools.fuzz_semantics --cases 5000 --seed 20261217
    python -m tools.audit_native_memory

Bytecode carregado é verificado estruturalmente. A VM confia no arquivo que diz ter passado pelo verificador de
tipos e não confere de novo as anotações dele. As permissões e os limites valem do mesmo jeito. Isso não torna seguro
executar código desconhecido sem isolamento. Para código hostil, use uma
VM dedicada e mantenha o host atualizado.
