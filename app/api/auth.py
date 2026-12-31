from fastapi import APIRouter, Depends, Request
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.dependencias import erro, usuario_logado
from app.api.esquemas import LoginEntrada, Ok, PedidoDeSenhaEntrada, TrocaDeSenha, UsuarioSessao
from app.database import get_db
from app.models import Apartamento, PedidoSenha, Usuario
from app.estatisticas import registrar_entrada
from app.regras import acesso_encerrado, apartamento_da_pessoa, pode_entrar
from app.security import gerar_hash_senha, marca_da_senha, verificar_senha

router = APIRouter(prefix="/auth", tags=["Login"])


@router.post("/login", response_model=UsuarioSessao)
def entrar(dados: LoginEntrada, request: Request, db: Session = Depends(get_db)):
    """Confere e-mail/usuário e senha e guarda o login no cookie de sessão."""
    identificador = dados.identificador.strip().lower()
    usuario = (
        db.query(Usuario)
        .filter(or_(Usuario.email == identificador, Usuario.login == identificador))
        .first()
    )

    if usuario is None or not verificar_senha(dados.senha, usuario.senha_hash):
        erro("Usuário/e-mail ou senha inválidos.", 401)

    if not usuario.ativo:
        erro("Usuário inativo.", 403)

    if acesso_encerrado(usuario):
        erro("Seu acesso foi encerrado depois da data de saída do apartamento.", 403)

    request.session["usuario_id"] = usuario.id
    request.session["senha"] = marca_da_senha(usuario.senha_hash)  # muda se a senha for trocada
    numero = apartamento_da_pessoa(db, usuario.id)
    registrar_entrada(usuario, db.get(Apartamento, numero).numero if numero else None)
    return usuario


@router.post("/logout", response_model=Ok)
def sair(request: Request):
    request.session.clear()
    return Ok()


@router.get("/eu", response_model=UsuarioSessao)
def quem_sou_eu(usuario: Usuario = Depends(usuario_logado)):
    """O Angular chama ao abrir, para saber se já existe alguém logado."""
    return usuario


@router.post("/senha", response_model=Ok)
def trocar_senha(
    dados: TrocaDeSenha,
    usuario: Usuario = Depends(usuario_logado),  # aceita quem está com senha provisória
    db: Session = Depends(get_db),
):
    """A própria pessoa troca a senha (precisa da atual) e sai de todos os aparelhos, inclusive deste."""
    # Senha atual errada responde 400 (e não 401), para o Angular não encerrar a sessão
    if not verificar_senha(dados.senha_atual, usuario.senha_hash):
        erro("A senha atual está incorreta.")

    if len(dados.nova_senha) < 8:
        erro("A nova senha precisa ter pelo menos 8 caracteres.")

    if dados.nova_senha == dados.senha_atual:
        erro("A nova senha precisa ser diferente da atual.")

    usuario.senha_hash = gerar_hash_senha(dados.nova_senha)
    usuario.trocar_senha = False  # agora a senha é dela
    db.commit()
    return Ok()


@router.post("/pedir-senha", response_model=Ok)
def pedir_nova_senha(dados: PedidoDeSenhaEntrada, db: Session = Depends(get_db)):
    """ "Esqueci minha senha": registra o pedido para a administração ver.

    A resposta é sempre a mesma, exista ou não o usuário. Assim ninguém consegue
    usar esta tela para descobrir quais e-mails ou usuários estão cadastrados.
    """
    identificador = dados.identificador.strip().lower()
    usuario = (
        db.query(Usuario)
        .filter(or_(Usuario.email == identificador, Usuario.login == identificador))
        .first()
    )

    if usuario is not None and pode_entrar(usuario):
        ja_pediu = (
            db.query(PedidoSenha)
            .filter(PedidoSenha.usuario_id == usuario.id, PedidoSenha.atendido == False)  # noqa: E712
            .first()
        )
        if not ja_pediu:  # não repete o pedido se a pessoa clicar várias vezes
            db.add(PedidoSenha(usuario_id=usuario.id))
            db.commit()

    return Ok()
