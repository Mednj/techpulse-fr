from __future__ import annotations

import pytest

from techpulse.config import Settings


def test_defaults_target_cdi_only() -> None:
    settings = Settings()
    assert settings.contract_types == ["CDI"]
    assert not settings.has_ft_credentials


def test_contract_types_are_cleaned(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FT_CONTRACT_TYPES", " cdi, CDD ,,")
    assert Settings().contract_types == ["CDI", "CDD"]


def test_credentials_read_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FT_CLIENT_ID", "id")
    monkeypatch.setenv("FT_CLIENT_SECRET", "secret")
    settings = Settings()
    assert settings.has_ft_credentials
    # The secret must never show up in reprs or logs.
    assert "secret" not in repr(settings.ft_client_secret)
