"""Compare two Mini benchmark JSON reports from the same environment."""
import argparse
import json
from pathlib import Path


def compare(before, after):
    if any(before.get(key) != after.get(key) for key in ("python", "platform", "repeat", "warmup")):
        raise ValueError("Use a mesma versão do Python, plataforma e número de repetições")
    if before["workloads"].keys() != after["workloads"].keys():
        raise ValueError("Os relatórios devem conter as mesmas cargas")
    rows = {}
    for name, old in before["workloads"].items():
        new = after["workloads"][name]
        rows[name] = {}
        metrics = ["compile_ms_median", "run_ms_median"]
        if "run_ms_p95" in old or "run_ms_p95" in new:
            metrics.append("run_ms_p95")
        for metric in metrics:
            if old[metric] <= 0 or new[metric] < 0:
                raise ValueError("Tempo inválido")
            rows[name][metric] = {"before": old[metric], "after": new[metric],
                                  "change_percent": round((new[metric] / old[metric] - 1) * 100, 2)}
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--max-increase", type=float, help="Falhar se algum tempo aumentar mais que este percentual")
    args = parser.parse_args()
    try:
        reports = [json.loads(path.read_text(encoding="utf-8")) for path in (args.before, args.after)]
        rows = compare(*reports)
        print(json.dumps(rows, indent=2, ensure_ascii=False))
        if args.max_increase is not None:
            if args.max_increase < 0:
                raise ValueError("max-increase deve ser não negativo")
            if any(metric["change_percent"] > args.max_increase
                   for row in rows.values() for metric in row.values()):
                parser.exit(1, "Regressão de tempo acima do limite.\n")
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
