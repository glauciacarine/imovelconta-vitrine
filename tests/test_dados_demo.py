"""O banco de demonstração é criado sem erros e tem o que as telas precisam mostrar."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

pytest.importorskip("reportlab")

import app.dados_demo as demo  # noqa: E402
from app.api.painel import montar_painel  # noqa: E402
from app.database import Base  # noqa: E402
from app.models import AcertoSaida, Apartamento, Cobranca, Conta, Usuario  # noqa: E402


def test_cria_a_demonstracao(tmp_path, monkeypatch):
    monkeypatch.setattr(demo, "PASTA_CONTAS", tmp_path)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()

    demo.criar(db)

    assert db.query(Apartamento).count() == 9
    assert db.query(Conta).filter(Conta.tipo == "agua").count() == 3
    assert db.query(Conta).filter(Conta.tipo == "energia").count() == 18
    assert db.query(Cobranca).filter(Cobranca.paga.is_(False)).count() > 0  # há pendências para mostrar
    assert db.query(AcertoSaida).count() == 2
    assert len(list(tmp_path.glob("*.pdf"))) == 21

    fernanda = db.query(Usuario).filter(Usuario.login == "fernanda").one()
    painel = montar_painel(db, fernanda)
    assert painel["acerto"] is not None and painel["acerto"]["saldo"] > 0
    assert all("Fernanda" in c["morador_nome"] for c in painel["contas"] if c.get("morador_nome"))
