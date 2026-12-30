"""Excluir uma única conta de luz: some só ela (com o PDF), do histórico e do painel."""

import pytest

from app.api import contas
from app.api.historico_contas import HistoricoDeContas, historico_de_contas
from app.api.painel import montar_painel
from app.models import Apartamento, Cobranca, Conta, Usuario
from tests.test_mes_so_com_aluguel import db, lancar  # noqa: F401


@pytest.fixture
def pasta(tmp_path, monkeypatch):
    monkeypatch.setattr(contas, "PASTA_CONTAS", tmp_path)
    return tmp_path


def lancar_luz(db, pasta, numero, referencia):
    apto = db.query(Apartamento).filter_by(numero=numero).first()
    if apto is None:
        apto = Apartamento(numero=numero, ativo=True)
        db.add(apto)
        db.flush()
    arquivo = f"luz-{numero}-{referencia}.pdf"
    (pasta / arquivo).write_bytes(b"%PDF-1.4 exemplo")
    conta = Conta(tipo="energia", referencia=referencia, valor_total_centavos=9482, arquivo=arquivo,
                  apartamento_id=apto.id)
    db.add(conta)
    db.commit()
    return conta.id


def luz_no_historico(db):
    h = HistoricoDeContas(**historico_de_contas(mes=None, apartamento_id=None, usuario_id=None, tipo=None, db=db))
    return {(l.apartamento_numero, l.referencia) for l in h.linhas if l.tipo == "luz"}


def test_exclui_so_a_conta_escolhida(db, pasta):  # noqa: F811
    lancar(db, "aluguel", "2025-01", 70000)
    errada = lancar_luz(db, pasta, "101", "2025-01")
    lancar_luz(db, pasta, "101", "2025-02")
    lancar_luz(db, pasta, "102", "2025-01")  # outro apartamento, no mesmo mês

    ana = db.query(Usuario).one()
    assert {c["referencia"] for c in montar_painel(db, ana)["contas_de_luz"]} == {"2025-01", "2025-02"}

    contas.excluir(errada, db)

    assert luz_no_historico(db) == {("101", "2025-02"), ("102", "2025-01")}
    assert {c["referencia"] for c in montar_painel(db, ana)["contas_de_luz"]} == {"2025-02"}
    assert sorted(p.name for p in pasta.iterdir()) == ["luz-101-2025-02.pdf", "luz-102-2025-01.pdf"]
    assert db.query(Cobranca).count() == 1  # a cobrança do mês continua


def test_exclui_mesmo_sem_o_pdf_no_servidor(db, pasta):  # noqa: F811
    conta = lancar_luz(db, pasta, "101", "2025-01")
    (pasta / "luz-101-2025-01.pdf").unlink()
    contas.excluir(conta, db)
    assert luz_no_historico(db) == set()
