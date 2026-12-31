"""Configuração dos testes: as regras não precisam de banco nem do .env de verdade."""

import os
import sys
from pathlib import Path

# O app exige uma SECRET_KEY ao ser importado; nos testes, qualquer valor serve
os.environ.setdefault("SECRET_KEY", "chave-so-para-os-testes")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from app import registro  # noqa: E402


@pytest.fixture(autouse=True)
def registro_de_erros_separado(tmp_path, monkeypatch):
    """Os testes provocam erros de propósito: não podem ir para o logs/erros.log de verdade."""
    monkeypatch.setattr(registro, "PASTA_LOGS", tmp_path / "logs-dos-testes")
