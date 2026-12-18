# Mini 1.2 — automação em produção

## Permissões

A opção global `--policy` recebe um arquivo JSON. Sem ela, o comportamento anterior é preservado. Um exemplo de política restritiva aparece abaixo.

```json
{
  "read": ["./dados"],
  "write": ["./saida"],
  "hosts": ["api.example.com"],
  "commands": [],
  "libraries": [],
  "env": ["HOME"],
  "timeout": 10
}
```

Os caminhos da política são relativos ao arquivo JSON. As listas vazias negam a operação correspondente. Hosts são nomes exatos e permitem qualquer porta. Redirecionamentos HTTP são verificados novamente. Comandos são comparados pelo caminho do executável resolvido. Bibliotecas FFI exigem o nome exato usado na declaração.

    mini --policy politica.json run tarefa.mini

A política controla operações do runtime. A leitura do programa e dos módulos acontece durante a compilação e permanece fora dela. Caminhos podem mudar entre a verificação e o acesso. DNS, proxies, argumentos de comandos e código nativo exigem controles externos. Use isolamento do sistema operacional para código não confiável. Permitir um interpretador ou uma biblioteca C concede capacidades amplas.

## Processos e HTTP

Processos são acompanhados com timeout e cancelamento cooperativo. O runtime encerra o processo filho direto ao cancelar ou exceder o prazo. Descendentes podem continuar em execução. A saída de cada fluxo e a resposta HTTP têm limite de 1 MB. Requisições verificam cancelamento entre leituras e usam timeout de socket. Uma operação de rede bloqueada pode aguardar esse timeout.

O timeout de processos é de até 30 segundos. HTTP usa 5 segundos por padrão. A política pode reduzir esses valores e configurar um prazo maior para HTTP.

## Pacotes

Publique `b.mini` com um arquivo opcional `b.mini.json` contendo dependências de versão exata.

```json
{"a": "1.0.0"}
```

O registro resolve dependências transitivas, rejeita ciclos e versões conflitantes e fixa hashes em `mini.lock`. Use nomes de módulos compatíveis com os imports. Todas as dependências de um pacote publicado devem estar declaradas no arquivo auxiliar.

    mini registry publish http://127.0.0.1:8765 b.mini 1.0.0
    mini registry install http://127.0.0.1:8765 b 1.0.0
    mini pkg verify
    mini pkg sync

`pkg sync` restaura pacotes ausentes do registro e verifica os hashes fixados. Pacotes locais precisam estar disponíveis no projeto. `pkg lock` recria o lockfile a partir de mini.json após revisão manual. `pkg add` e a instalação pelo registro atualizam o arquivo automaticamente. Versione mini.json e mini.lock junto ao projeto. O hash garante correspondência com o conteúdo fixado, cuja confiança inicial depende do registro.

## Diagnósticos e desempenho

Erros em módulos fonte incluem o caminho do arquivo. Nomes desconhecidos podem receber sugestões de nomes próximos. O bytecode existente continua compatível e não preserva caminhos de arquivos nos diagnósticos.

Inserções escalares em listas verificam as restrições de tipos através de aliases sem revalidar todos os elementos anteriores. Em um teste local Windows com 1.500 inserções, o tempo caiu de aproximadamente 2,2 s para 0,09 s. O resultado varia por máquina.

    python -m unittest -v
    mini bench --repeat 3

