import pytest
from pydantic import ValidationError

from kibitz.config import Environment, Settings


def test_defaults_are_dev(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ENV", raising=False)
    settings = Settings()
    assert settings.env is Environment.DEV
    assert not settings.is_prod


def test_reads_environment_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENV", "prod")
    monkeypatch.setenv("GIT_SHA", "abc1234")
    settings = Settings()
    assert settings.is_prod
    assert settings.git_sha == "abc1234"


def test_rejects_unknown_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENV", "staging")
    with pytest.raises(ValidationError):
        Settings()
