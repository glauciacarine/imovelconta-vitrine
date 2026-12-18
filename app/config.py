import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

NOME_SISTEMA = "ImovelConta"

CAMINHO_BANCO = (BASE_DIR / "imovelconta.db").as_posix()
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{CAMINHO_BANCO}")

# PDFs das contas. Ficam fora do Git e fora de qualquer pasta pública:
# só são entregues pela API, para quem tem permissão.
PASTA_CONTAS = BASE_DIR / "arquivos" / "contas"
# Limites dos PDFs enviados. Na vitrine (demonstração pública) ficam pequenos,
# para ninguém lotar o disco do servidor; dá para mudar pelo ambiente.
PDF_MAXIMO_MB = float(os.getenv("PDF_MAXIMO_MB", "1"))
TAMANHO_MAXIMO_PDF = int(PDF_MAXIMO_MB * 1024 * 1024)
# Espaço total da pasta de PDFs; "0" = sem limite
ESPACO_PDFS_MB = float(os.getenv("ESPACO_PDFS_MB", "20"))

SECRET_KEY = os.getenv("SECRET_KEY")
if not SECRET_KEY:
    raise RuntimeError("SECRET_KEY não definida. Crie o arquivo .env (veja o .env.example).")

PRODUCAO = os.getenv("AMBIENTE", "desenvolvimento") == "producao"