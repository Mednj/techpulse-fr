from __future__ import annotations

import httpx
import pytest
import respx
from typer.testing import CliRunner

from techpulse.cli import app
from techpulse.config import Settings
from techpulse.doctor import Status, check_france_travail, check_ollama

OLLAMA_TAGS = "http://localhost:11434/api/tags"


@respx.mock
def test_ollama_model_present() -> None:
    respx.get(OLLAMA_TAGS).mock(
        return_value=httpx.Response(200, json={"models": [{"name": "qwen2.5:1.5b"}]})
    )
    with httpx.Client() as http:
        result = check_ollama(Settings(), http)
    assert result.status is Status.OK


@respx.mock
def test_ollama_model_missing_is_a_warning() -> None:
    respx.get(OLLAMA_TAGS).mock(return_value=httpx.Response(200, json={"models": []}))
    with httpx.Client() as http:
        result = check_ollama(Settings(), http)
    assert result.status is Status.WARN
    assert "ollama pull" in result.detail


@respx.mock
def test_ollama_down_is_a_warning() -> None:
    respx.get(OLLAMA_TAGS).mock(side_effect=httpx.ConnectError("refused"))
    with httpx.Client() as http:
        result = check_ollama(Settings(), http)
    assert result.status is Status.WARN


def test_france_travail_without_credentials_is_a_warning() -> None:
    with httpx.Client() as http:
        result = check_france_travail(Settings(), http)
    assert result.status is Status.WARN


@respx.mock
def test_france_travail_bad_credentials_fail(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FT_CLIENT_ID", "id")
    monkeypatch.setenv("FT_CLIENT_SECRET", "wrong")
    settings = Settings()
    respx.post(settings.ft_auth_url).mock(return_value=httpx.Response(401, text="denied"))
    with httpx.Client() as http:
        result = check_france_travail(settings, http)
    assert result.status is Status.FAIL


@respx.mock
def test_doctor_command_succeeds_on_a_fresh_machine() -> None:
    respx.get(OLLAMA_TAGS).mock(side_effect=httpx.ConnectError("refused"))
    result = CliRunner().invoke(app, ["doctor"])
    assert result.exit_code == 0, result.output
    assert "[WARN] France Travail API" in result.output


def test_version_command() -> None:
    result = CliRunner().invoke(app, ["version"])
    assert result.exit_code == 0
    assert result.output.strip() == "0.1.0"
