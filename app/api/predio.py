from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api import esquemas
from app.api.dependencias import administradora_da_api, erro
from app.database import get_db
from app.regras import conferir_endereco, obter_predio

router = APIRouter(
    prefix="/admin/predio",
    tags=["Prédio"],
    dependencies=[Depends(administradora_da_api)],
)


@router.get("", response_model=esquemas.Predio)
def ver(db: Session = Depends(get_db)):
    predio = obter_predio(db)
    db.commit()  # grava a linha do prédio caso tenha sido criada agora
    return predio


@router.put("", response_model=esquemas.Predio)
def salvar(dados: esquemas.PredioEntrada, db: Session = Depends(get_db)):
    predio = obter_predio(db)

    uf, cep, mensagem = conferir_endereco(dados.uf, dados.cep)
    if mensagem:
        erro(mensagem)

    def limpo(texto: str | None):
        return (texto or "").strip() or None

    predio.nome = limpo(dados.nome)
    predio.logradouro = limpo(dados.logradouro)
    predio.numero = limpo(dados.numero)
    predio.bairro = limpo(dados.bairro)
    predio.cidade = limpo(dados.cidade)
    predio.uf = uf or None
    predio.cep = cep or None
    db.commit()
    return predio
