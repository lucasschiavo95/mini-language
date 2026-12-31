# Mini para automação

## Executar scripts

Na pasta do projeto, use

    python mini.py run examples/automacao/paralelo.mini
    python mini.py run examples/automacao/backup.mini -- pasta_origem pasta_destino
    python mini.py run examples/automacao/organizar.mini -- pasta

Os argumentos após -- chegam à função args() como list[string]. Use exit(código) para encerrar o processo com um código de 0 a 255. Em uma tarefa, exit encerra o programa quando join_task ou parallel_map recebe o resultado. eprint escreve uma mensagem na saída de erro.

O exemplo de backup copia arquivos .txt e pula destinos existentes. Confira os caminhos antes de executá-lo. O organizar move cada arquivo da pasta para uma subpasta com o nome da extensão.

## Arquivos e processos

- cwd(), join_path(a, b), path_name(p) e path_parent(p) trabalham com caminhos.
- file_exists(p) e file_is_file(p) consultam o sistema de arquivos.
- glob_files(padrão) lista caminhos que correspondem ao padrão.
- list_dir(p) retorna Result com os itens da pasta em ordem, cada um com o caminho dela na frente, como `fotos/a.jpg`. path_name dá só o nome.
- make_dir(p) e copy_file(origem, destino) retornam Result.
- move_file(origem, destino) move um arquivo ou muda o nome dele, também para outro disco, e retorna Result. Nunca substitui: se o destino existe, retorna Err. Se o destino é uma pasta, o arquivo vai para dentro dela.
- delete_file(p) apaga um arquivo, sem lixeira, e retorna Result. Uma pasta dá Err. De um link, apaga só o link.
- read_text(p), write_text(p, texto) e try_read_text(p) trabalham com UTF-8. As duas primeiras param o programa quando falham, e try_read_text retorna Result.
- write_text_atomic(p, texto) retorna Result[bool, string] e substitui o arquivo por renomeação no mesmo diretório. Mantém as permissões do arquivo existente. Exige permissão de escrita no destino.
- path_suffix(p), path_stem(p) e path_is_absolute(p) examinam caminhos conforme o sistema operacional.
- env(nome) retorna Option[string].
- read_line() retorna Option[string] com a próxima linha digitada ou recebida pela entrada padrão, ou Nothing no fim. Exemplo: `python gerar.py | mini run somar.mini`. Na depuração pelo VS Code, retorna sempre Nothing.
- run_process(lista_de_argumentos) retorna Result[string, string]. A execução usa argumentos separados, sem shell e sem entrada padrão, e tem limite de 30 segundos. Em caso de sucesso, retorna stdout. Em caso de falha, retorna a mensagem de erro. Sem permissão para o programa pedido, para como as outras funções.

Exemplo

    let saida: Result[string, string] = run_process(["python", "--version"])
    if is_ok(saida) {
        print(trim(unwrap(saida)))
    } else {
        eprint(unwrap_err(saida))
        exit(1)
    }

Com uma política, move_file exige read e write na origem e write no destino, e delete_file exige write. As duas recusam links. No Linux e no macOS, move_file verifica o destino antes de mover, e outro programa pode criar um arquivo ali nesse intervalo.

copy_file pode sobrescrever um destino existente. Verifique file_exists antes de copiar quando precisar preservar o arquivo.

## CSV e argumentos

`parse_csv(texto)` retorna `Result[list[list[string]], string]` e aceita
campos entre aspas. `format_csv(linhas)` produz texto CSV.
`parse_options(args(), ["input", "output"])` aceita `--input valor` e
`--input=valor`. Opções desconhecidas, repetidas ou sem valor retornam Err.
As opções são opcionais e podem ser consultadas com `get`.
`has_flag(args(), "--help")` permite tratar ajuda antes da análise.
`options_help("programa", ["input", "output"])` gera uma linha de uso.

Execute o exemplo com

    python mini.py run examples/automacao/opcoes.mini -- --help

## Paralelismo

parallel_map("funcao", lista) aplica uma função Mini de um parâmetro a cada elemento. Os resultados mantêm a ordem de entrada. Cada tarefa recebe uma cópia das variáveis globais. Alterações nessas cópias não voltam ao programa principal.

A implementação usa até oito threads por chamada, até 256 elementos e duas camadas de chamadas paralelas. Efeitos externos, como gravação em arquivos, podem ocorrer em qualquer ordem. O ganho de desempenho depende da tarefa e do interpretador Python.

## Interface C

Uma declaração extern especifica a biblioteca, o símbolo e os tipos da função C. O mapeamento usa int64_t para int, double para float, _Bool para bool e ponteiro para bytes UTF-8 terminados em zero para string.

    extern fn soma(a: int, b: int) -> int from "./mathmini.dll" as "soma_i64"

O exemplo examples/automacao/mathmini.c fornece uma função compatível. Compile a biblioteca compartilhada com o compilador C do seu sistema e ajuste o caminho em examples/automacao/ffi.mini. A assinatura precisa corresponder exatamente à função C. O código C controla a memória dos ponteiros retornados. A interface não oferece ponteiros arbitrários, estruturas C ou gerenciamento automático dessa memória.

## Registro de pacotes

O registro incluído serve módulos de um arquivo. Para experimentar localmente, defina MINI_REGISTRY_TOKEN no ambiente e execute

    python mini.py registry serve --directory registro --port 8765

Em outro terminal, com o mesmo token para publicar

    python mini.py registry publish http://127.0.0.1:8765 examples/linguagem/matematica.mini 1.0.0

Em um projeto criado com mini.py init, instale com

    python caminho/para/mini.py registry install http://127.0.0.1:8765 matematica 1.0.0

O servidor escuta apenas em 127.0.0.1. Para uso remoto, é necessário hospedar o serviço com TLS e controle de acesso apropriados. O cliente exige HTTPS para endereços fora de localhost. Não há registro público configurado.

## Código nativo

Consulte [backend C](backend-c.md) para os recursos suportados e [segurança](seguranca.md) para permissões e assinaturas.


## Tarefas

`spawn("funcao", argumento)` inicia uma função de um parâmetro.
`join_task` espera o resultado e `cancel_task` solicita cancelamento
cooperativo. A VM verifica cancelamento entre instruções. Operações
bloqueantes podem demorar a retornar. Os efeitos externos continuam
compartilhados. Consulte [segurança](seguranca.md) para limites.

## Dependências

Um módulo pode declarar dependências exatas no arquivo auxiliar
`modulo.mini.json`. O registro resolve dependências transitivas, rejeita
ciclos e conflitos e fixa hashes em `mini.lock`. Versione `mini.json` e
`mini.lock`. Use `mini pkg verify` para verificar e `mini pkg sync` para
restaurar pacotes ausentes. `mini pkg lock` recria o lockfile após revisão.
Para registros remotos, configure assinaturas conforme [segurança](seguranca.md).
