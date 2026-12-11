import argparse
from bisect import bisect_left
from datetime import datetime, timezone
import gzip
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
import time
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen
import zlib

HERE = Path(__file__).resolve().parent
STATS_URL = "https://games-test.datsteam.dev/stats/ratrace"
FILES = ("raw.jsonl.gz", "turns.jsonl", "moves_diff.jsonl")


def iso(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat()


def log_file(folder, name):
    path = folder / name
    return path if path.is_file() and path.resolve().parent == folder else None


def read_log(path):
    if path is None:
        return []
    data = path.read_bytes()
    if path.suffix == ".gz":
        # The writer flushes each turn but may never write the final gzip footer.
        chunks = []
        while data:
            decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
            for offset in range(0, len(data), 16384):
                try:
                    chunks.append(decoder.decompress(data[offset:offset + 16384]))
                except zlib.error:
                    data = b""
                    break
                if decoder.eof:
                    data = decoder.unused_data + data[offset + 16384:]
                    break
            else:
                break
        data = b"".join(chunks)
    records = []
    for line in data.splitlines():
        try:
            row = json.loads(line)
        except (ValueError, UnicodeError):
            continue
        if isinstance(row, dict):
            records.append(row)
    return records


def turn_key(row):
    return row.get("roundId", row.get("roundID")), row.get("turnNo", row.get("turn"))


def mouse_id(order):
    return order.get("id", order.get("mouseId"))


class Recording:
    def __init__(self, paths, updated):
        raw, turns, diffs = map(read_log, paths)
        self.updated = updated
        self.frames = {turn_key(row): row for row in raw
                       if isinstance(turn_key(row)[0], str) and type(turn_key(row)[1]) is int}
        self.keys = sorted(self.frames)
        self.orders = {}
        self.turn_rows = {}
        for row in turns:
            key = turn_key(row)
            if isinstance(key[0], str) and type(key[1]) is int:
                self.turn_rows[key] = row
                self.orders[key] = {mouse_id(order): order for order in row.get("orders") or []}
        self.results = {}
        self.stops = {}
        dispatches = {}
        for round_id, turn in sorted(self.orders):
            dispatches.setdefault(round_id, []).append(turn)
        rounds_at_turn = {}
        for round_id, turn in self.keys:
            rounds_at_turn.setdefault(turn, []).append(round_id)
        for diff in diffs:
            result_round, receipt = turn_key(diff)
            if type(receipt) is not int:
                continue
            candidates = rounds_at_turn.get(receipt, [])
            if result_round is None:
                result_round = candidates[0] if len(candidates) == 1 else None
            if (result_round, receipt) not in self.frames:
                continue
            dispatched = dispatches.get(result_round, [])
            index = bisect_left(dispatched, receipt)
            if not index:
                continue
            sent = dispatched[index - 1]
            mouse = diff.get("mouseId")
            order = self.orders[result_round, sent].get(mouse)
            if order is not None and (diff.get("command") is None or diff["command"] == order):
                self.results[result_round, sent, mouse] = {
                    **{key: diff.get(key) for key in ("requested", "steps", "completed", "reason", "position")},
                    "observedTurn": receipt,
                }
                if diff.get("reason") and diff["reason"] != "missing_from_moves":
                    self.stops.setdefault((result_round, receipt), []).append({
                        "turn": receipt, "kind": "stop", "type": diff["reason"],
                        "mouse": mouse, "position": diff.get("position"),
                        "sentTurn": sent, "steps": diff.get("steps"),
                        "requested": diff.get("requested"),
                    })

    def frame(self, index):
        round_id, turn = self.keys[index]
        raw = self.frames[round_id, turn]
        terrain = {}
        discovered_traps = {}
        roster = {}
        history = []
        events = []
        dead = set()
        for frame_index, key in enumerate(self.keys[:index + 1]):
            if key[0] == round_id:
                state = self.frames[key]
                mice = state.get("mice") or []
                deaths = {}
                record = self.turn_rows.get(key, {})
                terrain.update((tuple(p), "floor") for p in state.get("cells") or [])
                terrain.update((tuple(p), "wall") for p in state.get("walls") or [])
                for member in mice:
                    roster[member["id"]] = {**member, "seenTurn": key[1]}
                    hp = member.get("hp")
                    if type(hp) is int:
                        if hp > 0:
                            dead.discard(member["id"])
                        else:
                            deaths[member["id"]] = {"position": member.get("position"), "cause": None}
                history.append({"turn": key[1], "mice": sum(m.get("hp", 0) > 0 for m in mice),
                                "coins": sum((m.get("pocket") or {}).get("coins", 0) for m in mice),
                                "cells": len(terrain), "arenaMs": record.get("arenaResponseMs"),
                                "points": (state.get("counters") or {}).get("points")})
                events.extend({**event, "index": frame_index} for event in self.stops.get(key, []))
                trap_hits = {}
                for event in state.get("trapEvents") or []:
                    trap_hits.setdefault(event.get("mouseId"), set()).add(event.get("type"))
                    events.append({"turn": key[1], "index": frame_index, "kind": "trap", "type": event.get("type"),
                                   "mouse": event.get("mouseId"), "position": event.get("position")})
                    if event.get("type") in {"hatch", "teleport"} and event.get("position"):
                        discovered_traps[tuple(event["position"])] = {
                            "position": event["position"], "type": event["type"],
                            "lastTriggeredTurn": key[1],
                        }
                for move in state.get("moves") or []:
                    identifier = move.get("mouseId")
                    if move.get("alive") is not False or not identifier:
                        continue
                    death = deaths.setdefault(identifier, {"position": move.get("position"), "cause": None})
                    if move.get("reason") == "trap":
                        hits = trap_hits.get(identifier, set())
                        # A teleport can end a move without dealing damage.
                        if hits != {"teleport"}:
                            lethal_hits = hits & {"ball", "hatch"}
                            death["cause"] = next(iter(lethal_hits)) if len(lethal_hits) == 1 else "trap"
                for identifier, death in deaths.items():
                    if identifier not in dead:
                        same_turn_hits = trap_hits.get(identifier, set()) & {"ball", "hatch"}
                        if death["cause"] is None and len(same_turn_hits) == 1:
                            death["sameTurnHit"] = next(iter(same_turn_hits))
                        events.append({"turn": key[1], "index": frame_index, "kind": "death",
                                       "type": "death", "mouse": identifier, **death})
                        dead.add(identifier)
        orders = self.orders.get((round_id, turn), {})
        # Keep important events in view even after a long stretch of routine stops.
        recent = {event_index for event_index in range(max(0, len(events) - 240), len(events))}
        important = [event_index for event_index, event in enumerate(events)
                     if event["kind"] != "stop" or event["type"] == "trap"]
        recent.update(important[-80:])
        return {
            "round": round_id,
            "turn": turn,
            "index": index,
            "count": len(self.keys),
            "updatedAt": self.updated,
            "nextTurnIn": raw.get("nextTurnIn"),
            "status": self.turn_rows.get((round_id, turn), {}).get("moveHttpStatus"),
            "terrain": [[*point, kind] for point, kind in terrain.items()],
            "visible": (raw.get("cells") or []) + (raw.get("walls") or []),
            "mice": raw.get("mice") or [],
            "roster": list(roster.values()),
            "enemy": raw.get("enemy") or [],
            "traps": [*discovered_traps.values(), *(raw.get("traps") or [])],
            "loot": {kind: raw.get(kind) or [] for kind in ("coins", "cheese", "bags")},
            "history": [*history[:-1:max(1, len(history) // 120)], history[-1]],
            "events": [events[event_index] for event_index in sorted(recent, reverse=True)],
            "eventsLimited": len(recent) < len(events),
            "orders": orders,
            "results": {mouse: self.results[round_id, turn, mouse] for mouse in orders
                        if (round_id, turn, mouse) in self.results},
        }


class Logs:
    def __init__(self, root):
        self.root = root.resolve()
        self.cache = {}
        self.lock = threading.Lock()

    def folders(self):
        if not self.root.is_dir():
            return {}
        return {path.name: path for path in sorted(self.root.iterdir(), reverse=True)
                if path.is_dir() and path.resolve().parent == self.root
                and path.resolve() == path and log_file(path, FILES[0])}

    def load(self, folder):
        paths = [log_file(folder, name) for name in FILES]
        stats = [path.stat() if path else None for path in paths]
        signatures = tuple((s.st_mtime_ns, s.st_size) if s else None for s in stats)
        with self.lock:
            entry = self.cache.get(folder)
            if entry is None or entry[0] != signatures:
                recording = Recording(paths, iso(stats[0].st_mtime))
                self.cache[folder] = (signatures, recording)
                return recording
            return entry[1]

    def scan(self):
        # Directory names begin with the start time. An empty new recording
        # leaves the previous readable recording on the Live display.
        return {name: self.load(path) for name, path in self.folders().items()}


def normalize_stats(payload):
    realms = payload.get("realms") if isinstance(payload, dict) else None
    if not isinstance(realms, dict):
        raise ValueError("В ответе отсутствует список раундов.")
    rounds = []
    for identifier, realm in realms.items():
        if not isinstance(realm, dict) or realm.get("game") != "ratrace":
            continue
        teams = [
            {"name": player["player"], "points": (player.get("counters") or {}).get("points"),
             "score": player.get("score")}
            for player in realm.get("players") or []
            if isinstance(player.get("player"), str)
        ]
        teams.sort(key=lambda row: (
            -(row["score"] if isinstance(row["score"], (int, float)) else float("-inf")),
            -(row["points"] if isinstance(row["points"], (int, float)) else float("-inf")),
            row["name"].casefold(),
        ))
        rounds.append({"id": realm.get("realm") or identifier,
                       "startedAt": realm.get("startedAt") or "", "teams": teams})
    return sorted(rounds, key=lambda row: (row["startedAt"], row["id"]), reverse=True)


class Stats:
    def __init__(self):
        self.lock = threading.Lock()
        self.checked = float("-inf")
        self.data = {"rounds": [], "updatedAt": None, "error": None}

    def get(self):
        with self.lock:
            if time.monotonic() - self.checked >= 30:
                try:
                    request = Request(STATS_URL, headers={
                        "Accept": "application/json", "Accept-Encoding": "gzip",
                    })
                    with urlopen(request, timeout=12) as response:
                        encoding = response.headers.get("Content-Encoding", "").lower()
                        if encoding == "gzip":
                            with gzip.GzipFile(fileobj=response) as decoded:
                                body = decoded.read(64_000_001)
                        else:
                            body = response.read(64_000_001)
                        if len(body) > 64_000_000:
                            raise ValueError("Ответ рейтинга превышает допустимый размер.")
                        rounds = normalize_stats(json.loads(body))
                    self.data = {"rounds": rounds, "updatedAt": iso(time.time()), "error": None}
                except (OSError, EOFError, ValueError, TypeError) as error:
                    self.data = {**self.data, "error": str(error)}
                self.checked = time.monotonic()
            return self.data


def handler(logs, stats):
    class Dashboard(BaseHTTPRequestHandler):
        def send(self, status, content_type, body):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def json(self, body, status=200):
            self.send(status, "application/json; charset=utf-8", json.dumps(body, ensure_ascii=False).encode())

        def do_GET(self):
            url = urlsplit(self.path)
            query = parse_qs(url.query)
            if url.path == "/api/stats":
                return self.json(stats.get())
            if url.path in {"/api/recordings", "/api/frame"}:
                try:
                    recordings = {name: log for name, log in logs.scan().items() if log.keys}
                    if url.path == "/api/recordings":
                        return self.json([
                            {"id": name, "count": len(log.keys), "round": log.keys[-1][0]}
                            for name, log in recordings.items()
                        ])
                    name = query.get("recording", [next(iter(recordings), None)])[0]
                    if name not in recordings:
                        return self.json({"error": "Нет записи с доступными кадрами карты."}, 404)
                    recording = recordings[name]
                    index = int(query.get("index", [len(recording.keys) - 1])[0])
                    index = max(0, min(index, len(recording.keys) - 1))
                    return self.json({"recording": name, **recording.frame(index)})
                except ValueError:
                    return self.json({"error": "Некорректный номер кадра."}, 400)
                except OSError:
                    return self.json({"error": "Журнал сейчас недоступен. Повторите обновление."}, 503)
            static = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
                      "/arena-art.js": ("arena-art.js", "text/javascript"),
                      "/style.css": ("style.css", "text/css"),
                      "/mouse-overhead.png": ("mouse-overhead.png", "image/png")}
            if url.path in static:
                filename, kind = static[url.path]
                if not kind.startswith("image/"):
                    kind += "; charset=utf-8"
                return self.send(200, kind, (HERE / filename).read_bytes())
            self.send_error(404)

    return Dashboard


def main():
    parser = argparse.ArgumentParser(description="Локальный дашборд команды «Щибальки».")
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()
    logs = Logs(HERE.parent / "maxut" / "game_logs")
    with ThreadingHTTPServer(("127.0.0.1", args.port), handler(logs, Stats())) as server:
        print(f"DatsEscape: http://localhost:{args.port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()

