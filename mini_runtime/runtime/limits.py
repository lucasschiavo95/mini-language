"""Shared execution limits and cooperative task shutdown."""
from dataclasses import dataclass, field
from threading import BoundedSemaphore, Lock
from time import monotonic
from mini_runtime.runtime.numeric import INT_MAX, check_number
from mini_runtime.runtime.policy.capabilities import Policy
from mini_runtime.runtime.randomness import RandomNumbers


@dataclass(frozen=True)
class Limits:
    max_steps: int | None = 100_000
    max_depth: int = 200
    max_tasks: int = 32
    max_workers: int = 8
    max_range: int = 100_000
    shutdown_timeout: float = 2.0
    policy: object = field(default_factory=Policy)
    max_string_length: int = 16_777_216
    max_int_bits: int = 64
    max_collection_items: int = 1_000_000

    def __post_init__(self):
        if self.max_steps is not None and self.max_steps < 1:
            raise ValueError("max_steps deve ser positivo ou None")
        if not 1 <= self.max_depth <= 200:
            raise ValueError("max_depth deve estar entre 1 e 200")
        if not 1 <= self.max_tasks <= 256 or not 1 <= self.max_workers <= 32:
            raise ValueError("Limites de tarefas ou workers inválidos")
        if self.max_range < 1 or self.shutdown_timeout < 0:
            raise ValueError("Limite de range ou encerramento inválido")
        if min(self.max_string_length, self.max_int_bits, self.max_collection_items) < 1:
            raise ValueError("Limites de valores devem ser positivos")
        if self.max_int_bits > 64:
            raise ValueError("max_int_bits não pode exceder 64")


class Budget:
    def __init__(self, limits=None, *, local=False):
        self.limits = limits or Limits()
        self.slots = BoundedSemaphore(self.limits.max_tasks)
        self.lock = Lock()
        self.steps = 0
        self.max_steps = self.limits.max_steps
        # Integers up to this size are within every limit.
        self.safe_int = min(INT_MAX, (1 << self.limits.max_int_bits) - 1)
        self.local = local
        self.tasks = set()
        self.closed = False
        self.random = RandomNumbers()

    def tick(self):
        if self.local:
            if self.max_steps is not None and self.steps >= self.max_steps:
                raise ValueError("Limite de instruções atingido")
            self.steps += 1
            return
        with self.lock:
            if self.max_steps is not None and self.steps >= self.max_steps:
                raise ValueError("Limite de instruções atingido")
            self.steps += 1

    def spend(self, steps):
        """Charge the work of a built-in as if it were instructions."""
        with self.lock:
            self.steps += steps
            if self.max_steps is not None and self.steps > self.max_steps:
                self.steps = self.max_steps
                raise ValueError("Limite de instruções atingido")

    def restart(self):
        """Give the next interactive entry a full instruction allowance."""
        with self.lock:
            self.steps = 0

    def share(self):
        """Switch to synchronized accounting before starting worker threads."""
        self.local = False

    def register(self, task):
        with self.lock:
            if self.closed:
                raise ValueError("Execução encerrada")
            self.tasks.add(task)

    def check_value(self, value):
        kind = type(value)
        if kind is bool:
            return
        if kind is int or kind is float:
            check_number(value)
            if kind is int and value.bit_length() > self.limits.max_int_bits:
                raise ValueError("Limite de tamanho de inteiro atingido")
        elif kind is str:
            if len(value) > self.limits.max_string_length:
                raise ValueError("Limite de tamanho de string atingido")
        elif (kind is list or kind is dict) and len(value) > self.limits.max_collection_items:
            raise ValueError("Limite de tamanho de coleção atingido")

    def accepts(self, value):
        try:
            self.check_value(value)
        except ValueError:
            return False
        return True

    def before_operator(self, op, stack):
        if op == "ADD":
            if len(stack) >= 2 and type(stack[-1]) is type(stack[-2]) in (str, list):
                size = len(stack[-1]) + len(stack[-2])
                if type(stack[-1]) is str and size > self.limits.max_string_length:
                    raise ValueError("Limite de tamanho de string atingido")
                if type(stack[-1]) is list and size > self.limits.max_collection_items:
                    raise ValueError("Limite de tamanho de coleção atingido")
        elif op == "MUL" and len(stack) >= 2 and type(stack[-1]) is type(stack[-2]) is int:
            a, b = stack[-2:]
            if a and b and a.bit_length() + b.bit_length() - 1 > self.limits.max_int_bits:
                raise ValueError("Limite de tamanho de inteiro atingido")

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
            except (Exception, SystemExit):
                pass  # Only join_task reports how a task ended.


def add_limit_options(parser):
    parser.add_argument("--max-steps", type=int, default=100_000, help="Limite total de instruções; 0 desativa")
    parser.add_argument("--max-depth", type=int, default=200)
    parser.add_argument("--max-tasks", type=int, default=32)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--max-range", type=int, default=100_000)
    parser.add_argument("--max-string-length", type=int, default=16_777_216)
    parser.add_argument("--max-int-bits", type=int, default=64)
    parser.add_argument("--max-collection-items", type=int, default=1_000_000)
    permissions = parser.add_mutually_exclusive_group()
    permissions.add_argument("--policy", help="Arquivo JSON de permissões para o runtime")
    permissions.add_argument("--unsafe", action="store_true", help="Permitir acesso irrestrito ao sistema")


def limits_from_args(args):
    policy = Policy.load(args.policy) if args.policy else (None if args.unsafe else Policy())
    return Limits(policy=policy, max_steps=None if args.max_steps == 0 else args.max_steps,
                  max_depth=args.max_depth, max_tasks=args.max_tasks,
                  max_workers=args.workers, max_range=args.max_range,
                  max_string_length=args.max_string_length, max_int_bits=args.max_int_bits,
                  max_collection_items=args.max_collection_items)
