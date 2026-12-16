"""Anexar o PDF da CORSAN a uma conta de água que já foi lançada sem ele (dados fictícios)."""

import asyncio

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.api.contas as contas
from app.database import Base
from app.models import Apartamento, Cobranca, Conta
from tests.test_leitura_pdf import FATURA_AGUA  # fatura de 11/2026, vence 11/12/2026


class Arquivo:
    filename = "Agua - 2026-11.pdf"

    async def read(self, tamanho=-1):
        return b"%PDF-1.4 conta de teste"


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(contas, "PASTA_CONTAS", tmp_path)
    monkeypatch.setattr(contas, "extrair_texto", lambda conteudo, layout=False: (FATURA_AGUA, None))
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    s = sessionmaker(bind=engine)()
    apto = Apartamento(numero="101", ativo=True)
    s.add(apto)
    s.flush()
    # Conta da planilha: valores e cobranças, sem o PDF
    conta = Conta(tipo="agua", referencia="2026-12", valor_total_centavos=100000, arquivo="")
    conta.cobrancas.append(Cobranca(apartamento_id=apto.id, valor_centavos=100000, paga=True))
    s.add(conta)
    s.commit()
    return s


def anexar(db, referencia):
    return asyncio.run(contas.anexar_pdf_agua(referencia=referencia, arquivo=Arquivo(), db=db))


def test_anexa_sem_mexer_nos_valores(db, tmp_path):
    resposta = anexar(db, "2026-12")
    conta = db.query(Conta).one()
    assert conta.arquivo and (tmp_path / conta.arquivo).exists()
    assert conta.valor_total_centavos == 100000 and conta.cobrancas[0].paga
    assert str(conta.vencimento) == "2026-12-11"
    assert resposta["id"] == conta.id


def test_recusa_pdf_de_outro_mes_e_conta_que_ja_tem_pdf(db):
    db.add(Conta(tipo="agua", referencia="2027-01", valor_total_centavos=1, arquivo=""))
    db.commit()
    with pytest.raises(HTTPException) as falha:
        anexar(db, "2027-01")  # a fatura de 11/2026 é da cobrança de 12/2026
    assert "fatura de 11/2026" in falha.value.detail
    anexar(db, "2026-12")
    with pytest.raises(HTTPException) as falha:
        anexar(db, "2026-12")
    assert falha.value.status_code == 409


def test_conta_nao_lancada(db):
    with pytest.raises(HTTPException) as falha:
        anexar(db, "2025-01")
    assert falha.value.status_code == 404
