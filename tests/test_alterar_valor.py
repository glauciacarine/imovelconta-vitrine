"""Ajuste à mão do valor de um apartamento no Resumo do mês."""

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.contas import alterar_valor
from app.api.esquemas import AlterarValor
from app.database import Base
from app.models import Apartamento, Cobranca, Conta


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    s = sessionmaker(bind=engine)()
    a, b = Apartamento(numero="101", ativo=True), Apartamento(numero="102", ativo=True)
    s.add_all([a, b])
    s.flush()
    agua = Conta(tipo="agua", referencia="2027-01", valor_total_centavos=103412, arquivo="")
    agua.cobrancas += [Cobranca(apartamento_id=a.id, valor_centavos=7759, taxa_centavos=3037),
                       Cobranca(apartamento_id=b.id, valor_centavos=10120, taxa_centavos=3037)]
    aluguel = Conta(tipo="aluguel", referencia="2027-01", valor_total_centavos=300000, arquivo="")
    aluguel.cobrancas += [Cobranca(apartamento_id=a.id, valor_centavos=150000),
                          Cobranca(apartamento_id=b.id, valor_centavos=150000)]
    s.add_all([agua, aluguel])
    s.commit()
    return s


def cobranca(db, tipo, numero):
    return next(c for c in db.query(Conta).filter_by(tipo=tipo).one().cobrancas if c.apartamento.numero == numero)


def test_agua_muda_so_aquele_apartamento(db):
    resposta = alterar_valor(cobranca(db, "agua", "101").id, AlterarValor(valor="80,00"), db)
    assert cobranca(db, "agua", "101").valor_centavos == 8000
    assert cobranca(db, "agua", "102").valor_centavos == 10120  # o outro não muda
    assert resposta["valor_total"] == 1034.12                     # o total da fatura continua


def test_aluguel_o_total_vira_a_soma(db):
    alterar_valor(cobranca(db, "aluguel", "102").id, AlterarValor(valor="1.450,50"), db)
    assert cobranca(db, "aluguel", "102").valor_centavos == 145050
    assert db.query(Conta).filter_by(tipo="aluguel").one().valor_total_centavos == 295050


def test_zero_pode_e_a_taxa_nao_passa_do_valor(db):
    alterar_valor(cobranca(db, "agua", "101").id, AlterarValor(valor="0,00"), db)
    c = cobranca(db, "agua", "101")
    assert (c.valor_centavos, c.taxa_centavos) == (0, 0)


def test_valor_invalido(db):
    with pytest.raises(HTTPException):
        alterar_valor(cobranca(db, "agua", "101").id, AlterarValor(valor="abc"), db)
    assert cobranca(db, "agua", "101").valor_centavos == 7759


# ---------- Situação marcada à mão ----------
from app.api.contas import marcar_situacao  # noqa: E402
from app.api.esquemas import SituacaoManual  # noqa: E402


def test_marcar_agua_como_paga_e_voltar(db):
    conta = db.query(Conta).filter_by(tipo="agua").one()
    marcar_situacao(conta.id, SituacaoManual(situacao="paga"), db)
    assert conta.situacao == "paga" and conta.situacao_conferida_em is not None
    marcar_situacao(conta.id, SituacaoManual(situacao=""), db)
    assert conta.situacao is None and conta.situacao_conferida_em is None


def test_situacao_so_para_luz_e_agua(db):
    aluguel = db.query(Conta).filter_by(tipo="aluguel").one()
    with pytest.raises(HTTPException):
        marcar_situacao(aluguel.id, SituacaoManual(situacao="paga"), db)
    agua = db.query(Conta).filter_by(tipo="agua").one()
    with pytest.raises(HTTPException):
        marcar_situacao(agua.id, SituacaoManual(situacao="xyz"), db)
