"""UC anterior: as contas antigas, com o número de antes da troca, caem no apartamento certo."""

from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api import esquemas
from app.api.apartamentos import atualizar, criar
from app.api.contas import registrar_situacao
from app.database import Base
from app.leitura_pdf import encontrar_apartamentos
from app.models import Apartamento, Conta


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    sessao = sessionmaker(bind=engine)()
    sessao.add(Apartamento(numero="101", instalacao_rge="111111111111", instalacao_rge_anterior="555555555555", ativo=True))
    sessao.add(Apartamento(numero="102", instalacao_rge="222222222222", ativo=True))
    sessao.commit()
    yield sessao
    sessao.close()


def entrada(**dados):
    return esquemas.ApartamentoEntrada(**dados)


def test_pdf_com_a_uc_anterior_acha_o_apartamento():
    aptos = [SimpleNamespace(numero="101", instalacao_rge="111111111111", instalacao_rge_anterior="5.555.555.555-55"),
             SimpleNamespace(numero="102", instalacao_rge="222222222222")]
    assert [a.numero for a in encontrar_apartamentos("UC 5.555.555.555-55", aptos)] == ["101"]
    assert [a.numero for a in encontrar_apartamentos("UC 1.111.111.111-11", aptos)] == ["101"]


def test_situacao_com_a_uc_anterior(db):
    apto = db.query(Apartamento).filter_by(numero="101").one()
    db.add(Conta(tipo="energia", referencia="2024-03", valor_total_centavos=0, arquivo="a.pdf", apartamento_id=apto.id))
    db.commit()
    resultado = registrar_situacao(esquemas.SituacaoConta(
        tipo="energia", referencia="2024-03", instalacao="5.555.555.555-55", situacao="paga"), db)
    assert resultado["apartamento_numero"] == "101"


def test_grava_e_apaga_a_uc_anterior(db):
    apto = db.query(Apartamento).filter_by(numero="102").one()
    atualizar(apto.id, entrada(numero="102", instalacao_rge="222222222222", instalacao_rge_anterior="3.333.333.333-33"), db)
    assert apto.instalacao_rge_anterior == "333333333333"
    atualizar(apto.id, entrada(numero="102", instalacao_rge="222222222222"), db)  # não enviada: mantém
    assert apto.instalacao_rge_anterior == "333333333333"
    atualizar(apto.id, entrada(numero="102", instalacao_rge="222222222222", instalacao_rge_anterior=""), db)
    assert apto.instalacao_rge_anterior is None


@pytest.mark.parametrize("atual, anterior", [
    ("222222222222", "555555555555"),  # anterior de outro apartamento
    ("222222222222", "111111111111"),  # atual de outro apartamento
    ("555555555555", None),            # atual igual à anterior de outro
    ("222222222222", "222222222222"),  # anterior igual à atual
    ("222222222222", "abc"),
])
def test_recusa_uc_repetida_ou_invalida(db, atual, anterior):
    apto = db.query(Apartamento).filter_by(numero="102").one()
    with pytest.raises(HTTPException):
        atualizar(apto.id, entrada(numero="102", instalacao_rge=atual, instalacao_rge_anterior=anterior), db)


def test_cadastro_novo_com_uc_anterior(db):
    novo = criar(entrada(numero="103", instalacao_rge="444444444444", instalacao_rge_anterior="666666666666"), db)
    assert novo.instalacao_rge_anterior == "666666666666"
