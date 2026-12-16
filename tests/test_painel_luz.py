"""Painel da moradora: as contas de luz só a partir de quando ela mora no apartamento."""

from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.painel import montar_painel
from app.database import Base
from app.models import Apartamento, Cobranca, Conta, Usuario, UsuarioApartamento


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _cenario(db, chegada=None, mes_cobranca="2026-03"):
    apto = Apartamento(numero="102", ativo=True)
    db.add(apto)
    db.flush()
    u = Usuario(nome="Ana Souza", senha_hash="x", principal=True, administrador=False, ativo=True, data_chegada=chegada)
    db.add(u)
    db.flush()
    db.add(UsuarioApartamento(usuario_id=u.id, apartamento_id=apto.id))
    for mes in ("2026-01", "2026-02", "2026-03", "2026-04"):
        db.add(Conta(tipo="energia", referencia=mes, valor_total_centavos=0, arquivo=f"{mes}.pdf", apartamento_id=apto.id))
    if mes_cobranca:
        aluguel = Conta(tipo="aluguel", referencia=mes_cobranca, valor_total_centavos=90000, arquivo="")
        db.add(aluguel)
        db.flush()
        db.add(Cobranca(conta_id=aluguel.id, apartamento_id=apto.id, valor_centavos=90000, morador_nome="Ana Souza"))
    db.commit()
    return u


def test_luz_so_desde_a_primeira_cobranca_com_o_nome(db):
    u = _cenario(db)
    meses = [c["referencia"] for c in montar_painel(db, u)["contas_de_luz"]]
    assert meses == ["2026-04", "2026-03"]


def test_data_de_chegada_antes_da_primeira_cobranca(db):
    u = _cenario(db, chegada=date(2026, 2, 15))
    meses = [c["referencia"] for c in montar_painel(db, u)["contas_de_luz"]]
    assert meses == ["2026-04", "2026-03", "2026-02"]


def test_sem_cobranca_e_sem_chegada_nao_mostra_luz(db):
    u = _cenario(db, mes_cobranca=None)
    assert montar_painel(db, u)["contas_de_luz"] == []
