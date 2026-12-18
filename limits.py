"""Shared execution limits and cooperative task shutdown."""
from dataclasses import dataclass
from threading import BoundedSemaphore, Lock
from time import monotonic


@dataclass(frozen=True)
class Limits:
    max_steps: int | None = 100_000
    max_depth: int = 200
    max_tasks: int = 32
    max_workers: int = 8
    max_range: int = 100_000
    shutdown_timeout: float = 2.0
    policy: object = None

    def __post_init__(self):
        if self.max_steps is not None and self.max_steps < 1:
            raise ValueError("max_steps deve ser positivo ou None")
        if not 1 <= self.max_depth <= 200:
            raise ValueError("max_depth deve estar entre 1 e 200")
        if not 1 <= self.max_tasks <= 256 or not 1 <= self.max_workers <= 32:
            raise ValueError("Limites de tarefas ou workers inválidos")
        if self.max_range < 1 or self.shutdown_timeout < 0:
            raise ValueError("Limite de range ou encerramento inválido")


class Budget:
    def __init__(self, limits=None):
        self.limits = limits or Limits()
        self.slots = BoundedSemaphore(self.limits.max_tasks)
        self.lock = Lock()
        self.steps = 0
        self.tasks = set()
        self.closed = False

    def tick(self):
        with self.lock:
            if self.limits.max_steps is not None and self.steps >= self.limits.max_steps:
                raise ValueError("Limite de instruções atingido")
            self.steps += 1

    def register(self, task):
        with self.lock:
            if self.closed:
                raise ValueError("Execução encerrada")
            self.tasks.add(task)

    def discard(self, task):
        with self.lock:
            self.tasks.discard(task)

    def close(self):
        with self.lock:
            self.closed = True
            tasks = list(self.tasks)
        for task in tasks:
            task.cancel()
        deadline = monotonic() + self.limits.shutdown_timeout
        for task in tasks:
            try:
                task.future.result(timeout=max(0, deadline - monotonic()))
            except Exception:
                pass


def add_limit_options(parser):
    parser.add_argument("--max-steps", type=int, default=100_000, help="Limite total de instruções; 0 desativa")
    parser.add_argument("--max-depth", type=int, default=200)
    parser.add_argument("--max-tasks", type=int, default=32)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--max-range", type=int, default=100_000)
    parser.add_argument("--policy", help="Arquivo JSON de permissões para o runtime")


def limits_from_args(args):
    from policy import Policy
    policy = Policy.load(args.policy) if args.policy else None
    return Limits(policy=policy, max_steps=None if args.max_steps == 0 else args.max_steps,
                  max_depth=args.max_depth, max_tasks=args.max_tasks,
                  max_workers=args.workers, max_range=args.max_range)

