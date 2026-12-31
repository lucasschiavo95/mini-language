# Exemplos

- `linguagem/` reúne exemplos de sintaxe, funções e módulos.
- `automacao/` mostra arquivos, processos, tarefas e integração C.
- `nativo/` contém fontes Mini e exemplos de código C.
- `integracao/` contém scripts de relatório, inventário de arquivos e leitura e gravação de JSON.

Execute os comandos a partir da raiz do projeto, por exemplo

    python mini.py run examples/automacao/paralelo.mini
    python mini.py check examples/linguagem/exemplo.mini

Scripts que acessam o sistema precisam de uma política explícita.
Consulte [segurança](../docs/seguranca.md) para configurar permissões.
Os exemplos FFI exigem compilar a biblioteca para a plataforma e ajustar
o caminho da biblioteca antes da execução.

## Caminhos anteriores

Os arquivos antes em `automacao/` estão em `examples/automacao/`.
Os exemplos da raiz estão em `examples/linguagem/` ou
`examples/nativo/`. Atualize os caminhos em comandos e scripts locais.
