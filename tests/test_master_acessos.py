"""Usuário master: só ele vê Acessos e visitas; os outros Administradores não mexem nele."""

from datetime import date, datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import estatisticas, visitas_cloudflare
from app.api import administradoras, moradores
from app.api.dependencias import master_da_api
from app.database import Base
from app.models import Usuario


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    s = sessionmaker(bind=engine)()
    s.add_all([
        Usuario(nome="Dona Master", login="dona", senha_hash="x", ativo=True, administrador=True, principal=False,
                master=True),
        Usuario(nome="Outra Admin", login="outra", senha_hash="x", ativo=True, administrador=True, principal=False),
        Usuario(nome="Ana Souza", login="ana", senha_hash="x", ativo=True, administrador=False, principal=True),
    ])
    s.commit()
    estatisticas.usar_banco("sqlite://")
    return s


def pessoa(db, login):
    return db.query(Usuario).filter_by(login=login).one()


def test_so_o_master_entra_na_pagina(db):
    assert master_da_api(pessoa(db, "dona")).login == "dona"
    with pytest.raises(HTTPException):
        master_da_api(pessoa(db, "outra"))


def test_outros_administradores_nao_veem_nem_mexem_no_master(db):
    outra, dona = pessoa(db, "outra"), pessoa(db, "dona")
    assert "dona" not in [u["login"] for u in administradoras.listar(outra, db)]
    assert "dona" not in [u["login"] for u in moradores.listar(outra, db)]
    with pytest.raises(HTTPException):
        moradores.gerar_senha_provisoria_para(dona.id, outra, db)
    with pytest.raises(HTTPException):
        administradoras.ativar_ou_desativar(dona.id, outra, db)
    assert "dona" in [u["login"] for u in administradoras.listar(dona, db)]  # o master se vê


def test_entradas_contam_e_o_master_nao_conta(db):
    ana, outra, dona = pessoa(db, "ana"), pessoa(db, "outra"), pessoa(db, "dona")
    estatisticas.registrar_entrada(ana, "102")
    estatisticas.registrar_entrada(ana, "102")
    estatisticas.registrar_entrada(outra, None)
    estatisticas.registrar_entrada(dona, None)  # não conta
    resumo = estatisticas.resumo_entradas()
    assert resumo["hoje"] == 3 and resumo["total"] == 3
    assert {(p["nome"], p["entradas"]) for p in resumo["por_pessoa"]} == {("Ana Souza", 2), ("Outra Admin", 1)}
    assert resumo["por_dia"][-1]["entradas"] == 3 and len(resumo["por_dia"]) == 30


def test_visitas_sem_configurar_e_com_resposta_do_cloudflare(monkeypatch):
    for nome in ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_SITE_TAG", "CLOUDFLARE_HOSTS"):
        monkeypatch.delenv(nome, raising=False)
    assert visitas_cloudflare.buscar_visitas() == {"configurado": False, "erro": None, "hosts": []}

    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "t")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "c")
    monkeypatch.setenv("CLOUDFLARE_SITE_TAG", "s")
    hoje = date(2026, 12, 23)
    resposta = {"data": {"viewer": {"accounts": [{"rumPageloadEventsAdaptiveGroups": [
        {"count": 9, "sum": {"visits": 4}, "dimensions": {"date": "2026-12-23", "requestHost": "demo.exemplo.com"}},
        {"count": 3, "sum": {"visits": 2}, "dimensions": {"date": "2026-12-20", "requestHost": "demo.exemplo.com"}},
        {"count": 5, "sum": {"visits": 5}, "dimensions": {"date": "2026-12-01", "requestHost": "www.exemplo.com"}},
    ]}]}}}
    dados = visitas_cloudflare.buscar_visitas(hoje, pedir=lambda variaveis: resposta)
    demo = next(h for h in dados["hosts"] if h["host"] == "demo.exemplo.com")
    assert (demo["visitas_hoje"], demo["visitas_7"], demo["visitas_30"], demo["paginas_30"]) == (4, 6, 6, 12)
    www = next(h for h in dados["hosts"] if h["host"] == "www.exemplo.com")
    assert www["visitas_7"] == 0 and www["visitas_30"] == 5

    monkeypatch.setenv("CLOUDFLARE_HOSTS", "demo.exemplo.com")
    dados = visitas_cloudflare.buscar_visitas(hoje, pedir=lambda variaveis: resposta)
    assert [h["host"] for h in dados["hosts"]] == ["demo.exemplo.com"]

    erro = visitas_cloudflare.buscar_visitas(hoje, pedir=lambda v: {"errors": [{"message": "sem permissão"}]})
    assert "sem permissão" in erro["erro"]

    def falha(_):
        raise OSError("sem internet")
    assert "Não consegui falar" in visitas_cloudflare.buscar_visitas(hoje, pedir=falha)["erro"]
