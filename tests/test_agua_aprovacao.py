"""Conta de água aguardando aprovação: a automação manda, a administração aprova ou descarta."""

import asyncio

import pytest
from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.api.contas as contas
from app.database import Base
from app.models import AguaPendente, Apartamento, Conta
from tests.test_leitura_pdf import FATURA_AGUA  # fatura de 11/2026 → cobrança de 12/2026


class Arquivo:
    filename = "Agua - 2026-11.pdf"

    async def read(self, tamanho=-1):
        return b"%PDF-1.4 conta de teste"


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(contas, "PASTA_CONTAS", tmp_path)
    monkeypatch.setattr(contas, "extrair_texto", lambda conteudo, layout=False: (FATURA_AGUA, None))
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    s = sessionmaker(bind=engine)()
    s.add_all([Apartamento(numero="101", ativo=True, qtd_moradores=2, divide_taxa_agua=True),
               Apartamento(numero="102", ativo=True, qtd_moradores=1, divide_taxa_agua=True)])
    s.commit()
    return s


def mandar(db):
    tarefas = BackgroundTasks()
    resposta = asyncio.run(contas.agua_para_aprovar(tarefas=tarefas, arquivo=Arquivo(), db=db))
    return resposta, tarefas


def test_fica_aguardando_e_nao_entra_nas_cobrancas(db, tmp_path):
    resposta, tarefas = mandar(db)
    assert resposta["referencia"] == "2026-12"
    assert db.query(Conta).count() == 0  # ainda não é conta
    pendente = db.query(AguaPendente).one()
    assert (tmp_path / pendente.arquivo).exists()
    assert len(resposta["leitura"]["divisao"]) == 2
    # o aviso por e-mail é agendado, sem dados pessoais
    aviso = tarefas.tasks[0].args[0]
    assert "aguardando a sua aprovação" in aviso and "dezembro/2026" in aviso and "R$" not in aviso


def test_aprovar_lanca_com_a_divisao(db, tmp_path):
    mandar(db)
    pendente = db.query(AguaPendente).one()
    arquivo = pendente.arquivo
    conta = contas.aprovar_agua(pendente.id, db)
    lancada = db.query(Conta).one()
    assert lancada.tipo == "agua" and lancada.referencia == "2026-12" and lancada.arquivo == arquivo
    # mesma divisão da tela de lançamento (cada parte arredondada para o centavo, como na planilha)
    divisao, _ = contas.dividir_conta_de_agua(lancada.valor_total_centavos, lancada.taxa_servico_centavos,
                                              db.query(Apartamento).all())
    assert sorted(c.valor_centavos for c in lancada.cobrancas) == sorted(t + c for _, t, c in divisao)
    assert db.query(AguaPendente).count() == 0
    assert (tmp_path / arquivo).exists()  # o PDF continua, agora da conta
    assert conta["id"] == lancada.id


def test_descartar_apaga_pendente_e_pdf(db, tmp_path):
    mandar(db)
    pendente = db.query(AguaPendente).one()
    arquivo = pendente.arquivo
    contas.descartar_agua(pendente.id, db)
    assert db.query(AguaPendente).count() == 0 and db.query(Conta).count() == 0
    assert not (tmp_path / arquivo).exists()


def test_nao_repete_nem_duplica(db):
    mandar(db)
    with pytest.raises(HTTPException) as falha:
        mandar(db)  # o mesmo mês já está aguardando
    assert falha.value.status_code == 409 and "aguardando" in falha.value.detail

    pendente = db.query(AguaPendente).one()
    contas.aprovar_agua(pendente.id, db)
    with pytest.raises(HTTPException) as falha:
        mandar(db)  # agora já foi lançada
    assert falha.value.status_code == 409 and "já foi lançada" in falha.value.detail


def test_aprovar_o_que_nao_existe_mais(db):
    with pytest.raises(HTTPException) as falha:
        contas.aprovar_agua(999, db)
    assert falha.value.status_code == 404


def test_pdf_danificado_nao_quebra_a_lista(db, tmp_path, monkeypatch):
    mandar(db)
    monkeypatch.setattr(contas, "extrair_texto", lambda conteudo, layout=False: ("", "o PDF está danificado"))
    lista = contas.listar_agua_pendente(db)
    assert len(lista) == 1 and "danificado" in lista[0]["leitura"]["avisos"][0]


def test_situacao_da_corsan_antes_da_aprovacao_passa_para_a_conta(db):
    """A automação manda a situação logo depois de mandar a conta para aprovar: não pode se perder."""
    from datetime import date

    from app.api import esquemas
    mandar(db)
    # fatura de 11/2026 → cobrança de 12/2026, ainda aguardando aprovação
    resposta = contas.registrar_situacao(esquemas.SituacaoConta(tipo="agua", referencia="2026-11", situacao="paga",
                                                                paga_em=date(2026, 12, 10)), db)
    assert resposta["situacao"] == "paga"
    pendente = db.query(AguaPendente).one()
    assert pendente.situacao == "paga" and pendente.situacao_conferida_em is not None
    contas.aprovar_agua(pendente.id, db)
    conta = db.query(Conta).one()
    assert conta.situacao == "paga" and conta.situacao_paga_em == date(2026, 12, 10)
    assert conta.situacao_conferida_em is not None  # não aparece mais "Não conferida"
