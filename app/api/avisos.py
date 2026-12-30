from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api import esquemas
from app.api.dependencias import administradora_da_api, erro
from app.database import get_db
from app.models import Aviso
from app.regras import (
    avisos_em_ordem,
    chave_numero,
    conferir_aviso,
    mover_aviso,
    posicao_para_aviso_novo,
    reordenar_avisos,
)

router = APIRouter(
    prefix="/admin/avisos",
    tags=["Avisos"],
    dependencies=[Depends(administradora_da_api)],
)


def _em_resposta(aviso: Aviso) -> dict:
    apartamentos = sorted(aviso.apartamentos, key=lambda a: chave_numero(a.numero))
    return {
        "id": aviso.id,
        "titulo": aviso.titulo,
        "texto": aviso.texto,
        "apartamento_ids": [a.id for a in apartamentos],
        "apartamento_numeros": [a.numero for a in apartamentos],
        "visivel": aviso.visivel,
        "criado_em": aviso.criado_em,
        "posicao": aviso.posicao,
    }


def _preencher(db: Session, aviso: Aviso, dados: esquemas.AvisoEntrada) -> None:
    titulo, texto, apartamentos, mensagem = conferir_aviso(db, dados.titulo, dados.texto, dados.apartamento_ids)
    if mensagem:
        erro(mensagem)
    aviso.titulo = titulo
    aviso.texto = texto
    aviso.apartamentos = apartamentos
    aviso.apartamento_id = apartamentos[0].id if apartamentos else None


def _buscar(db: Session, aviso_id: int) -> Aviso:
    aviso = db.get(Aviso, aviso_id)
    if aviso is None:
        erro("Aviso não encontrado.", 404)
    return aviso


@router.get("", response_model=list[esquemas.Aviso])
def listar(db: Session = Depends(get_db)):
    return [_em_resposta(a) for a in avisos_em_ordem(db)]


@router.post("", response_model=esquemas.Aviso, status_code=201)
def criar(dados: esquemas.AvisoEntrada, db: Session = Depends(get_db)):
    aviso = Aviso(visivel=True)
    _preencher(db, aviso, dados)
    aviso.posicao = posicao_para_aviso_novo(db)  # aviso novo entra no topo
    db.add(aviso)
    db.commit()
    return _em_resposta(aviso)


# Precisa vir antes de "/{aviso_id}" para "ordem" não ser lido como um id
@router.put("/ordem", response_model=list[esquemas.Aviso])
def salvar_ordem(dados: esquemas.OrdemAvisos, db: Session = Depends(get_db)):
    """Recebe a nova ordem depois de arrastar: {"ids": [3, 1, 2]}."""
    reordenar_avisos(db, dados.ids)
    db.commit()
    return [_em_resposta(a) for a in avisos_em_ordem(db)]


@router.put("/{aviso_id}", response_model=esquemas.Aviso)
def atualizar(aviso_id: int, dados: esquemas.AvisoEntrada, db: Session = Depends(get_db)):
    aviso = _buscar(db, aviso_id)
    _preencher(db, aviso, dados)
    db.commit()
    db.refresh(aviso)
    return _em_resposta(aviso)


@router.post("/{aviso_id}/alternar", response_model=esquemas.Aviso)
def mostrar_ou_ocultar(aviso_id: int, db: Session = Depends(get_db)):
    aviso = _buscar(db, aviso_id)
    aviso.visivel = not aviso.visivel
    db.commit()
    return _em_resposta(aviso)


@router.post("/{aviso_id}/mover", response_model=list[esquemas.Aviso])
def mover(aviso_id: int, dados: esquemas.MoverAviso, db: Session = Depends(get_db)):
    """Setas ↑ e ↓: troca o aviso de lugar com o vizinho."""
    _buscar(db, aviso_id)
    if dados.direcao not in ("cima", "baixo"):
        erro("Direção inválida.")
    mover_aviso(db, aviso_id, dados.direcao)
    db.commit()
    return [_em_resposta(a) for a in avisos_em_ordem(db)]


@router.delete("/{aviso_id}", response_model=esquemas.Ok)
def excluir(aviso_id: int, db: Session = Depends(get_db)):
    db.delete(_buscar(db, aviso_id))
    db.commit()
    return esquemas.Ok()
