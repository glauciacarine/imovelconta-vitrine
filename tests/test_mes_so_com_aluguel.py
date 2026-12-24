"""A moradora só vê um mês depois que o aluguel dele foi lançado."""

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
    s = sessionmaker(bind=engine)()
    apto = Apartamento(numero="101", ativo=True)
    s.add(apto)
    s.flush()
    ana = Usuario(nome="Ana Souza", senha_hash="x", ativo=True, administrador=False, principal=True,
                  data_chegada=date(2025, 1, 1))
    s.add(ana)
    s.flush()
    s.add(UsuarioApartamento(usuario_id=ana.id, apartamento_id=apto.id))
    s.commit()
    return s


def lancar(db, tipo, referencia, centavos):
    apto = db.query(Apartamento).one()
    conta = Conta(tipo=tipo, referencia=referencia, valor_total_centavos=centavos, arquivo="")
    conta.cobrancas.append(Cobranca(apartamento_id=apto.id, valor_centavos=centavos, morador_nome="Ana Souza"))
    db.add(conta)
    db.commit()


def meses_que_ela_ve(db):
    ana = db.query(Usuario).one()
    return sorted({(c["referencia"], c["tipo"]) for c in montar_painel(db, ana)["contas"]})


def test_so_a_agua_nao_aparece(db):
    lancar(db, "agua", "2027-01", 8074)
    assert meses_que_ela_ve(db) == []


def test_com_o_aluguel_aparece_o_mes_inteiro(db):
    lancar(db, "agua", "2027-01", 8074)
    lancar(db, "aluguel", "2027-01", 150000)
    assert meses_que_ela_ve(db) == [("2027-01", "agua"), ("2027-01", "aluguel")]


def test_um_mes_nao_libera_o_outro(db):
    lancar(db, "aluguel", "2026-12", 150000)
    lancar(db, "agua", "2026-12", 8000)
    lancar(db, "agua", "2027-01", 8074)
    assert meses_que_ela_ve(db) == [("2026-12", "agua"), ("2026-12", "aluguel")]
