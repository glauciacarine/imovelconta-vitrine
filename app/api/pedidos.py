from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api import esquemas
from app.api.dependencias import administradora_da_api, erro
from app.database import get_db
from app.models import Apartamento, PedidoSenha
from app.regras import apartamento_da_pessoa

router = APIRouter(
    prefix="/admin/pedidos-senha",
    tags=["Pedidos de nova senha"],
    dependencies=[Depends(administradora_da_api)],
)


@router.get("", response_model=list[esquemas.PedidoDeSenha])
def listar_pendentes(db: Session = Depends(get_db)):
    """Pedidos feitos em "Esqueci minha senha" que ainda não foram atendidos."""
    pedidos = (
        db.query(PedidoSenha)
        .filter(PedidoSenha.atendido == False)  # noqa: E712
        .order_by(PedidoSenha.criado_em)
        .all()
    )
    resposta = []
    for pedido in pedidos:
        apartamento_id = apartamento_da_pessoa(db, pedido.usuario_id)
        apartamento = db.get(Apartamento, apartamento_id) if apartamento_id else None
        resposta.append({
            "id": pedido.id,
            "usuario_id": pedido.usuario_id,
            "nome": pedido.usuario.nome,
            "apartamento_numero": apartamento.numero if apartamento else None,
            "criado_em": pedido.criado_em,
        })
    return resposta


@router.post("/{pedido_id}/descartar", response_model=esquemas.Ok)
def descartar(pedido_id: int, db: Session = Depends(get_db)):
    """Para pedidos que não precisam de nova senha (ex.: a pessoa lembrou)."""
    pedido = db.get(PedidoSenha, pedido_id)
    if pedido is None:
        erro("Pedido não encontrado.", 404)
    pedido.atendido = True
    db.commit()
    return esquemas.Ok()
