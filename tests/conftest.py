"""Configuração dos testes: as regras não precisam de banco nem do .env de verdade."""

import os
import sys
from pathlib import Path

# O app exige uma SECRET_KEY ao ser importado; nos testes, qualquer valor serve
os.environ.setdefault("SECRET_KEY", "chave-so-para-os-testes")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
