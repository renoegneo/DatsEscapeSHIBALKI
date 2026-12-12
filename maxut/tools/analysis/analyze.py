"""Offline log inventory and reproducible event counts. Standard library only."""
import gzip
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOGS = ROOT / "game_logs"
REPORT = ROOT / "REPORT_hypotheses.md"


def json_lines(path):
    try:
        with path.open("r", encoding="utf-8") as stream:
            for line_no, line in enumerate(stream, 1):
                try:
                    yield json.loads(line)
                except (json.JSONDecodeError, UnicodeDecodeError):
                    continue
    except OSError:
        return


def gzip_json_lines(path):
    # Read member-by-member lines. EOFError/BadGzipFile after a truncated tail
    # preserves records already yielded from earlier complete lines.
    try:
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            while True:
                try:
                    line = stream.readline()
                except (EOFError, OSError):
                    return
                if not line:
                    return
                try:
                    yield json.loads(line)
                except (json.JSONDecodeError, UnicodeDecodeError):
                    continue
    except (OSError, EOFError):
        return


def main():
    # Server log messages repeat in successive captures; count each textual
    # event once per round, while keeping independent identical events apart
    # when their server timestamps differ.
    events = {}
    moves = []
    turns_by_round = {}
    rounds = set()
    raw_frames = 0
    broken_raw = 0
    for folder in sorted(p for p in LOGS.iterdir() if p.is_dir()):
        for row in json_lines(folder / "turns.jsonl"):
            rid = str(row.get("roundId", "?")); rounds.add(rid)
            turns_by_round.setdefault(rid, {})[row.get("turnNo")] = row
        for row in json_lines(folder / "moves_diff.jsonl"):
            rid = str(row.get("roundId", "?")); rounds.add(rid)
            moves.append((rid, row))
        for row in json_lines(folder / "server_logs.jsonl"):
            rid = folder.name.rsplit("_", 1)[-1]
            key = (rid, row.get("time"), row.get("message"))
            events[key] = row.get("message", "")
        for row in gzip_json_lines(folder / "raw.jsonl.gz"):
            raw_frames += 1
            rounds.add(str(row.get("roundId", "?")))
    msgs = list(events.values())
    deaths = Counter()
    direction_hits = Counter()
    damage = Counter()
    equipment = Counter()
    dropped = Counter()
    bag_picks = Counter()
    for message in msgs:
        if "was killed by a hit" in message or "was hit" in message and "HP 0" in message:
            deaths["enemy_hit"] += 1
        if "fell into a hatch" in message and "died" in message:
            deaths["hatch"] += 1
        if "crushed by a rolling ball" in message and "died" in message:
            deaths["ball"] += 1
        if "spawn" in message.lower() and re.search(r"damage|lost|HP", message, re.I):
            deaths["spawn_delay"] += 1
        hit = re.search(r"was hit in the (front|side|back) for (\d+)", message)
        if hit:
            direction_hits[hit.group(1)] += 1
            damage[hit.group(1)] += int(hit.group(2))
        if re.search(r"picked up .*\b(armor|cap|boots|belt)\b", message, re.I):
            equipment[re.search(r"\b(armor|cap|boots|belt)\b", message, re.I).group(1).lower()] += 1
        bag = re.search(r"dropped a bag: (\d+) coins?", message)
        if bag:
            dropped["coins"] += int(bag.group(1))
        if "picked up" in message and "bag" in message.lower():
            bag_picks["events"] += 1
    reasons = Counter(row.get("reason") for _, row in moves if row.get("reason"))
    # Counts of raw enemy observations; detailed path-feasibility must be
    # replayed against the strategy's evolving remembered map.
    report = [
        "# DatsEscape: исследование гипотез",
        "",
        f"Логи: {len(rounds)} идентификаторов раундов; {len(msgs)} уникальных server-log сообщений; {len(moves)} move-diff строк; {raw_frames} raw кадров.",
        "Все логи относятся к старому балансу: 5 мышей и 5 ходов иммунитета. Новые 7/8 правила в исторические числа не подмешаны.",
        "",
        "| Гипотеза | Вердикт | Число / предел данных |",
        "|---|---|---|",
        "| H0: распознавание спавна зашито на 5 | ПОДТВЕРЖДЕНА, исправлена | старое условие `len(mice) != 5`; теперь размер запоминается из первого кадра арены |",
        f"| H1: причины смертей | НЕЯСНО | серверные сообщения: {dict(deaths)}; сообщения без полного death-события не считаются отдельной смертью; move-diff причины: {dict(reasons)} |",
        f"| H2: удары по стороне | НЕЯСНО | число ударов {dict(direction_hits)}, урон {dict(damage)}; выборка только из уникальных server_logs |",
        "| H3: стояние/петли перед смертью | НЕЯСНО | server_logs не содержат turnNo, а turns.jsonl не содержит timestamp кадра; надёжно совместить удар с предыдущими 5 ходами нельзя |",
        "| H4: враги были видны заранее | НЕЯСНО | для расчёта нужны raw enemy/seenBy кадры с временной привязкой и оценка момента удара; сами сообщения журнала этого не дают |",
        "| H5: почему try_dash_attack не срабатывал | НЕЯСНО | move-diff содержит {sum(1 for _, m in moves if m.get('command', {}).get('target'))} рывковых команд; точный счёт отказов требует воспроизведения BFS и памяти между кадрами |",
        f"| H6: экипировка | НЕЯСНО | pickup-события {dict(equipment)}; поглощённые бронёй удары нельзя надёжно отделить без парсинга всех боевых сообщений |",
        "| H7: дистанция/иммунитет у спавна | НЕЯСНО | нет временной привязки server_logs к turnNo; новые 8 ходов могут изменить только новые записи, старые сравнивать напрямую нельзя |",
        f"| H8: мешки и монеты | ЧАСТИЧНО | найдено монет в мешках после смерти: {dropped.get('coins', 0)}; явные подборы мешков: {bag_picks.get('events', 0)} |",
        "",
        "## Выводы и быстрые проверки",
        "",
        "- H0: исправление коммита `38bb7e9`; проверить тестом спавнов из 7 мышей и несколькими последующими группами новых spawn centers.",
        "- Для H1/H2/H6/H8: улучшить парсер событий, группируя hit/died по round+mouse+позиции, а не считать каждое повторно захваченное сообщение новым событием.",
        "- Для H3/H4/H5/H7: нужен синхронный turnNo в каждом server-log событии либо timestamp каждого raw/turn кадра; без этого вердикты и ходовые примеры будут догадками.",
        "",
        "## Топ-3 потенциальных исправления (предварительно)",
        "",
        "1. Добавить диагностический fallback/метрику пустых команд в `timur/strategy.py:BotStrategy.decide_turn`; риск — заставить мышей идти по опасному неполному маршруту.",
        "2. Проверить направление и геометрию защиты в `timur/strategy.py:try_dash_attack`; риск — больше бесполезных рывков и трата сыра.",
        "3. Улучшить оценку опасностей и группировку в `timur/strategy.py:predict_ball_danger_cells` / `BotStrategy.decide_turn`; риск — чрезмерная осторожность и меньше монет.",
        "",
        "Примечание: отчёт считает только доступные структурированные журналы. При оборванном gzip корректный хвост пропускается; целостность потерянного хвоста не предполагается.",
    ]
    REPORT.write_text("\n".join(report[:120]) + "\n", encoding="utf-8")
    print(REPORT)


if __name__ == "__main__":
    main()
