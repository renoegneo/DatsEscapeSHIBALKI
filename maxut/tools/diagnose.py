"""Компактный Markdown-отчёт по логам одного или всех раундов."""
import argparse
import json
import os
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(os.getenv("LOGS_DIR", "game_logs"))


def read_jsonl(path):
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try: rows.append(json.loads(line))
        except json.JSONDecodeError: pass
    return rows


def report(folder):
    turns = read_jsonl(folder / "turns.jsonl")
    errors = read_jsonl(folder / "errors.jsonl")
    diffs = read_jsonl(folder / "moves_diff.jsonl")
    match = re.match(r"^\d{8}-\d{6}_(.+)_(test|final)_(.+?)(?:_\d+)?$", folder.name)
    label, server, round_id = match.groups() if match else ("unknown", "unknown", folder.name)
    out = [f"Запускал: {label} | сервер: {server} | roundId: {round_id}", "", "## Ошибки"]
    counts = Counter(e.get("type", "Error") for e in errors)
    for kind, n in counts.most_common(5):
        examples = [f"ход {e.get('turnNo')}: {e.get('message', '')[:100]}" for e in errors if e.get("type", "Error") == kind][:2]
        out.append(f"- {kind}: {n}; " + "; ".join(examples))
    out += ["", "## Причины невыполнения"]
    reasons = Counter(d.get("reason") for d in diffs if d.get("reason"))
    out += [f"- {reason}: {n}" for reason, n in reasons.most_common(8)] or ["- Нет данных"]
    out += ["", "## Смерти мышей"]
    deaths = []
    summary_path = folder / "summary.json"
    if summary_path.exists():
        try:
            saved_deaths = json.loads(summary_path.read_text(encoding="utf-8")).get("mouseDeaths", [])
            deaths.extend(f"ход {item.get('turnNo')}: мышь {item.get('id')}" for item in saved_deaths)
        except (json.JSONDecodeError, AttributeError):
            pass
    for turn in turns:
        for mouse in turn.get("mice", []):
            if mouse.get("hp") is not None and mouse["hp"] <= 0:
                event = f"ход {turn.get('turnNo')}: мышь {mouse.get('id')}"
                if event not in deaths:
                    deaths.append(event)
    out += [f"- {d}" for d in deaths[:15]] or ["- Не зафиксированы"]
    out += ["", "## Долгие запросы"]
    slow = [t for t in turns if max(t.get("arenaResponseMs", 0), t.get("moveResponseMs", 0)) > 1000]
    out += [f"- ход {t.get('turnNo')}: arena {t.get('arenaResponseMs')} мс, move {t.get('moveResponseMs')} мс" for t in slow[:10]] or ["- Нет"]
    out += ["", "## Ходы без приказов"]
    out += [f"- {t.get('turnNo')}" for t in turns if not t.get("orders")] or ["- Нет"]
    stagnant = defaultdict(list)
    last_pos = {}
    for turn in turns:
        for mouse in turn.get("mice", []):
            mid, pos = mouse.get("id"), mouse.get("position")
            if mid in last_pos and pos == last_pos[mid]: stagnant[mid].append(turn.get("turnNo"))
            else: stagnant[mid] = []
            last_pos[mid] = pos
    out += ["", "## Подозрительные места"]
    out += [f"- мышь {mid}: не двигалась минимум 5 наблюдений подряд, ход {seq[-1]}" for mid, seq in stagnant.items() if len(seq) >= 5] or ["- Нет"]
    return "\n".join(out[:80])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("path", nargs="?")
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()
    if args.all:
        folders = sorted(p for p in ROOT.iterdir() if p.is_dir()) if ROOT.exists() else []
        combined = "\n\n---\n\n".join(report(p) for p in folders) or "Логи не найдены"
        print("\n".join(combined.splitlines()[:80]))
    else:
        folder = Path(args.path) if args.path else max((p for p in ROOT.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime)
        print(report(folder))


if __name__ == "__main__": main()
