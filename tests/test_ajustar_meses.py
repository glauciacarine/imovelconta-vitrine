"""Ajuste único da v28: a cobrança que vence em 05/12 passa a se chamar dezembro."""

from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import ajustar_meses
from app.database import Base
from app.models import Apartamento, Cobranca, Conta
from app.regras import mes_seguinte, vencimento_do_mes


def test_regra_nova_do_vencimento():
    assert vencimento_do_mes("2026-12") == date(2026, 12, 5)
    assert mes_seguinte("2026-12") == "2027-01"


@pytest.fixture
def fabrica(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    fabrica = sessionmaker(bind=engine)
    monkeypatch.setattr(ajustar_meses, "SessionLocal", fabrica)
    db = fabrica()
    apto = Apartamento(numero="102", ativo=True)
    db.add(apto)
    db.flush()
    contas = [
        # gerada no sistema com a regra antiga: "novembro" vencendo 05/12
        Conta(tipo="aluguel", referencia="2026-11", vencimento=date(2026, 12, 5), valor_total_centavos=90000, arquivo=""),
        Conta(tipo="agua", referencia="2026-11", vencimento=date(2026, 12, 11), valor_total_centavos=103412, arquivo="a.pdf"),
        # histórico importado (aba Jan/2024), com o vencimento antigo
        Conta(tipo="aluguel", referencia="2024-01", vencimento=date(2024, 2, 5), valor_total_centavos=80000, arquivo=""),
        # luz não muda
        Conta(tipo="energia", referencia="2026-11", vencimento=date(2027, 1, 4), valor_total_centavos=0, arquivo="l.pdf",
              apartamento_id=apto.id),
    ]
    for conta in contas[:3]:
        conta.cobrancas.append(Cobranca(apartamento_id=apto.id, valor_centavos=conta.valor_total_centavos))
    db.add_all(contas)
    db.commit()
    db.close()
    return fabrica


def test_testar_nao_grava(fabrica):
    assert ajustar_meses.ajustar("2026-01", testar=True) == 0
    db = fabrica()
    assert db.query(Conta).filter_by(tipo="aluguel", referencia="2026-11").count() == 1


def test_ajuste(fabrica):
    assert ajustar_meses.ajustar("2026-01", testar=False) == 0
    db = fabrica()
    aluguel = db.query(Conta).filter_by(tipo="aluguel", referencia="2026-12").one()
    assert aluguel.vencimento == date(2026, 12, 5)  # mesmo dia de antes
    agua = db.query(Conta).filter_by(tipo="agua").one()
    assert agua.referencia == "2026-12" and agua.vencimento == date(2026, 12, 11)  # vencimento da CORSAN
    antiga = db.query(Conta).filter_by(tipo="aluguel", referencia="2024-01").one()
    assert antiga.vencimento == date(2024, 1, 5)
    assert db.query(Conta).filter_by(tipo="energia").one().referencia == "2026-11"
    db.close()
    # rodar de novo não muda nada
    assert ajustar_meses.ajustar("2026-01", testar=False) == 1
    db = fabrica()
    assert db.query(Conta).filter_by(tipo="aluguel", referencia="2026-12").count() == 1
