import os

from bot.environment import load_env


def test_local_settings(tmp_path, monkeypatch, capsys):
    path = tmp_path / ".env"
    monkeypatch.setenv("RUN_LABEL", "shell")
    monkeypatch.delenv("DATS_TEST_VALUE", raising=False)
    load_env(path)
    path.write_text('DATS_TEST_VALUE="a=b#c"\n# ignored\nRUN_LABEL=file\n', encoding="utf-8-sig")
    load_env(path)
    assert os.getenv("DATS_TEST_VALUE") == "a=b#c"
    assert os.getenv("RUN_LABEL") == "shell"
    assert capsys.readouterr() == ("", "")
