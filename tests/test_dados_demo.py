"""O banco de demonstração é criado sem erros e tem o que as telas precisam mostrar."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

pytest.importorskip("reportlab")

import app.dados_demo as demo  # noqa: E402
from app.api.painel import montar_painel  # noqa: E402
from app.database import Base  # noqa: E402
from app.models import AcertoSaida, Apartamento, ChavePix, Cobranca, Conta, PagamentoInformado, Usuario  # noqa: E402


def test_cria_a_demonstracao(tmp_path, monkeypatch):
    monkeypatch.setattr(demo, "PASTA_CONTAS", tmp_path)
    monkeypatch.setattr(demo, "PASTA_COMPROVANTES", tmp_path / "comprovantes")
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
    assert painel["acerto"] is not None and painel["acerto"]["saldo"] is not None  # o sinal depende da data de hoje
    assert all("Fernanda" in c["morador_nome"] for c in painel["contas"] if c.get("morador_nome"))

    # Novidades: Pix, características do apartamento e pagamentos informados
    assert db.query(ChavePix).count() == 2
    assert painel["pix"]["mes"]["nome"] == "Residencial Exemplo"
    assert painel["apartamentos"][0].comodos and painel["apartamentos"][0].area_total_m2
    from app.api import pagamentos
    pendentes = pagamentos.listar_pendentes(db)
    assert len(pendentes) == 2 and any(p["tem_comprovante"] for p in pendentes)
    assert db.query(PagamentoInformado).filter_by(situacao="pendente").count() == 2
    assert len(list((tmp_path / "comprovantes").glob("*.pdf"))) == 1
    helena = db.query(Usuario).filter(Usuario.login == "helena").one()
    assert helena.pessoas_no_apartamento == 2 and helena.moradores_junto == "Rui Castro"
    from app.models import MoradiaAnterior
    anterior = db.query(MoradiaAnterior).one()
    assert anterior.apartamento.numero == "103" and anterior.usuario.login == "carla"


def test_master_da_vitrine_vem_do_ambiente(tmp_path, monkeypatch):
    monkeypatch.setattr(demo, "PASTA_CONTAS", tmp_path)
    monkeypatch.setattr(demo, "PASTA_COMPROVANTES", tmp_path / "comprovantes")
    monkeypatch.setenv("MASTER_LOGIN", "Dona")
    monkeypatch.setenv("MASTER_SENHA", "uma-senha-bem-forte")
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    demo.criar(db)
    master = db.query(Usuario).filter(Usuario.login == "dona").one()
    assert master.master and master.administrador
    assert not db.query(Usuario).filter(Usuario.login == "admin").one().master  # o admin público não é master
