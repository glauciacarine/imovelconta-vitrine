"""Administradores: quem pode gerenciar o sistema.

Todos os administradores têm os mesmos poderes. A conta nova recebe uma senha
provisória gerada aqui, e no primeiro acesso a pessoa é obrigada a criar a própria.
"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api import esquemas
from app.api.dependencias import administradora_da_api, erro
from app.database import get_db
from app.models import Usuario
from app.regras import chave_texto, conferir_dados_pessoa
from app.security import gerar_hash_senha, gerar_senha_provisoria

router = APIRouter(prefix="/admin/administradoras", tags=["Administradores"])


def _em_resposta(usuario: Usuario, admin: Usuario) -> dict:
    return {
        "id": usuario.id,
        "nome": usuario.nome,
        "email": usuario.email,
        "login": usuario.login,
        "ativo": usuario.ativo,
        "trocar_senha": usuario.trocar_senha,
        "e_voce": usuario.id == admin.id,
    }


def _buscar_outra(db: Session, usuario_id: int, admin: Usuario) -> Usuario:
    """Busca outra administradora. Ninguém mexe na própria conta por aqui."""
    usuario = db.get(Usuario, usuario_id)
    if usuario is None or not usuario.administrador or (usuario.master and not admin.master):
        erro("Administrador não encontrado.", 404)
    if usuario.id == admin.id:
        erro("Para a sua própria conta, use Trocar senha no menu.")
    return usuario


@router.get("", response_model=list[esquemas.Administradora])
def listar(admin: Usuario = Depends(administradora_da_api), db: Session = Depends(get_db)):
    administradoras = db.query(Usuario).filter(Usuario.administrador == True).all()  # noqa: E712
    # o master não aparece para os outros Administradores
    administradoras = [u for u in administradoras if not u.master or admin.master]
    administradoras.sort(key=lambda u: chave_texto(u.nome))
    return [_em_resposta(u, admin) for u in administradoras]


@router.post("", response_model=esquemas.AdministradoraCriada, status_code=201)
def criar(
    dados: esquemas.AdministradoraEntrada,
    admin: Usuario = Depends(administradora_da_api),
    db: Session = Depends(get_db),
):
    nome = dados.nome.strip()
    email = (dados.email or "").strip().lower() or None
    login = (dados.login or "").strip().lower() or None

    mensagem = conferir_dados_pessoa(db, nome, email, login)
    if mensagem:
        erro(mensagem)

    senha = gerar_senha_provisoria()
    usuario = Usuario(
        nome=nome,
        email=email,
        login=login,
        senha_hash=gerar_hash_senha(senha),
        ativo=True,
        administrador=True,
        trocar_senha=True,  # no primeiro acesso, cria a própria senha
    )
    db.add(usuario)
    db.commit()
    # A senha só aparece nesta resposta: no banco fica guardado apenas o hash
    return {"administradora": _em_resposta(usuario, admin), "senha": senha}


@router.put("/{usuario_id}", response_model=esquemas.Administradora)
def editar(
    usuario_id: int,
    dados: esquemas.AdministradoraEntrada,
    admin: Usuario = Depends(administradora_da_api),
    db: Session = Depends(get_db),
):
    """Edita nome, e-mail e usuário. Vale também para a própria conta."""
    usuario = db.get(Usuario, usuario_id)
    if usuario is None or not usuario.administrador or (usuario.master and not admin.master):
        erro("Administrador não encontrado.", 404)

    nome = dados.nome.strip()
    email = (dados.email or "").strip().lower() or None
    login = (dados.login or "").strip().lower() or None

    mensagem = conferir_dados_pessoa(db, nome, email, login, ignorar_id=usuario.id)
    if mensagem:
        erro(mensagem)

    usuario.nome = nome
    usuario.email = email
    usuario.login = login
    db.commit()
    return _em_resposta(usuario, admin)


@router.post("/{usuario_id}/alternar", response_model=esquemas.Administradora)
def ativar_ou_desativar(
    usuario_id: int,
    admin: Usuario = Depends(administradora_da_api),
    db: Session = Depends(get_db),
):
    usuario = _buscar_outra(db, usuario_id, admin)
    usuario.ativo = not usuario.ativo
    db.commit()
    return _em_resposta(usuario, admin)


@router.post("/{usuario_id}/senha-provisoria", response_model=esquemas.SenhaProvisoria)
def nova_senha_provisoria(
    usuario_id: int,
    admin: Usuario = Depends(administradora_da_api),
    db: Session = Depends(get_db),
):
    usuario = _buscar_outra(db, usuario_id, admin)
    senha = gerar_senha_provisoria()
    usuario.senha_hash = gerar_hash_senha(senha)
    usuario.trocar_senha = True
    db.commit()
    return {"senha": senha}
