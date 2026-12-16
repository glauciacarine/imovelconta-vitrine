"""Situação das contas na concessionária (enviada pelos scripts de automação)."""

from datetime import date, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api import esquemas
from app.api.contas import registrar_situacao
from app.database import Base
from app.models import Apartamento, Conta


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    sessao = sessionmaker(bind=engine)()
    apto = Apartamento(numero="101", instalacao_rge="111.222.333-44", ativo=True)
    sessao.add(apto)
    sessao.flush()
    sessao.add(Conta(tipo="energia", referencia="2026-11", valor_total_centavos=0, arquivo="a.pdf", apartamento_id=apto.id))
    sessao.add(Conta(tipo="agua", referencia="2026-12", valor_total_centavos=103412, arquivo="b.pdf"))  # fatura de novembro
    sessao.commit()
    yield sessao
    sessao.close()


def situacao(**dados):
    return esquemas.SituacaoConta(**dados)


def test_luz_paga_acha_o_apartamento_pela_uc_sem_pontos(db):
    resultado = registrar_situacao(situacao(
        tipo="energia", referencia="2026-11", instalacao="11122233344", situacao="paga", paga_em=date(2026, 12, 3)
    ), db)
    assert resultado["apartamento_numero"] == "101"
    conta = db.query(Conta).filter_by(tipo="energia").one()
    assert conta.situacao == "paga" and conta.situacao_paga_em == date(2026, 12, 3)
    assert conta.situacao_conferida_em is not None


def test_agua_em_aberto(db):
    futuro = date.today() + timedelta(days=10)
    resultado = registrar_situacao(situacao(tipo="agua", referencia="2026-11", situacao="aberto", vencimento=futuro), db)
    assert resultado["situacao"] == "aberto"


def test_em_aberto_com_vencimento_passado_vira_atraso(db):
    ontem = date.today() - timedelta(days=1)
    resultado = registrar_situacao(situacao(tipo="agua", referencia="2026-11", situacao="aberto", vencimento=ontem), db)
    assert resultado["situacao"] == "atraso"


def test_conta_nao_lancada_da_404(db):
    with pytest.raises(HTTPException) as falha:
        registrar_situacao(situacao(tipo="agua", referencia="2026-10", situacao="paga"), db)
    assert falha.value.status_code == 404


def test_uc_desconhecida_da_404(db):
    with pytest.raises(HTTPException) as falha:
        registrar_situacao(situacao(tipo="energia", referencia="2026-11", instalacao="999999999999", situacao="paga"), db)
    assert falha.value.status_code == 404


def test_situacao_invalida(db):
    with pytest.raises(HTTPException) as falha:
        registrar_situacao(situacao(tipo="agua", referencia="2026-11", situacao="quitada"), db)
    assert falha.value.status_code == 400


def test_conta_minima_nao_vira_atraso(db):
    """"Conta Mínima" no site da RGE/CPFL: guarda como "minima", mesmo com o vencimento passado
    (não aparece como pendência nem para a administração nem para o morador)."""
    ontem = (date.today() - timedelta(days=1)).isoformat()
    resultado = registrar_situacao(situacao(
        tipo="energia", referencia="2026-11", instalacao="11122233344", situacao="minima", vencimento=ontem), db)
    assert resultado["situacao"] == "minima"


def test_conferencia_guarda_o_valor_da_conta_de_luz(db):
    """O script manda o valor que o site mostra; escondido ("*****") não muda nada."""
    registrar_situacao(situacao(tipo="energia", referencia="2026-11", instalacao="11122233344", situacao="aberto",
                                valor="R$68,80"), db)
    conta = db.query(Conta).filter_by(tipo="energia").one()
    assert conta.valor_total_centavos == 6880
    registrar_situacao(situacao(tipo="energia", referencia="2026-11", instalacao="11122233344", situacao="paga",
                                valor="**********"), db)
    db.refresh(conta)
    assert conta.valor_total_centavos == 6880


def test_conta_paga_sem_vencimento_mantem_o_que_ja_se_sabia(db):
    registrar_situacao(situacao(tipo="energia", referencia="2026-11", instalacao="11122233344", situacao="aberto",
                                vencimento=date(2026, 12, 3)), db)
    registrar_situacao(situacao(tipo="energia", referencia="2026-11", instalacao="11122233344", situacao="paga",
                                paga_em=date(2026, 12, 2)), db)
    conta = db.query(Conta).filter_by(tipo="energia").one()
    assert conta.situacao == "paga" and conta.situacao_vencimento == date(2026, 12, 3)
