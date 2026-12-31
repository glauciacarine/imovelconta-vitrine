import hmac

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Usuario
from app.regras import pode_entrar
from app.security import marca_da_senha


def usuario_logado(request: Request, db: Session = Depends(get_db)) -> Usuario:
    """Devolve o usuário logado. Na API, quem não está logado recebe 401 (o Angular mostra o login)."""
    usuario_id = request.session.get("usuario_id")
    usuario = db.get(Usuario, usuario_id) if usuario_id else None

    # A senha mudou depois deste login: o acesso termina em todos os aparelhos
    senha_atual = usuario is not None and hmac.compare_digest(
        str(request.session.get("senha", "")), marca_da_senha(usuario.senha_hash))

    if usuario is None or not senha_atual or not pode_entrar(usuario):  # inativo ou já passou da data de saída
        request.session.clear()
        raise HTTPException(status_code=401, detail="Faça login para continuar.")

    return usuario


def usuario_da_api(usuario: Usuario = Depends(usuario_logado)) -> Usuario:
    """Igual ao usuario_logado, mas bloqueia quem ainda está com senha provisória.

    Assim, mesmo que alguém chame a API direto (sem passar pelas telas),
    não consegue usar o sistema antes de criar a própria senha.
    """
    if usuario.trocar_senha:
        raise HTTPException(status_code=403, detail="Crie a sua senha antes de continuar.")
    return usuario


def administradora_da_api(usuario: Usuario = Depends(usuario_da_api)) -> Usuario:
    if not usuario.administrador:
        raise HTTPException(status_code=403, detail="Acesso restrito à administração.")
    return usuario


def master_da_api(usuario: Usuario = Depends(usuario_da_api)) -> Usuario:
    """Só o usuário master (marcado por comando no servidor)."""
    if not getattr(usuario, "master", False):
        raise HTTPException(status_code=404, detail="Página não encontrada.")
    return usuario


def erro(mensagem: str, status: int = 400):
    """Interrompe a requisição devolvendo {"detail": mensagem}."""
    raise HTTPException(status_code=status, detail=mensagem)
