"""Apartamentos anteriores sugeridos pelas cobranças: registrar, ignorar e excluir do histórico."""

from datetime import date

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import esquemas
from app.api.moradores import (detalhar, excluir_moradia_anterior, ignorar_sugestao, listar,
                               registrar_moradia_anterior)
from app.database import Base
from app.models import Apartamento, Cobranca, Conta, Usuario, UsuarioApartamento


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    s = sessionmaker(bind=engine)()
    a102, a204 = Apartamento(numero="102", ativo=True), Apartamento(numero="204", ativo=True)
    s.add_all([a102, a204])
    admin = Usuario(nome="Admin", senha_hash="x", ativo=True, administrador=True, principal=False)
    ana = Usuario(nome="Ana Souza", login="ana", senha_hash="x", ativo=True, administrador=False, principal=True,
                  data_chegada=date(2026, 1, 1))
    s.add_all([admin, ana])
    s.flush()
    s.add(UsuarioApartamento(usuario_id=ana.id, apartamento_id=a204.id))
    # Antes de 2026 ela morava no 102 (cobranças importadas do Word), com um buraco grande no meio
    meses = ["2024-01", "2024-02", "2024-03", "2025-01", "2025-02"]
    for ref in meses:
        for tipo, valor, qtd in (("aluguel", 90000, None), ("agua", 5000, 2)):
            conta = Conta(tipo=tipo, referencia=ref, valor_total_centavos=valor, arquivo="")
            conta.cobrancas.append(Cobranca(apartamento_id=a102.id, valor_centavos=valor, morador_nome="Ana Souza",
                                            qtd_moradores=qtd))
            s.add(conta)
    # no 204, desde a chegada: é a moradia de hoje, não é sugestão
    conta = Conta(tipo="aluguel", referencia="2026-02", valor_total_centavos=1, arquivo="")
    conta.cobrancas.append(Cobranca(apartamento_id=a204.id, valor_centavos=1, morador_nome="Ana Souza"))
    s.add(conta)
    s.commit()
    return s


def pessoas(db):
    return db.query(Usuario).filter_by(login="ana").one(), db.query(Usuario).filter_by(administrador=True).one()


def test_sugere_registra_e_some(db):
    ana, admin = pessoas(db)
    sugestoes = detalhar(ana.id, admin, db)["sugestoes_moradias"]
    assert [(s["apartamento_numero"], s["de"], s["ate"], s["meses"], s["pessoas"]) for s in sugestoes] == [
        ("102", "2025-01", "2025-02", 2, 2), ("102", "2024-01", "2024-03", 3, 2)]
    assert next(m for m in listar(admin, db) if m["id"] == ana.id)["tem_sugestao"] is True

    resposta = registrar_moradia_anterior(ana.id, esquemas.MoradiaAnteriorEntrada(
        apartamento_id=1, data_chegada="2025-01-01", data_saida="2025-02-28", qtd_moradores="2",
        moradores_junto="Bia Lima"), admin, db)
    assert [s["de"] for s in resposta["sugestoes_moradias"]] == ["2024-01"]  # a registrada saiu
    assert resposta["moradias_anteriores"][0]["moradores_junto"] == "Bia Lima"
    assert db.get(Apartamento, 2).qtd_moradores is None  # não mexe em apartamento nenhum

    resposta = ignorar_sugestao(ana.id, esquemas.IgnorarSugestao(apartamento_id=1, de="2024-01", ate="2024-03"),
                                admin, db)
    assert resposta["sugestoes_moradias"] == []
    assert next(m for m in listar(admin, db) if m["id"] == ana.id)["anteriores"][0]["apartamento_numero"] == "102"

    moradia_id = resposta["moradias_anteriores"][0]["id"]
    resposta = excluir_moradia_anterior(ana.id, moradia_id, admin, db)
    assert resposta["moradias_anteriores"] == [] and [s["de"] for s in resposta["sugestoes_moradias"]] == ["2025-01"]


def test_registro_com_datas_erradas(db):
    ana, admin = pessoas(db)
    with pytest.raises(HTTPException, match="depois da chegada"):
        registrar_moradia_anterior(ana.id, esquemas.MoradiaAnteriorEntrada(
            apartamento_id=1, data_chegada="2025-03-01", data_saida="2025-02-28"), admin, db)
    with pytest.raises(HTTPException, match="futuro"):
        registrar_moradia_anterior(ana.id, esquemas.MoradiaAnteriorEntrada(
            apartamento_id=1, data_saida="2099-01-31"), admin, db)
