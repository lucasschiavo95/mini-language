# Mini 1.0

## Tarefas

spawn("funcao", argumento) inicia uma função Mini de um parâmetro. A função recebe uma cópia do ambiente global e do argumento. O retorno é uma Task[T].

    fn dobro(n: int) -> int {
        return n * 2
    }
    let tarefa: Task[int] = spawn("dobro", 21)
    print(join_task(tarefa))

join_task espera o resultado. cancel_task solicita cancelamento cooperativo e retorna false se a tarefa já terminou. Uma tarefa cancelada gera erro em join_task. A máquina virtual verifica o cancelamento entre instruções. Operações bloqueantes podem demorar a retornar.

Há um limite de 32 tarefas simultâneas e duas camadas de criação. Handles de tarefas podem ser compartilhados. Os efeitos em arquivos e serviços externos não são isolados. Aguarde as tarefas antes de encerrar o processo.

## Depuração

    mini debug automacao/lotes.mini --break 6
    mini debug automacao/lotes.mini

O segundo comando inicia em modo passo a passo. No prompt debug, use s para avançar, c para continuar, vars para listar variáveis, p nome para consultar uma variável e q para sair.

O depurador acompanha a execução da máquina virtual principal. Tarefas em segundo plano e código C externo não são percorridos pelo depurador. Em módulos importados, as posições ainda usam os números de linha do módulo.

## Compilação nativa

O backend C aceita argumentos nomeados e laços for sobre range, além de funções, while, break e continue para valores escalares e strings. Coleções, estruturas, tarefas e chamadas externas continuam disponíveis na máquina virtual.

