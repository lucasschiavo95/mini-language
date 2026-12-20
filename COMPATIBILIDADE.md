# Compatibilidade do Mini

A versão do runtime é 2.0.0. O formato de bytecode atual é a versão 3.

## Política

O runtime lê bytecode nas versões 1, 2 e 3. Arquivos novos são gravados na versão 3. Runtimes anteriores não reconhecem a instrução CONST.

Mini 2.0 nega capacidades de sistema por padrão. Scripts que acessam o sistema
precisam de uma política ou de `--unsafe`. As regras numéricas da versão 2.0
também rejeitam operações mistas entre int e float. Consulte
[ESPECIFICACAO_2_0.md](ESPECIFICACAO_2_0.md) para o contrato atual.

Programas fonte usam UTF-8. A interface mini executa com verificação estática por padrão. A interface main.py mantém o modo dinâmico quando --typed não é informado.

Alterações incompatíveis no código fonte ou no formato de bytecode exigem uma nova versão principal do componente afetado. Novas instruções exigem uma nova versão do formato de bytecode.

## Plataformas

A máquina virtual requer Python 3.10 ou superior. Windows, Linux e macOS usam o mesmo pacote Python. A interface C depende da biblioteca e da ABI disponíveis em cada sistema.

O backend nativo depende de um compilador C instalado. Recursos ainda não suportados pelo backend geram erro durante a geração.

## Verificação

Execute python -m unittest -v para verificar o runtime, a leitura de bytecode antigo e a interface de linha de comando. A instalação do wheel pode ser verificada em um ambiente virtual com as instruções em DISTRIBUICAO.md.

A versão 1.1 mantém a leitura dos formatos anteriores. A VM aplica limites configuráveis e cancela tarefas pendentes ao encerrar uma execução. Consulte GUIA_11.md para detalhes e limites do cancelamento cooperativo.

