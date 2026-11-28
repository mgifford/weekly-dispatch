import json
from pathlib import Path

from dispatch.cli import main


def test_providers_list_json(capsys):
    code = main(["--json", "providers", "list", "--no-status"])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert any(row["id"] == "kokoro" for row in payload)
    assert any(row["id"] == "mock" for row in payload)


def test_unknown_provider_is_a_clean_error(capsys):
    code = main(["providers", "inspect", "nope"])
    assert code != 0
    assert "Unknown provider" in capsys.readouterr().err


def test_episode_validation_if_pilot_exists(capsys):
    path = Path("episodes/2026-11-26")
    if not (path / "episode.json").exists():
        return
    code = main(["--json", "episode", "validate", str(path)])
    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    assert payload["schema_valid"] is True
    assert payload["claim_summary"]["failed"] == 0
