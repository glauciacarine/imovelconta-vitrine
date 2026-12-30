"""Avisos para todos, para um ou para vários apartamentos marcados."""

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.database as banco
from app.api import avisos, esquemas
from app.api.painel import montar_painel
from app.database import Base
from app.models import Apartamento, Aviso, Usuario, UsuarioApartamento, avisos_apartamentos
from app.regras import motivo_para_nao_excluir_apartamento


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    s = sessionmaker(bind=engine)()
    for numero in ("101", "102", "204"):
        apto = Apartamento(numero=numero, ativo=True)
        pessoa = Usuario(nome=f"Pessoa {numero}", senha_hash="x", ativo=True, administrador=False, principal=True)
        s.add_all([apto, pessoa])
        s.flush()
        s.add(UsuarioApartamento(usuario_id=pessoa.id, apartamento_id=apto.id))
    s.commit()
    return s


def ids(db, *numeros):
    return [db.query(Apartamento).filter_by(numero=n).one().id for n in numeros]


def entrada(destinos):
    return esquemas.AvisoEntrada(titulo="Portão", texto="Texto", apartamento_ids=destinos)


def quem_ve(db):
    return [p.nome[-3:] for p in db.query(Usuario).order_by(Usuario.nome) if montar_painel(db, p)["avisos"]]


def test_varios_apartamentos_num_aviso_so(db):
    resposta = avisos.criar(entrada(ids(db, "204", "101")), db)
    assert resposta["apartamento_numeros"] == ["101", "204"]
    assert db.query(Aviso).count() == 1
    assert quem_ve(db) == ["101", "204"]


def test_para_todos(db):
    assert avisos.criar(entrada(None), db)["apartamento_ids"] == []
    assert quem_ve(db) == ["101", "102", "204"]


def test_editar_troca_os_apartamentos(db):
    aviso = avisos.criar(entrada(ids(db, "101", "102")), db)
    avisos.atualizar(aviso["id"], entrada(ids(db, "204")), db)
    assert quem_ve(db) == ["204"]
    avisos.atualizar(aviso["id"], entrada(None), db)
    assert quem_ve(db) == ["101", "102", "204"]


@pytest.mark.parametrize("destinos", [[], [999]])
def test_sem_apartamento_valido_nao_publica(db, destinos):
    with pytest.raises(HTTPException):
        avisos.criar(entrada(destinos), db)
    assert db.query(Aviso).count() == 0


def test_tela_antiga_nao_publica_para_todos_por_engano():
    with pytest.raises(ValidationError):
        esquemas.AvisoEntrada(titulo="Portão", texto="Texto", apartamento_id=1)


def test_excluir_o_aviso_e_o_apartamento(db):
    aviso = avisos.criar(entrada(ids(db, "101", "204")), db)
    apto = db.query(Apartamento).filter_by(numero="204").one()
    assert "avisos direcionados" in motivo_para_nao_excluir_apartamento(db, apto)
    avisos.excluir(aviso["id"], db)
    assert db.query(avisos_apartamentos).count() == 0
    assert "avisos direcionados" not in (motivo_para_nao_excluir_apartamento(db, apto) or "")


def test_avisos_antigos_continuam_com_o_mesmo_apartamento(db, monkeypatch):
    monkeypatch.setattr(banco, "engine", db.get_bind())
    db.execute(text(
        "INSERT INTO avisos (titulo, texto, apartamento_id, visivel, criado_em, posicao) "
        f"VALUES ('Antigo', 'Texto', {ids(db, '102')[0]}, 1, '2026-12-01', 0)"
    ))
    db.commit()
    banco.atualizar_banco()
    banco.atualizar_banco()  # ligar o sistema de novo não duplica
    assert db.query(avisos_apartamentos).count() == 1
    assert quem_ve(db) == ["102"]
