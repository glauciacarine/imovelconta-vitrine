"""Cobranças → Pix: a chave Pix de cada cobrança (cobrança do mês e internet).

Cada chave tem o tipo (CPF, CNPJ, e-mail, celular ou aleatória) e o nome de quem recebe,
para a pessoa conferir antes de pagar. Aparece no painel dos(as) Moradores(as) para copiar.
"""
import re

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api import esquemas
from app.api.dependencias import administradora_da_api, erro
from app.database import get_db
from app.models import ChavePix

router = APIRouter(prefix="/admin/pix", tags=["Pix"], dependencies=[Depends(administradora_da_api)])

COBRANCAS = {"mes": "Cobrança do mês", "internet": "Internet"}
TIPOS = {"cpf": "CPF", "cnpj": "CNPJ", "email": "E-mail", "celular": "Celular", "aleatoria": "Chave aleatória"}


def _digitos_verificadores_ok(numeros: str, pesos_1: list[int], pesos_2: list[int]) -> bool:
    if len(set(numeros)) == 1:
        return False
    for pesos in (pesos_1, pesos_2):
        tamanho = len(pesos)
        soma = sum(int(n) * p for n, p in zip(numeros[:tamanho], pesos))
        resto = soma % 11
        digito = 0 if resto < 2 else 11 - resto
        if int(numeros[tamanho]) != digito:
            return False
    return True


def normalizar_chave(tipo: str, chave: str) -> tuple[str, str | None]:
    """Confere a chave pelo tipo e devolve (chave sem pontuação, mensagem de erro)."""
    chave = (chave or "").strip()
    digitos = re.sub(r"\D", "", chave)
    if tipo == "cpf":
        if len(digitos) != 11 or not _digitos_verificadores_ok(digitos, list(range(10, 1, -1)), list(range(11, 1, -1))):
            return "", "CPF inválido. Confira os 11 números."
        return digitos, None
    if tipo == "cnpj":
        p1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
        if len(digitos) != 14 or not _digitos_verificadores_ok(digitos, p1, [6] + p1):
            return "", "CNPJ inválido. Confira os 14 números."
        return digitos, None
    if tipo == "celular":
        if len(digitos) == 13 and digitos.startswith("55"):
            digitos = digitos[2:]
        if len(digitos) != 11:
            return "", "Celular inválido. Use o DDD e os 9 números, por exemplo (54) 99999-9999."
        return digitos, None
    if tipo == "email":
        chave = chave.lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", chave) or len(chave) > 77:
            return "", "E-mail inválido."
        return chave, None
    if tipo == "aleatoria":
        texto = re.sub(r"[^0-9a-fA-F]", "", chave).lower()
        if len(texto) != 32:
            return "", "Chave aleatória inválida. Ela tem 32 letras e números (com ou sem os tracinhos)."
        return f"{texto[:8]}-{texto[8:12]}-{texto[12:16]}-{texto[16:20]}-{texto[20:]}", None
    return "", "Escolha o tipo da chave."


def formatada(tipo: str, chave: str) -> str:
    if tipo == "cpf" and len(chave) == 11:
        return f"{chave[:3]}.{chave[3:6]}.{chave[6:9]}-{chave[9:]}"
    if tipo == "cnpj" and len(chave) == 14:
        return f"{chave[:2]}.{chave[2:5]}.{chave[5:8]}/{chave[8:12]}-{chave[12:]}"
    if tipo == "celular" and len(chave) == 11:
        return f"({chave[:2]}) {chave[2:7]}-{chave[7:]}"
    return chave


def em_resposta(chave: ChavePix) -> dict:
    return {
        "id": chave.id, "cobranca": chave.cobranca, "tipo": chave.tipo, "tipo_nome": TIPOS.get(chave.tipo, ""),
        "chave": chave.chave, "chave_formatada": formatada(chave.tipo, chave.chave), "nome": chave.nome,
    }


def chaves_do_painel(db: Session) -> dict:
    """{"mes": ..., "internet": ...} para o painel dos(as) Moradores(as)."""
    return {c.cobranca: em_resposta(c) for c in db.query(ChavePix).all()}


@router.get("", response_model=list[esquemas.ChavePixSaida])
def listar(db: Session = Depends(get_db)):
    ordem = list(COBRANCAS)
    chaves = sorted(db.query(ChavePix).all(), key=lambda c: ordem.index(c.cobranca) if c.cobranca in ordem else 9)
    return [em_resposta(c) for c in chaves]


def _preencher(chave: ChavePix, dados: esquemas.ChavePixEntrada) -> None:
    if dados.cobranca not in COBRANCAS:
        erro("Escolha a cobrança desta chave.")
    valor, mensagem = normalizar_chave(dados.tipo, dados.chave)
    if mensagem:
        erro(mensagem)
    nome = (dados.nome or "").strip()
    if not nome:
        erro("Informe o nome de quem recebe.")
    chave.cobranca, chave.tipo, chave.chave, chave.nome = dados.cobranca, dados.tipo, valor, nome[:100]


@router.post("", response_model=esquemas.ChavePixSaida)
def criar(dados: esquemas.ChavePixEntrada, db: Session = Depends(get_db)):
    if db.query(ChavePix).filter_by(cobranca=dados.cobranca).first():
        erro(f"{COBRANCAS.get(dados.cobranca, 'Esta cobrança')} já tem uma chave Pix. Edite a que está na lista.")
    chave = ChavePix()
    _preencher(chave, dados)
    db.add(chave)
    db.commit()
    return em_resposta(chave)


@router.put("/{chave_id}", response_model=esquemas.ChavePixSaida)
def atualizar(chave_id: int, dados: esquemas.ChavePixEntrada, db: Session = Depends(get_db)):
    chave = db.get(ChavePix, chave_id)
    if chave is None:
        erro("Chave Pix não encontrada.", 404)
    outra = db.query(ChavePix).filter(ChavePix.cobranca == dados.cobranca, ChavePix.id != chave_id).first()
    if outra:
        erro(f"{COBRANCAS.get(dados.cobranca, 'Esta cobrança')} já tem outra chave Pix.")
    _preencher(chave, dados)
    db.commit()
    return em_resposta(chave)


@router.delete("/{chave_id}", response_model=esquemas.Ok)
def excluir(chave_id: int, db: Session = Depends(get_db)):
    chave = db.get(ChavePix, chave_id)
    if chave is None:
        erro("Chave Pix não encontrada.", 404)
    db.delete(chave)
    db.commit()
    return {"ok": True}
