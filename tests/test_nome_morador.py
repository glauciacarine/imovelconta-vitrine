"""Nome de quem morava no apartamento, guardado em cada cobrança."""

import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import importar_historico
from app.api.contas import nome_dos_moradores
from app.database import Base
from app.models import Apartamento, Cobranca, Conta, Usuario, UsuarioApartamento


@pytest.fixture
def fabrica():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)


def test_nome_dos_moradores_responsavel_primeiro_e_sem_administrador(fabrica):
    db = fabrica()
    apto = Apartamento(numero="201", ativo=True)
    db.add(apto)
    db.flush()
    from datetime import date

    for nome, principal, admin, ativo, saida in (("Bia", False, False, True, None), ("Ana", True, False, True, None),
                                                  ("Adm", False, True, True, None), ("Saiu", False, False, False, None),
                                                  ("Mudou", True, False, True, date(2026, 1, 10))):
        u = Usuario(nome=nome, senha_hash="x", principal=principal, administrador=admin, ativo=ativo, data_saida=saida)
        db.add(u)
        db.flush()
        db.add(UsuarioApartamento(usuario_id=u.id, apartamento_id=apto.id))
    db.commit()
    assert nome_dos_moradores(db, apto.id) == "Ana e Bia"


def test_apartamento_sem_morador_fica_sem_nome(fabrica):
    db = fabrica()
    apto = Apartamento(numero="101", ativo=True)
    db.add(apto)
    db.commit()
    assert nome_dos_moradores(db, apto.id) is None


def test_importador_guarda_o_nome_e_preenche_nas_contas_que_ja_existiam(fabrica, tmp_path, monkeypatch):
    db = fabrica()
    a1, a2 = Apartamento(numero="102", ativo=True), Apartamento(numero="103", ativo=True)
    db.add_all([a1, a2])
    db.flush()
    # o aluguel de 2026-11 já existia no sistema, sem nome
    conta = Conta(tipo="aluguel", referencia="2026-11", valor_total_centavos=90000, arquivo="")
    conta.cobrancas.append(Cobranca(apartamento_id=a1.id, valor_centavos=90000))
    db.add(conta)
    db.commit()
    id1, id2 = a1.id, a2.id
    db.close()

    dados = {"meses": [{
        "referencia": "2026-11", "aba": "Nov", "servico": 10.0, "agua_esgoto": 20.0,
        "apartamentos": [
            {"apartamento": "102", "morador": "Fulana A", "pessoas": 1, "aluguel": 900.0, "agua": 15.0},
            {"apartamento": "103", "morador": "Fulana B", "pessoas": 1, "aluguel": 850.0, "agua": 15.0},
        ],
    }]}
    arquivo = tmp_path / "h.json"
    arquivo.write_text(json.dumps(dados), encoding="utf-8")
    monkeypatch.setattr(importar_historico, "SessionLocal", fabrica)

    assert importar_historico.importar(arquivo, testar=False) == 0

    db = fabrica()
    aluguel = db.query(Cobranca).join(Conta).filter(Conta.tipo == "aluguel", Cobranca.apartamento_id == id1).one()
    assert aluguel.morador_nome == "Fulana A" and aluguel.valor_centavos == 90000  # valor não mudou
    agua_b = db.query(Cobranca).join(Conta).filter(Conta.tipo == "agua", Cobranca.apartamento_id == id2).one()
    assert agua_b.morador_nome == "Fulana B"


@pytest.mark.parametrize(
    ("usuario", "na_cobranca", "esperado"),
    [
        ("Lucia Mendes", "Lúcia Mendes", True),
        ("Lucia Mendes", "Lúcia", True),  # só o primeiro nome na planilha
        ("Lucia Mendes", "Lúcia M. de Oliveira", False),  # outra Lúcia (outro sobrenome)
        ("Lúcia Maria de Oliveira", "Lúcia M. de Oliveira", True),
        ("Paula Ribeiro", "Rita T. dos Santos", False),
        ("Bia Lima", "Ana Souza e Bia Lima", True),  # duas pessoas no apartamento
        ("Paula Ribeiro", None, False),  # mês sem nome (apartamento vazio): não aparece
    ],
)
def test_mesmo_morador(usuario, na_cobranca, esperado):
    from app.regras import mesmo_morador

    assert mesmo_morador(usuario, na_cobranca) is esperado
