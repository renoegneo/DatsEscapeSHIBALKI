"""Построчный офлайн-реплей решений из raw.jsonl.gz."""
import argparse
import gzip
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bot import config
from bot.decide import WorldMemory, decide
from bot.validate import validate_orders


def records(path: Path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8", errors="replace") as source:
        try:
            for line in source:
                try:
                    yield json.loads(line)
                except json.JSONDecodeError:
                    continue
        except EOFError:
            # Последний gzip-блок может ещё записываться.
            return


def replay(raw: Path, output: Path) -> int:
    moves_file = raw.with_name("turns.jsonl")
    recorded = {
        (row["roundId"], row["turnNo"]): row["orders"]
        for row in records(moves_file)
        if "orders" in row and "roundId" in row and "turnNo" in row
    } if moves_file.exists() else {}
    memory = WorldMemory()
    seen = set()
    count = 0
    with output.open("w", encoding="utf-8") as sink:
        for arena in records(raw):
            if not isinstance(arena, dict) or "roundId" not in arena or "turnNo" not in arena:
                continue
            key = arena["roundId"], arena["turnNo"]
            if key in seen:
                continue
            seen.add(key)
            trace = {}
            commands = decide(arena, memory, trace=trace)
            good, bad = validate_orders(
                commands, arena.get("mice", []), arena.get("enemy", []), y_up_sign=memory.y_up_sign,
            )
            # Результаты arena относятся к историческим командам, если они записаны рядом.
            memory.remember_paths(key[1], recorded.get(key, good))
            sink.write(json.dumps({
                "roundId": key[0], "turnNo": key[1], "enabledFlags": config.enabled_flags(),
                "decisionTrace": trace, "orders": good,
                "invalid": [{"id": action.get("id"), "reason": why} for action, why in bad],
            }, ensure_ascii=False) + "\n")
            count += 1
    return count


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("raw", type=Path)
    cli.add_argument("--output", type=Path, default=Path("trace.jsonl"))
    args = cli.parse_args()
    if args.raw.resolve() == args.output.resolve():
        cli.error("Выходной файл должен отличаться от входного архива")
    print(f"Кадров: {replay(args.raw, args.output)}")
