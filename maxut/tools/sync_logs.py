"""Ручная отправка собственных логов после раунда. Ничего не запускается из бота."""
import os
import gzip
import getpass
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOGS = Path(os.getenv("LOGS_DIR", ROOT / "game_logs")).resolve()
LABEL = os.getenv("RUN_LABEL", getpass.getuser())
SAFE_LABEL = "".join(ch if ch.isalnum() or ch in "_.-" else "_" for ch in LABEL).strip("._") or "unknown"


def git(*args):
    result = subprocess.run(["git", *args], cwd=ROOT, text=True, capture_output=True)
    if result.returncode:
        detail = (result.stderr or result.stdout).strip()
        raise RuntimeError(f"git {' '.join(args)} завершился с ошибкой: {detail}")
    return result.stdout.strip()


def main():
    token = os.getenv("TOKEN", "")
    if not token:
        raise RuntimeError("Задайте TOKEN для проверки безопасности логов")
    if not LOGS.exists():
        raise RuntimeError(f"Папка логов не найдена: {LOGS}")
    staged = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=ROOT)
    if staged.returncode == 1:
        raise RuntimeError("В Git уже есть staged-изменения. Закоммитьте их отдельно перед синхронизацией логов")
    if staged.returncode != 0:
        raise RuntimeError("Не удалось проверить staged-изменения Git")
    for path in LOGS.rglob("*"):
        if path.is_file():
            if path.suffix == ".gz":
                with gzip.open(path, "rb") as compressed:
                    content = compressed.read()
            else:
                content = path.read_bytes()
            if token.encode() in content:
                raise RuntimeError(f"Токен найден в {path}; коммит отменён")
            if path.stat().st_size > 20 * 1024 * 1024:
                print(f"Предупреждение: файл больше 20 МБ: {path}", file=sys.stderr)
    if not LOGS.is_relative_to(ROOT):
        raise RuntimeError("LOGS_DIR должен находиться внутри репозитория, чтобы отправить логи")
    rel_logs = str(LOGS.relative_to(ROOT)).replace("\\", "/")
    git("pull", "--rebase")
    untracked = git("ls-files", "--others", "--directory", "--exclude-standard", "--", rel_logs).splitlines()
    own_new = [path.rstrip("/") for path in untracked if f"_{SAFE_LABEL}_" in path]
    if not own_new:
        print(f"Новых папок логов для RUN_LABEL={LABEL!r} нет")
        return
    git("add", "--", *own_new)
    status = git("diff", "--cached", "--name-only")
    if not status:
        print("Новых изменений для коммита нет")
        return
    git("commit", "-m", f"logs: {LABEL} {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    git("push")
    print("Логи отправлены")


if __name__ == "__main__":
    try: main()
    except Exception as exc:
        print(f"Ошибка синхронизации: {exc}", file=sys.stderr)
        raise SystemExit(1)
