"""Morador(a) avisa que pagou (comprovante opcional); a administração confirma ou recusa."""

import asyncio
import io
from datetime import date

import pytest
from fastapi import HTTPException, UploadFile
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import esquemas, pagamentos
from app.api.contas import gerar_cobrancas_do_mes
from app.api.painel import montar_painel
from app.database import Base
from app.models import AluguelHistorico, Apartamento, Cobranca, PagamentoInformado, Usuario, UsuarioApartamento


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(pagamentos, "PASTA_COMPROVANTES", tmp_path)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    s = sessionmaker(bind=engine)()
    apto = Apartamento(numero="102", ativo=True, valor_iptu_centavos=3000, valor_internet_centavos=3500)
    apto.alugueis = [AluguelHistorico(valor_centavos=90000, desde=date(2026, 1, 1))]
    outro = Apartamento(numero="103", ativo=True)
    s.add_all([apto, outro])
    s.flush()
    ana = Usuario(nome="Ana Souza", senha_hash="x", ativo=True, administrador=False, principal=True,
                  data_chegada=date(2026, 1, 1))
    s.add(ana)
    s.flush()
    s.add(UsuarioApartamento(usuario_id=ana.id, apartamento_id=apto.id))
    s.commit()
    gerar_cobrancas_do_mes(esquemas.GerarMes(referencia="2026-12"), s)
    return s


def informar(db, tipo="mes", arquivo=None, apto="102"):
    ana = db.query(Usuario).first()
    apartamento = db.query(Apartamento).filter_by(numero=apto).one()
    comprovante = UploadFile(io.BytesIO(arquivo), filename="comprovante.pdf") if arquivo is not None else None
    return asyncio.run(pagamentos.informar_pagamento(apartamento.id, "2026-12", tipo, comprovante, ana, db))


def test_avisa_sem_comprovante_e_aparece_no_painel_e_nas_pendencias(db):
    resposta = informar(db)
    assert resposta["tem_comprovante"] is False and resposta["em_aberto"] == 930.0
    ana = db.query(Usuario).first()
    assert montar_painel(db, ana)["pagamentos_informados"] == [
        {"apartamento_id": resposta["apartamento_id"], "referencia": "2026-12", "tipo": "mes"}]
    assert [p["id"] for p in pagamentos.listar_pendentes(db)] == [resposta["id"]]
    # nada foi marcado como pago
    assert not any(c.paga for c in db.query(Cobranca).all())


def test_com_comprovante_e_confirmar_marca_paga(db, tmp_path):
    resposta = informar(db, arquivo=b"%PDF-1.4 teste")
    assert resposta["tem_comprovante"] is True
    assert len(list(tmp_path.iterdir())) == 1
    pagamentos.confirmar(resposta["id"], pagamentos.Confirmar(paga_em=date(2026, 12, 4)), db)
    do_mes = [c for c in db.query(Cobranca).all() if c.conta.tipo != "internet"]
    assert all(c.paga and c.paga_em == date(2026, 12, 4) for c in do_mes)
    assert pagamentos.listar_pendentes(db) == []


def test_recusar_deixa_em_aberto_e_pode_avisar_de_novo(db):
    resposta = informar(db, tipo="internet")
    pagamentos.recusar(resposta["id"], db)
    assert not any(c.paga for c in db.query(Cobranca).all())
    informar(db, tipo="internet")  # avisa de novo
    assert len(pagamentos.listar_pendentes(db)) == 1


def test_recusa_o_que_nao_pode(db):
    with pytest.raises(HTTPException, match="PDF ou uma foto"):
        informar(db, arquivo=b"texto qualquer")
    with pytest.raises(HTTPException) as falha:
        informar(db, apto="103")
    assert falha.value.status_code == 403
    informar(db)
    with pytest.raises(HTTPException, match="aguardando confirmação"):
        informar(db)


def test_marcar_paga_por_fora_tira_das_pendencias(db):
    informar(db)
    for c in db.query(Cobranca).all():
        c.paga = True
    db.commit()
    assert pagamentos.listar_pendentes(db) == []
    assert db.query(PagamentoInformado).one().situacao == "confirmado"


def test_comprovante_aparece_no_historico_de_contas(db):
    from app.api.historico_contas import historico_de_contas
    resposta = informar(db, arquivo=b"\xff\xd8\xff foto")
    pagamentos.confirmar(resposta["id"], pagamentos.Confirmar(), db)
    linhas = historico_de_contas(mes=None, apartamento_id=None, usuario_id=None, tipo=None, db=db)["linhas"]
    do_mes = [l for l in linhas if l["tipo"] == "mes" and l["apartamento_numero"] == "102"]
    assert do_mes and do_mes[0]["comprovante_id"] == resposta["id"]
    assert all(l.get("comprovante_id") is None for l in linhas if l["tipo"] == "internet")
