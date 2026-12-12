import os
from pathlib import Path


def load_env(path=Path(__file__).resolve().parents[1] / ".env"):
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        return
    for line in lines:
        key, sep, value = line.strip().partition("=")
        key = key.strip()
        if not sep or not key.isidentifier():
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] in ("'", '"') and value.endswith(value[0]):
            value = value[1:-1]
        os.environ.setdefault(key, value)
