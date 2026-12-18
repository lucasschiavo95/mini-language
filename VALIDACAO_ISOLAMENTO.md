# Validação multiplataforma e isolamento

## CI

O workflow em `.github/workflows/ci.yml` executa testes e valida o wheel em Windows, Linux e macOS, com Python 3.10 a 3.13. Cada execução publica um relatório JSON por sistema e versão. O job Linux também constrói a imagem e executa os testes de isolamento.

Para usar GitHub Actions, publique a pasta do projeto como raiz de um repositório com Actions habilitado. O workflow aceita push, pull request e execução manual.

    python ci_verify.py

O relatório local fica em ci-report.json. O script cria um ambiente virtual temporário e instala o wheel sem consultar índices de pacotes.

## Contêiner Linux

Requer Docker com suporte a contêineres Linux. Na pasta do projeto

    docker build -f Dockerfile.sandbox -t mini-sandbox:1.2 .
    python sandbox_smoke.py
    python sandbox_run.py sandbox_examples/hello.mini

O build baixa a imagem base python:3.12-slim quando ela não está disponível localmente. A execução usa rede desabilitada, sistema de arquivos raiz somente leitura, usuário sem privilégios, remoção de capabilities, limite de processos, CPU e memória. O diretório do script é montado em /input somente para leitura. /tmp é temporário e gravável.

    python sandbox_run.py caminho/tarefa.mini -- argumento

Todos os arquivos do diretório do script ficam visíveis para leitura dentro do contêiner. Use um diretório dedicado sem segredos. Resultados gravados em /tmp são descartados ao terminar. A política Mini incluída também nega rede, processos e FFI.

O contêiner compartilha o kernel do host Linux e não oferece garantia absoluta para código hostil. Para cargas de alto risco, use uma máquina virtual dedicada e mantenha Docker e o sistema atualizados.

No Windows e macOS, o contêiner Linux depende de um backend Linux do Docker. A validação nativa desses sistemas acontece na matriz de CI. Os testes de construção do comando e do bootstrap podem rodar sem Docker, mas os testes de isolamento do sistema operacional exigem o contêiner.

