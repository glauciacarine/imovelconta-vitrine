"""Quem pode abrir cada PDF: a mesma regra do painel, nem mais nem menos."""

from datetime import date

import pytest
from fastapi import HTTPException

from app.api import contas
from app.api.apartamentos import excluir as excluir_apartamento
from app.api.historico_contas import historico_de_contas
from app.api.painel import montar_painel
from app.models import Apartamento, Conta, MoradiaAnterior, Usuario
from tests.test_troca_de_apartamento import db, trocar  # noqa: F401  (Ana mora no 102 desde 01/2026)

A102, A204 = 1, 2


@pytest.fixture
def pasta(tmp_path, monkeypatch):
    monkeypatch.setattr(contas, "PASTA_CONTAS", tmp_path)
    return tmp_path


def lancar(db, pasta, apartamento_id, referencia, tipo="energia"):  # noqa: F811
    arquivo = f"{tipo}-{apartamento_id}-{referencia}.pdf"
    (pasta / arquivo).write_bytes(b"%PDF-1.4 exemplo")
    conta = Conta(tipo=tipo, referencia=referencia, valor_total_centavos=9482, arquivo=arquivo,
                  apartamento_id=apartamento_id)
    db.add(conta)
    db.commit()
    return conta.id


def ana(db):  # noqa: F811
    return db.query(Usuario).filter_by(login="ana").one()


def abre(db, usuario, conta_id):  # noqa: F811
    """True se o PDF abre; False se a resposta é a mesma de uma conta que não existe."""
    try:
        contas.baixar_pdf(conta_id, False, usuario, db)
        return True
    except HTTPException as falha:
        assert (falha.status_code, falha.detail) == (404, "Conta não encontrada.")
        return False


def test_abre_so_a_partir_da_chegada(db, pasta):  # noqa: F811
    antes = lancar(db, pasta, A102, "2025-12")
    chegada = lancar(db, pasta, A102, "2026-01")
    depois = lancar(db, pasta, A102, "2026-02")
    assert [abre(db, ana(db), c) for c in (antes, chegada, depois)] == [False, True, True]


def test_nao_abre_a_luz_de_outro_apartamento_nem_a_agua(db, pasta):  # noqa: F811
    assert not abre(db, ana(db), lancar(db, pasta, A204, "2026-02"))
    assert not abre(db, ana(db), lancar(db, pasta, None, "2026-02", tipo="agua"))


def test_depois_da_troca_abre_os_dois_apartamentos_cada_um_no_seu_periodo(db, pasta):  # noqa: F811
    trocar(db)  # sai do 102 em 28/02 e entra no 204 em 01/03
    antigo_dentro, antigo_depois = lancar(db, pasta, A102, "2026-02"), lancar(db, pasta, A102, "2026-03")
    novo_antes, novo_dentro = lancar(db, pasta, A204, "2026-02"), lancar(db, pasta, A204, "2026-03")
    abertos = [abre(db, ana(db), c) for c in (antigo_dentro, antigo_depois, novo_antes, novo_dentro)]
    assert abertos == [True, False, False, True]


@pytest.mark.parametrize("chegada", [date(2026, 1, 1), None])
@pytest.mark.parametrize("com_troca", [False, True])
def test_o_pdf_e_o_painel_mostram_sempre_as_mesmas_contas(db, pasta, chegada, com_troca):  # noqa: F811
    if com_troca:
        trocar(db)
    pessoa = ana(db)
    pessoa.data_chegada = chegada if not com_troca else pessoa.data_chegada
    db.commit()
    todas = {lancar(db, pasta, a, m) for a in (A102, A204) for m in ("2025-12", "2026-01", "2026-02", "2026-03", "2026-04")}
    no_painel = {c["conta_id"] for c in montar_painel(db, pessoa)["contas_de_luz"]}
    assert no_painel and no_painel == {c for c in todas if abre(db, pessoa, c)}


def test_sem_chegada_e_sem_cobranca_nao_abre_nada(db, pasta):  # noqa: F811
    nova = Usuario(nome="Carla Dias", login="carla", senha_hash="x", ativo=True, administrador=False, principal=False)
    db.add(nova)
    db.commit()
    assert not abre(db, nova, lancar(db, pasta, A102, "2026-02"))


def test_administracao_abre_todas(db, pasta):  # noqa: F811
    admin = db.query(Usuario).filter_by(administrador=True).one()
    assert abre(db, admin, lancar(db, pasta, A102, "2025-12"))
    assert abre(db, admin, lancar(db, pasta, None, "2026-02", tipo="agua"))


@pytest.mark.parametrize("baixar, modo", [(False, "inline"), (True, "attachment")])
def test_nome_do_arquivo_e_abrir_ou_baixar(db, pasta, baixar, modo):  # noqa: F811
    resposta = contas.baixar_pdf(lancar(db, pasta, A102, "2026-02"), baixar, ana(db), db)
    assert resposta.headers["content-disposition"] == f'{modo}; filename="conta-luz-RGE-apto-102-2026-02.pdf"'


def test_pdf_que_sumiu_do_servidor_avisa(db, pasta):  # noqa: F811
    conta = lancar(db, pasta, A102, "2026-02")
    next(pasta.iterdir()).unlink()
    with pytest.raises(HTTPException, match="não foi encontrado no servidor"):
        contas.baixar_pdf(conta, False, ana(db), db)


def test_apartamento_so_com_conta_de_luz_nao_pode_ser_excluido(db, pasta):  # noqa: F811
    apto = Apartamento(numero="305", ativo=True)
    db.add(apto)
    db.commit()
    conta = lancar(db, pasta, apto.id, "2026-02")

    with pytest.raises(HTTPException, match="desative o apartamento") as falha:
        excluir_apartamento(apto.id, db)
    assert falha.value.status_code == 409
    linhas = historico_de_contas(mes=None, apartamento_id=None, usuario_id=None, tipo=None, db=db)["linhas"]
    assert "305" in {linha["apartamento_numero"] for linha in linhas if linha["tipo"] == "luz"}

    contas.excluir(conta, db)  # sem nenhuma conta, volta a poder excluir
    excluir_apartamento(apto.id, db)
    assert db.query(Apartamento).filter_by(numero="305").first() is None


def test_apartamento_de_uma_moradia_anterior_nao_pode_ser_excluido(db):  # noqa: F811
    apto = Apartamento(numero="305", ativo=True)
    db.add(apto)
    db.flush()
    db.add(MoradiaAnterior(usuario_id=ana(db).id, apartamento_id=apto.id, data_saida=date(2025, 12, 1)))
    db.commit()
    with pytest.raises(HTTPException, match="não pode ser excluído"):
        excluir_apartamento(apto.id, db)
