import gzip
import json

from tools.replay import replay


def test_replay_truncated_gzip_and_wait_reason(tmp_path):
    mouse = {"id": "m", "position": [0, 0], "facing": "right",
             "pocket": {"coins": 1}, "speed": 5, "hp": 100}
    arena = {"roundId": "offline", "turnNo": 1, "cells": [[0, 0]], "mice": [mouse]}
    content = (json.dumps(arena) + "\n" + '{"roundId":').encode()
    raw = tmp_path / "raw.jsonl.gz"
    raw.write_bytes(gzip.compress(content)[:-5])
    output = tmp_path / "trace.jsonl"
    assert replay(raw, output) == 1
    row = json.loads(output.read_text(encoding="utf-8"))
    assert row["decisionTrace"]["m"] == {
        "role": "carrier", "branch": "verified_carrier",
        "target": None, "reason": "no_verified_route",
    }
    assert row["orders"] == []
    assert row["enabledFlags"] == []
