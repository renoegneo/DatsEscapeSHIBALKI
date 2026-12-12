import json

import pytest

from bot import main


@pytest.mark.parametrize("skip_empty", [False, True])
def test_empty_order_flag_keeps_turn_log_without_sending_post(monkeypatch, tmp_path, skip_empty):
    class OfflineAPI:
        calls = []

        def get_arena(self):
            if getattr(self, "_loaded", False):
                raise KeyboardInterrupt
            self._loaded = True
            return {
                "roundId": "sample", "turnNo": 12, "cells": [[0, 0]], "nextTurnIn": 0,
                "mice": [{"id": "m", "position": [0, 0], "speed": 5, "facing": "right",
                          "pocket": {"coins": 1}}],
            }

        def post_move(self, round_id, turn_no, orders):
            self.calls.append((round_id, turn_no, orders))
            return type("Reply", (), {"status_code": 200, "json": lambda self: {"code": 0}})()

        def reset_turn_count(self):
            return 1

    monkeypatch.setenv("DATS_SKIP_EMPTY_POST", "1" if skip_empty else "0")
    monkeypatch.setattr(main, "GameAPI", OfflineAPI)
    monkeypatch.setattr(main.config, "LOGS_DIR", tmp_path)
    main.run()

    folder = next(tmp_path.iterdir())
    turn = json.loads((folder / "turns.jsonl").read_text(encoding="utf-8"))
    summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
    assert turn["turnNo"] == 12 and turn["orders"] == []
    if skip_empty:
        assert OfflineAPI.calls == []
        assert turn["moveHttpStatus"] is None
        assert "no_verified_route=1" in (folder / "bot.log").read_text(encoding="utf-8")
        assert summary["enabledFlags"] == ["DATS_SKIP_EMPTY_POST"]
    else:
        assert OfflineAPI.calls == [("sample", 12, [])]
        assert turn["moveHttpStatus"] == 200
        assert summary["enabledFlags"] == []

def test_bad_url_fails_before_api_creation(monkeypatch):
    monkeypatch.setattr(main.config, "BASE_URL", r"https\://games-test.datsteam.dev")
    monkeypatch.setattr(main, "GameAPI", lambda: pytest.fail("API must not be created"))
    with pytest.raises(ValueError, match="BASE_URL"):
        main.run()


def test_connection_errors_visible_before_round(monkeypatch, capsys):
    class OfflineAPI:
        def get_arena(self):
            raise ConnectionError("offline")
    monkeypatch.setattr(main, "GameAPI", OfflineAPI)
    monkeypatch.setattr(main.config, "MAX_CONSECUTIVE_ERRORS", 1)
    main.run()
    output = capsys.readouterr().out
    assert "ConnectionError" in output
    assert "1/1" in output
