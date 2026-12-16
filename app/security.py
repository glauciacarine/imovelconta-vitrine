import secrets
import re

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

password_hasher = PasswordHasher()

def gerar_hash_senha(senha: str) -> str:
    return password_hasher.hash(senha)

def verificar_senha(senha: str, senha_hash: str) -> bool:
    try:
        return password_hasher.verify(senha_hash, senha)
    except VerifyMismatchError:
        return False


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
