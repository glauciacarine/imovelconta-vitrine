import hashlib
import hmac
import re
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.config import SECRET_KEY

password_hasher = PasswordHasher()

def gerar_hash_senha(senha: str) -> str:
    return password_hasher.hash(senha)

def verificar_senha(senha: str, senha_hash: str) -> bool:
    try:
        return password_hasher.verify(senha_hash, senha)
    except VerifyMismatchError:
        return False


def marca_da_senha(senha_hash: str) -> str:
    """Código guardado no login, que muda junto com a senha.

    Quando a senha é trocada, a marca dos logins antigos deixa de bater e todos os aparelhos
    saem. Não dá para descobrir a senha por ela.
    """
    return hmac.new(SECRET_KEY.encode(), senha_hash.encode(), hashlib.sha256).hexdigest()[:32]


# Letras minúsculas sem acento, números, ponto, hífen e sublinhado (3 a 30)
PADRAO_LOGIN = re.compile(r"[a-z0-9._-]{3,30}")


def login_valido(login: str) -> bool:
    return PADRAO_LOGIN.fullmatch(login) is not None


# Letras e números fáceis de ler (sem 0/o, 1/l/i, que se confundem)
_CARACTERES_PROVISORIOS = "abcdefghjkmnpqrstuvwxyz23456789"


def gerar_senha_provisoria() -> str:
    """Senha aleatória no formato "k7m4-p9xt", fácil de ditar e difícil de adivinhar."""
    partes = ["".join(secrets.choice(_CARACTERES_PROVISORIOS) for _ in range(4)) for _ in range(2)]
    return "-".join(partes)
