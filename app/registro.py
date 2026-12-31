"""Registro dos erros do servidor, em logs/erros.log, para achar a causa quando algo falhar.

Guarda só: quando, onde, o tipo do erro e as linhas do código por onde ele passou.
A mensagem do erro nunca é gravada, porque pode trazer nomes, valores ou senhas.
O arquivo tem no máximo 500 KB, com 3 cópias antigas.
"""

import logging
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path

from app.config import BASE_DIR

PASTA_LOGS = BASE_DIR / "logs"


def _caminho_no_codigo(falha: BaseException) -> str:
    """"app/api/contas.py:120 listar > ...": só os trechos do próprio sistema (ou o último, se não houver)."""
    trechos = traceback.extract_tb(falha.__traceback__)
    pasta = BASE_DIR / "app"
    nossos = [t for t in trechos if pasta in Path(t.filename).parents] or trechos[-1:]
    return " > ".join(f"{Path(t.filename).name}:{t.lineno} {t.name}" for t in nossos)


def anotar_erro(onde: str, falha: BaseException) -> None:
    """Anota o erro. Nunca levanta outro: se não der para gravar, segue sem anotar."""
    try:
        PASTA_LOGS.mkdir(exist_ok=True)
        saida = RotatingFileHandler(PASTA_LOGS / "erros.log", maxBytes=500_000, backupCount=3, encoding="utf-8")
        try:
            saida.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%Y-%m-%d %H:%M:%S"))
            texto = f"[{onde}] {type(falha).__name__} em {_caminho_no_codigo(falha) or '(sem linha)'}"
            saida.emit(logging.LogRecord("imovelconta", logging.ERROR, "", 0, texto, None, None))
        finally:
            saida.close()
    except Exception:  # noqa: BLE001 - o registro nunca pode atrapalhar o sistema
        pass
