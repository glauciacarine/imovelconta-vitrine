"""Gerar de novo só um apartamento no Resumo do mês."""

from datetime import date

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.contas import refazer_um_apartamento
from app.api.esquemas import RefazerApto
from app.database import Base
from app.models import AluguelHistorico, Apartamento, Cobranca, Conta

MES = f"{date.today().year + 1}-01"  # um mês que vem: pode gerar de novo


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    s = sessionmaker(bind=engine)()
    a = Apartamento(numero="101", ativo=True, valor_condominio_centavos=5000)
    b = Apartamento(numero="102", ativo=True)
    s.add_all([a, b])
    s.flush()
    s.add_all([AluguelHistorico(apartamento_id=a.id, valor_centavos=120000),
               AluguelHistorico(apartamento_id=b.id, valor_centavos=90000)])
    aluguel = Conta(tipo="aluguel", referencia=MES, valor_total_centavos=200000, arquivo="")
    aluguel.cobrancas += [Cobranca(apartamento_id=a.id, valor_centavos=110000, morador_nome="Antiga"),
                          Cobranca(apartamento_id=b.id, valor_centavos=90000, morador_nome="Outra")]
    s.add(aluguel)
    s.commit()
    return s


def apto(db, numero):
    return db.query(Apartamento).filter_by(numero=numero).one()


def cobranca(db, tipo, numero):
    conta = db.query(Conta).filter_by(tipo=tipo, referencia=MES).first()
    return next((c for c in conta.cobrancas if c.apartamento_id == apto(db, numero).id), None) if conta else None


def test_so_aquele_apto_muda(db):
    db.query(Cobranca).filter_by(morador_nome="Outra").one().valor_centavos = 77777  # ajuste à mão no 102
    db.commit()
    r = refazer_um_apartamento(RefazerApto(referencia=MES, apartamento_id=apto(db, "101").id), db)
    assert cobranca(db, "aluguel", "101").valor_centavos == 120000          # voltou ao cadastro
    assert cobranca(db, "condominio", "101").valor_centavos == 5000         # o que faltava foi criado
    assert cobranca(db, "aluguel", "102").valor_centavos == 77777           # o outro não mudou
    assert db.query(Conta).filter_by(tipo="aluguel", referencia=MES).one().valor_total_centavos == 197777
    assert "Apto 101" in r["mensagem"]


def test_paga_pede_confirmacao_e_continua_paga(db):
    c = cobranca(db, "aluguel", "101")
    c.paga = True
    db.commit()
    with pytest.raises(HTTPException) as falha:
        refazer_um_apartamento(RefazerApto(referencia=MES, apartamento_id=apto(db, "101").id), db)
    assert falha.value.status_code == 409
    assert cobranca(db, "aluguel", "101").valor_centavos == 110000          # nada mudou ainda
    refazer_um_apartamento(RefazerApto(referencia=MES, apartamento_id=apto(db, "101").id, confirmar=True), db)
    c = cobranca(db, "aluguel", "101")
    assert (c.valor_centavos, c.paga) == (120000, True)


def test_inativo_tira_as_cobrancas(db):
    apto(db, "101").ativo = False
    db.commit()
    refazer_um_apartamento(RefazerApto(referencia=MES, apartamento_id=apto(db, "101").id), db)
    assert cobranca(db, "aluguel", "101") is None
    assert cobranca(db, "aluguel", "102") is not None
