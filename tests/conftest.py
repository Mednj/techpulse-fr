from __future__ import annotations

import os
from pathlib import Path

import pytest

from techpulse.config import get_settings

_PREFIXES = (
    "FT_",
    "ADZUNA_",
    "OLLAMA_",
    "LLM_",
    "TELEGRAM_",
    "R2_",
    "WAREHOUSE_",
    "BRONZE_",
    "STATE_",
    "DLT_",
)


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Run every test in an empty folder with no project env vars and no `.env` file."""
    for key in list(os.environ):
        if key.upper().startswith(_PREFIXES):
            monkeypatch.delenv(key, raising=False)
    monkeypatch.chdir(tmp_path)
    get_settings.cache_clear()
