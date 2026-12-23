"""Pagamento informado: o(a) morador(a) avisa que pagou (com comprovante, se quiser).

Nada vira "pago" sozinho: a administração vê nas Pendências e confirma ou recusa.
"""
import uuid
from datetime import date

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.dependencias import administradora_da_api, erro, usuario_da_api
from app.api.contas import espaco_esgotado
from app.config import PASTA_COMPROVANTES, PDF_MAXIMO_MB, TAMANHO_MAXIMO_PDF
from app.database import get_db
from app.models import (TIPOS_COBRANCA_DO_MES, Cobranca, Conta, PagamentoInformado, Usuario,
                        UsuarioApartamento)

router = APIRouter(tags=["Pagamento informado"])

# Comprovante: PDF ou foto. O tipo é conferido pelo começo do arquivo, não pelo nome.
FORMATOS = {
    b"%PDF-": ("pdf", "application/pdf"),
    b"\xff\xd8\xff": ("jpg", "image/jpeg"),
    b"\x89PNG\r\n\x1a\n": ("png", "image/png"),
}
NOMES_TIPO = {"mes": "Cobrança", "internet": "Internet"}


def cobrancas_do_item(db: Session, apartamento_id: int, referencia: str, tipo: str) -> list[Cobranca]:
    """As cobranças daquele item: a do mês (aluguel, água, condomínio, IPTU) ou a internet."""
    tipos = TIPOS_COBRANCA_DO_MES if tipo == "mes" else ("internet",)
    return (
        db.query(Cobranca)
        .join(Conta, Conta.id == Cobranca.conta_id)
        .filter(Cobranca.apartamento_id == apartamento_id, Conta.referencia == referencia, Conta.tipo.in_(tipos))
        .all()
    )


def resolver_os_ja_pagos(db: Session) -> None:
    """Se a administração já marcou como paga por outro caminho, o aviso sai das pendências."""
    for informado in db.query(PagamentoInformado).filter(PagamentoInformado.situacao == "pendente").all():
        cobrancas = cobrancas_do_item(db, informado.apartamento_id, informado.referencia, informado.tipo)
        if cobrancas and all(c.paga for c in cobrancas):
            informado.situacao = "confirmado"


def em_resposta(db: Session, informado: PagamentoInformado) -> dict:
    cobrancas = cobrancas_do_item(db, informado.apartamento_id, informado.referencia, informado.tipo)
    aberto = sum(c.valor_centavos for c in cobrancas if not c.paga) / 100
    return {
        "id": informado.id,
        "apartamento_id": informado.apartamento_id,
        "apartamento_numero": informado.apartamento.numero,
        "morador_nome": informado.usuario.nome,
        "referencia": informado.referencia,
        "tipo": informado.tipo,
        "situacao": informado.situacao,
        "criado_em": informado.criado_em,
        "tem_comprovante": bool(informado.arquivo),
        "em_aberto": aberto,
    }


class PagamentoInformadoSaida(BaseModel):
    id: int
    apartamento_id: int
    apartamento_numero: str
    morador_nome: str
    referencia: str
    tipo: str
    situacao: str
    criado_em: object
    tem_comprovante: bool
    em_aberto: float


class Confirmar(BaseModel):
    paga_em: date | None = None  # opcional, como no "Marcar paga"


# ---------- Morador(a) ----------

@router.post("/painel/pagamento-informado", response_model=PagamentoInformadoSaida)
async def informar_pagamento(
    apartamento_id: int = Form(...),
    referencia: str = Form(...),
    tipo: str = Form(...),
    comprovante: UploadFile | None = File(None),
    usuario: Usuario = Depends(usuario_da_api),
    db: Session = Depends(get_db),
):
    if tipo not in NOMES_TIPO:
        erro("Tipo de cobrança inválido.")
    do_usuario = db.query(UsuarioApartamento).filter_by(usuario_id=usuario.id, apartamento_id=apartamento_id).first()
    if do_usuario is None:
        erro("Este apartamento não é seu.", 403)
    cobrancas = cobrancas_do_item(db, apartamento_id, referencia, tipo)
    if not cobrancas:
        erro("Não encontrei esta cobrança.", 404)
    if all(c.paga for c in cobrancas):
        erro("Esta cobrança já está paga.")
    ja_informado = db.query(PagamentoInformado).filter_by(
        apartamento_id=apartamento_id, referencia=referencia, tipo=tipo, situacao="pendente").first()
    if ja_informado is not None:
        erro("O pagamento desta cobrança já foi informado e está aguardando confirmação.")

    arquivo = nome_original = None
    if comprovante is not None and comprovante.filename:
        conteudo = await comprovante.read(TAMANHO_MAXIMO_PDF + 1)
        if len(conteudo) > TAMANHO_MAXIMO_PDF:
            erro(f"O comprovante é grande demais (máximo de {PDF_MAXIMO_MB:g} MB).")
        formato = next((f for inicio, f in FORMATOS.items() if conteudo.startswith(inicio)), None)
        if formato is None:
            erro("O comprovante precisa ser um PDF ou uma foto (JPG ou PNG).")
        mensagem_espaco = espaco_esgotado(len(conteudo))
        if mensagem_espaco:
            erro(mensagem_espaco, 507)
        PASTA_COMPROVANTES.mkdir(parents=True, exist_ok=True)
        arquivo = f"{uuid.uuid4().hex}.{formato[0]}"  # aleatório: ninguém adivinha o nome
        (PASTA_COMPROVANTES / arquivo).write_bytes(conteudo)
        nome_original = comprovante.filename[:200]

    informado = PagamentoInformado(usuario_id=usuario.id, apartamento_id=apartamento_id, referencia=referencia,
                                   tipo=tipo, arquivo=arquivo, nome_original=nome_original)
    db.add(informado)
    db.commit()
    return em_resposta(db, informado)


# ---------- Administração ----------

admin = APIRouter(prefix="/admin/pagamentos-informados", dependencies=[Depends(administradora_da_api)])


@admin.get("", response_model=list[PagamentoInformadoSaida])
def listar_pendentes(db: Session = Depends(get_db)):
    resolver_os_ja_pagos(db)
    db.commit()
    pendentes = (
        db.query(PagamentoInformado)
        .filter(PagamentoInformado.situacao == "pendente")
        .order_by(PagamentoInformado.criado_em)
        .all()
    )
    return [em_resposta(db, p) for p in pendentes]


@admin.get("/{informado_id}/comprovante")
def ver_comprovante(informado_id: int, db: Session = Depends(get_db)):
    informado = db.get(PagamentoInformado, informado_id)
    if informado is None or not informado.arquivo:
        erro("Comprovante não encontrado.", 404)
    caminho = PASTA_COMPROVANTES / informado.arquivo
    if not caminho.is_file():
        erro("O arquivo do comprovante não foi encontrado no servidor.", 404)
    extensao = informado.arquivo.rsplit(".", 1)[-1]
    tipo = {"pdf": "application/pdf", "jpg": "image/jpeg", "png": "image/png"}[extensao]
    nome = f"comprovante-apto-{informado.apartamento.numero}-{informado.tipo}-{informado.referencia}.{extensao}"
    return FileResponse(caminho, media_type=tipo, filename=nome, content_disposition_type="inline")


@admin.post("/{informado_id}/confirmar", response_model=PagamentoInformadoSaida)
def confirmar(informado_id: int, dados: Confirmar, db: Session = Depends(get_db)):
    """Marca a cobrança como paga (a data é opcional) e tira o aviso das pendências."""
    informado = db.get(PagamentoInformado, informado_id)
    if informado is None:
        erro("Aviso de pagamento não encontrado.", 404)
    for cobranca in cobrancas_do_item(db, informado.apartamento_id, informado.referencia, informado.tipo):
        if not cobranca.paga:
            cobranca.paga = True
            cobranca.paga_em = dados.paga_em
    informado.situacao = "confirmado"
    db.commit()
    return em_resposta(db, informado)


@admin.post("/{informado_id}/recusar", response_model=PagamentoInformadoSaida)
def recusar(informado_id: int, db: Session = Depends(get_db)):
    """A cobrança continua em aberto; o(a) morador(a) pode avisar de novo."""
    informado = db.get(PagamentoInformado, informado_id)
    if informado is None:
        erro("Aviso de pagamento não encontrado.", 404)
    informado.situacao = "recusado"
    db.commit()
    return em_resposta(db, informado)
