"""Troca de apartamento sem sair do prédio: o antigo vira histórico e o painel continua com as contas."""

from datetime import date

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import esquemas
from app.api.contas import gerar_cobrancas_do_mes, nome_dos_moradores
from app.api.moradores import detalhar, trocar_de_apartamento
from app.api.painel import montar_painel
from app.database import Base
from app.models import AluguelHistorico, Apartamento, MoradiaAnterior, Usuario, UsuarioApartamento


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    s = sessionmaker(bind=engine)()
    a102 = Apartamento(numero="102", ativo=True, qtd_moradores=2)
    a102.alugueis = [AluguelHistorico(valor_centavos=90000, desde=date(2026, 1, 1))]
    a204 = Apartamento(numero="204", ativo=True, qtd_moradores=0)
    a204.alugueis = [AluguelHistorico(valor_centavos=120000, desde=date(2026, 1, 1))]
    s.add_all([a102, a204])
    admin = Usuario(nome="Admin", senha_hash="x", ativo=True, administrador=True, principal=False)
    ana = Usuario(nome="Ana Souza", login="ana", senha_hash="x", ativo=True, administrador=False, principal=True,
                  data_chegada=date(2026, 1, 1), leitura_luz_chegada=1000, pessoas_no_apartamento=2,
                  moradores_junto="Bia Lima")
    s.add_all([admin, ana])
    s.flush()
    s.add(UsuarioApartamento(usuario_id=ana.id, apartamento_id=a102.id))
    s.commit()
    gerar_cobrancas_do_mes(esquemas.GerarMes(referencia="2026-02"), s)  # fevereiro no 102
    return s


def trocar(db, **campos):
    ana = db.query(Usuario).filter_by(login="ana").one()
    admin = db.query(Usuario).filter_by(administrador=True).one()
    base = {"apartamento_id": 2, "data_troca": "2026-03-01", "leitura_luz_saida": "1.500",
            "leitura_luz_chegada": "8.000", "qtd_moradores": "1", "moradores_junto": ""}
    return trocar_de_apartamento(ana.id, esquemas.TrocaDeApartamento(**{**base, **campos}), admin, db)


def test_troca_guarda_o_antigo_e_muda_para_o_novo(db):
    resposta = trocar(db)
    ana = db.query(Usuario).filter_by(login="ana").one()
    antiga = db.query(MoradiaAnterior).one()
    assert antiga.apartamento.numero == "102" and antiga.data_chegada == date(2026, 1, 1)
    assert antiga.data_saida == date(2026, 2, 28) and antiga.leitura_luz_saida == 1500
    assert antiga.pessoas_no_apartamento == 2 and antiga.moradores_junto == "Bia Lima"
    assert ana.data_chegada == date(2026, 3, 1) and ana.leitura_luz_chegada == 8000
    assert ana.pessoas_no_apartamento == 1 and ana.moradores_junto is None
    assert db.get(Apartamento, 2).qtd_moradores == 1  # o novo
    assert db.get(Apartamento, 1).qtd_moradores == 0  # o antigo ficou vazio
    assert resposta["apartamento_numero"] == "204"
    assert resposta["moradias_anteriores"][0]["apartamento_numero"] == "102"
    admin = db.query(Usuario).filter_by(administrador=True).one()
    assert detalhar(ana.id, admin, db)["moradias_anteriores"][0]["pessoas_no_apartamento"] == 2


def test_cobrancas_novas_e_painel_depois_da_troca(db):
    trocar(db)
    # março: o nome dela vai para o 204 e não para o 102
    assert nome_dos_moradores(db, 2, "2026-03") == "Ana Souza"
    assert nome_dos_moradores(db, 1, "2026-03") is None
    gerar_cobrancas_do_mes(esquemas.GerarMes(referencia="2026-03"), db)
    ana = db.query(Usuario).filter_by(login="ana").one()
    contas = montar_painel(db, ana)["contas"]
    # fevereiro (102, quando morava lá) e março (204) aparecem no painel dela
    assert {(c["referencia"], c["apartamento_numero"]) for c in contas} >= {("2026-02", "102"), ("2026-03", "204")}


def test_troca_recusada(db):
    with pytest.raises(HTTPException, match="diferente do atual"):
        trocar(db, apartamento_id=1)
    with pytest.raises(HTTPException, match="depois da chegada"):
        trocar(db, data_troca="2025-12-01")
    ana = db.query(Usuario).filter_by(login="ana").one()
    ana.data_saida = date(2026, 6, 30)
    db.commit()
    with pytest.raises(HTTPException, match="data de saída"):
        trocar(db)
