# Desempenho e validação

O perfil de atualizações por índice revelou que cada alteração escalar
validava todo o grafo de coleções. A VM agora verifica as restrições dos
aliases da coleção alterada. Valores mutáveis também são verificados quanto
a ciclos e restrições de tipo. Consulte GUIA_16.md.

Em uma medição local no Windows com Python 3.11, cinco execuções alternadas
de 1.500 atualizações tiveram medianas de 3.396,653 ms com a validação
completa e 38,841 ms com a verificação escalar. Os tempos variam conforme
a máquina e a estrutura dos dados. Coleções aninhadas ainda podem exigir
uma busca pelos aliases.

O servidor LSP reutiliza conteúdo de arquivos não modificados e resolve
símbolos locais sem percorrer todo o projeto.

Para repetir as medições e os testes

    python -m tools.profile_performance --size 1500 --repeat 3
    python bench.py --repeat 3
    python fuzz.py --cases 3000 --seed 20261217
    python -m unittest discover
