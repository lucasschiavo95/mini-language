# Segurança, isolamento e estabilidade

## Permissões

A CLI e a VM negam por padrão arquivos, rede, processos, ambiente e FFI.
O arquivo de política concede capacidades específicas. Caminhos relativos
na política são resolvidos a partir do diretório do arquivo.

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

    python mini.py --policy politica.json run automacao/backup.mini -- entrada saida

`--unsafe` libera acesso irrestrito. Use apenas com código confiável.
No Python, `Limits(policy=None)` também libera acesso. Processos autorizados
herdam capacidades do sistema e FFI executa código nativo. Uma política de
linguagem não substitui isolamento do sistema operacional.

## Contêiner

    docker build -f Dockerfile.sandbox -t mini-sandbox:2.0 .
    python sandbox_run.py --timeout 30 caminho/script.mini
    python sandbox_run.py --project-dir caminho/projeto caminho/projeto/main.mini

Por padrão, apenas o arquivo do script é montado. `--project-dir` expõe todo
o diretório informado para leitura. O contêiner limita CPU, memória e processos
e desabilita a rede. Para código hostil, use uma VM dedicada e mantenha o host
atualizado. O isolamento depende do Docker e do kernel.

## Coleções imutáveis

```mini
let valores = [[1, 2]]
let foto = freeze(valores)
valores[0][0] = 9
let copia = thaw(foto)
print(foto[0][0])
```

`freeze` cria um snapshot profundo de listas e dicionários de valores
primitivos. `thaw` cria uma cópia mutável independente. Ambos os backends
suportam esses recursos. Estruturas, tarefas e JSON não são congeláveis.

## Pacotes assinados

Instale a dependência opcional com `python -m pip install ".[signatures]"`.
Gere chaves Ed25519 em local seguro.

    python -m mini_runtime.tooling.signatures privada.pem publica.pem

O comando imprime a impressão digital. Copie a chave pública confiável para
o projeto e registre a impressão em `mini.trust.json`, por exemplo
`{"<impressão digital>": "publica.pem"}`. Proteja a chave privada. O arquivo
gerado não tem senha. Confirme a impressão por um canal independente.

    python -m mini_runtime.tooling.registry publish http://127.0.0.1:8765 modulo.mini 1.0.0 --signing-key privada.pem
    python -m mini_runtime.tooling.registry install http://127.0.0.1:8765 modulo 1.0.0

A publicação exige `MINI_REGISTRY_TOKEN`. A assinatura cobre nome, versão,
hash e dependências. Instalações remotas exigem assinatura confiável.
`--allow-unsigned` permite explicitamente pacotes sem assinatura. O lockfile
fixa o hash e a assinatura. Pacotes locais adicionados com `pkg add` dependem
da confiança no arquivo local.

## Verificação

    python -m tools.check_spec
    python -m tools.check_conformance
    python -m tools.audit_native_memory
    python -m tools.fuzz_semantics --cases 5000

A CI inclui verificações agendadas de fuzzing e sanitizadores. Os limites de
fonte e bytecode reduzem consumo acidental. O backend C ainda é parcial e não
aplica as políticas da VM. A conformidade e a auditoria não garantem ausência
de falhas.
