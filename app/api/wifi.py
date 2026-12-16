"""Redes Wi-Fi do prédio e quais apartamentos usam cada uma."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api import esquemas
from app.api.dependencias import administradora_da_api, erro
from app.database import get_db
from app.models import Apartamento, RedeWifi
from app.regras import chave_numero, chave_texto

router = APIRouter(
    prefix="/admin/wifi",
    tags=["Wi-Fi"],
    dependencies=[Depends(administradora_da_api)],
)


def _em_resposta(rede: RedeWifi) -> dict:
    return {
        "id": rede.id,
        "nome": rede.nome,
        "senha": rede.senha,
        "apartamentos": [
            {"id": a.id, "numero": a.numero}
            for a in sorted(rede.apartamentos, key=lambda a: chave_numero(a.numero))
        ],
    }


def _preencher(db: Session, rede: RedeWifi, dados: esquemas.RedeWifiEntrada) -> None:
    nome = dados.nome.strip()
    if not nome:
        erro("Informe o nome da rede.")
    if len(nome) > 100 or len((dados.senha or "").strip()) > 100:
        erro("O nome e a senha podem ter no máximo 100 caracteres.")

    ids = set(dados.apartamento_ids)
    apartamentos = db.query(Apartamento).filter(Apartamento.id.in_(ids)).all() if ids else []
    if len(apartamentos) != len(ids):
        erro("Algum apartamento escolhido não existe mais. Recarregue a página.")

    rede.nome = nome
    rede.senha = (dados.senha or "").strip() or None
    rede.apartamentos = apartamentos


def _buscar(db: Session, rede_id: int) -> RedeWifi:
    rede = db.get(RedeWifi, rede_id)
    if rede is None:
        erro("Rede não encontrada.", 404)
    return rede


@router.get("", response_model=list[esquemas.RedeWifi])
def listar(db: Session = Depends(get_db)):
    redes = db.query(RedeWifi).all()
    redes.sort(key=lambda r: chave_texto(r.nome))
    return [_em_resposta(r) for r in redes]


@router.post("", response_model=esquemas.RedeWifi, status_code=201)
def criar(dados: esquemas.RedeWifiEntrada, db: Session = Depends(get_db)):
    rede = RedeWifi()
    _preencher(db, rede, dados)
    db.add(rede)
    db.commit()
    return _em_resposta(rede)


@router.put("/{rede_id}", response_model=esquemas.RedeWifi)
def editar(rede_id: int, dados: esquemas.RedeWifiEntrada, db: Session = Depends(get_db)):
    rede = _buscar(db, rede_id)
    _preencher(db, rede, dados)
    db.commit()
    return _em_resposta(rede)


@router.delete("/{rede_id}", response_model=esquemas.Ok)
def excluir(rede_id: int, db: Session = Depends(get_db)):
    rede = _buscar(db, rede_id)
    rede.apartamentos = []
    db.delete(rede)
    db.commit()
    return esquemas.Ok()
