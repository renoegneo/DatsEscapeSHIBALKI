"""Логирование раунда; все записи проходят очистку секрета и сразу сбрасываются на диск."""
import gzip
import json
import logging
import os
import re
import getpass
from collections import Counter
from datetime import datetime
from pathlib import Path

from . import config


def scrub(value):
    token = os.getenv("TOKEN", "")
    if isinstance(value, dict):
        return {scrub(k): scrub(v) for k, v in value.items()}
    if isinstance(value, list):
        return [scrub(v) for v in value]
    if isinstance(value, tuple):
        return tuple(scrub(v) for v in value)
    text = str(value)
    return text.replace(token, "***") if token else text


def safe_label(label):
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", label).strip("._") or "unknown"


class RoundLogger:
    def __init__(self, round_id, on_test):
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        server = "test" if on_test else "final"
        root = Path(config.LOGS_DIR)
        root.mkdir(parents=True, exist_ok=True)
        base = f"{stamp}_{safe_label(config.RUN_LABEL)}_{server}_{safe_label(round_id)}"
        self.directory = root / base
        suffix = 1
        while self.directory.exists():
            self.directory = root / f"{base}_{suffix}"
            suffix += 1
        self.directory.mkdir()
        self.turns = self._open("turns.jsonl")
        self.moves = self._open("moves_diff.jsonl")
        self.errors = self._open("errors.jsonl")
        self.server_logs = self._open("server_logs.jsonl")
        self.raw = gzip.open(self.directory / "raw.jsonl.gz", "at", encoding="utf-8") if config.SAVE_RAW else None
        self.log = logging.getLogger(f"datsescape.{self.directory.name}")
        self.log.setLevel(logging.INFO)
        self.log.propagate = False
        handler = logging.FileHandler(self.directory / "bot.log", encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s turn=%(turn_no)s %(message)s"))
        self.log.addHandler(handler)
        self.error_counts = Counter()
        self.server_keys = set()

    def _open(self, name):
        return (self.directory / name).open("a", encoding="utf-8")

    def _write(self, handle, record):
        handle.write(scrub(json.dumps(record, ensure_ascii=False, default=str)) + "\n")
        handle.flush()

    def info(self, message, turn_no="-"):
        self.log.info(scrub(message), extra={"turn_no": turn_no})
        for handler in self.log.handlers:
            handler.flush()

    def warning(self, message, turn_no="-"):
        self.log.warning(scrub(message), extra={"turn_no": turn_no})
        for handler in self.log.handlers:
            handler.flush()

    def error(self, message, turn_no="-"):
        self.log.error(scrub(message), extra={"turn_no": turn_no})
        for handler in self.log.handlers:
            handler.flush()

    def write_turn(self, record): self._write(self.turns, record)
    def write_error(self, record):
        self.error_counts[record.get("type", "Error")] += 1
        self._write(self.errors, record)
    def write_move_diff(self, record): self._write(self.moves, record)
    def write_raw(self, record):
        if self.raw:
            self.raw.write(scrub(json.dumps(record, ensure_ascii=False, default=str)) + "\n")
            self.raw.flush()

    def write_server_logs(self, records):
        for item in records if isinstance(records, list) else records.get("logs", []):
            key = (str(item.get("time")), str(item.get("message")))
            if key not in self.server_keys:
                self.server_keys.add(key)
                self._write(self.server_logs, item)

    def close(self):
        for stream in (self.turns, self.moves, self.errors, self.server_logs, self.raw):
            if stream:
                stream.flush()
                stream.close()
        for handler in list(self.log.handlers):
            handler.flush()
            handler.close()
            self.log.removeHandler(handler)

