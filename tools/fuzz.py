"""Deterministic parser and bytecode loader fuzz smoke test."""
import argparse
import copy
import json
import random
import tempfile
from pathlib import Path

from mini_runtime.tooling.bytecode import VERSION, encode, load
from mini_runtime.frontend.compiler import Compiler, parse_source


def run_fuzz(cases=1000, seed=20261217):
    if cases < 1:
        raise ValueError("cases deve ser positivo")
    rng = random.Random(seed)
    alphabet = 'let fn return if while []{}():,+-*/=!<>."0123xyz_\n'
    original = {"format": "Mini", "version": VERSION,
                "code": encode(Compiler().program(parse_source("print(1 + 2)")))}
    accepted_source = accepted_bytecode = 0
    with tempfile.TemporaryDirectory(prefix="mini-fuzz-") as tmp:
        path = Path(tmp) / "case.mbc"
        for _ in range(cases):
            source = "".join(rng.choices(alphabet, k=rng.randrange(0, 100)))
            try:
                parse_source(source)
                accepted_source += 1
            except ValueError:
                pass
            data = copy.deepcopy(original)
            instruction = rng.choice(data["code"]["instructions"])
            if rng.random() < 0.5:
                instruction[0] = rng.choice([None, 42, [], {}, "UNKNOWN", "PUSH"])
            else:
                instruction.append(rng.choice([None, True, [], {}, "x", -1]))
            path.write_text(json.dumps(data), encoding="utf-8")
            try:
                load(path)
                accepted_bytecode += 1
            except ValueError:
                pass
    return {"seed": seed, "cases": cases, "accepted_source": accepted_source,
            "accepted_bytecode": accepted_bytecode}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--cases", type=int, default=1000)
    cli.add_argument("--seed", type=int, default=20261217)
    args = cli.parse_args()
    print(json.dumps(run_fuzz(args.cases, args.seed), indent=2))

