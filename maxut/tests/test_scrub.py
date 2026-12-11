import os
from bot.logger_setup import scrub


def test_scrub_string_and_mapping_and_traceback(monkeypatch):
    monkeypatch.setenv("TOKEN", "secret-123")
    assert scrub("token=secret-123") == "token=***"
    assert scrub({"body": "secret-123", "nested": ["trace secret-123"]}) == {"body": "***", "nested": ["trace ***"]}
    try:
        raise ValueError("secret-123")
    except ValueError as exc:
        import traceback
        assert "secret-123" not in scrub(traceback.format_exc())
