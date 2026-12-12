"""Адаптер стратегии Тимура для игрового цикла Максима."""
from pathlib import Path
import sys

# При запуске python -m bot.main из maxut корень репозитория ещё не в sys.path.
repository_root = str(Path(__file__).resolve().parents[2])
if repository_root not in sys.path:
    sys.path.insert(0, repository_root)

from .config import enabled_flags

from timur.strategy import BotStrategy
from timur.world_state import WorldMemory


def decide(state: dict, memory: WorldMemory, *, trace: dict | None = None) -> list[dict]:
    return BotStrategy(memory, flags=enabled_flags()).decide_turn(state, trace=trace)["mice"]
