"""Acesso encerrado no dia seguinte à data de saída."""

from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.dependencias import usuario_logado
from app.security import marca_da_senha
from app.database import Base
from app.models import Usuario
from app.regras import acesso_encerrado


def _u(saida=None, admin=False):
    return Usuario(nome="Ana", senha_hash="x", ativo=True, administrador=admin, data_saida=saida)


def test_entra_ate_o_dia_da_saida_e_bloqueia_no_seguinte():
    u = _u(date(2026, 12, 20))
    assert not acesso_encerrado(u, date(2026, 12, 19))
    assert not acesso_encerrado(u, date(2026, 12, 20))
    assert acesso_encerrado(u, date(2026, 12, 21))


def test_sem_saida_ou_administrador_nao_bloqueia():
    assert not acesso_encerrado(_u(), date(2030, 1, 1))
    assert not acesso_encerrado(_u(date(2026, 1, 1), admin=True), date(2030, 1, 1))


def test_sessao_aberta_cai_depois_da_saida():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    ontem = _u(date.today() - timedelta(days=1))
    hoje = _u(date.today())
    db.add_all([ontem, hoje])
    db.commit()

    pedido = SimpleNamespace(session={"usuario_id": ontem.id, "senha": marca_da_senha(ontem.senha_hash)})
    with pytest.raises(HTTPException) as e:
        usuario_logado(pedido, db)
    assert e.value.status_code == 401 and "usuario_id" not in pedido.session

    assert usuario_logado(SimpleNamespace(session={"usuario_id": hoje.id, "senha": marca_da_senha(hoje.senha_hash)}), db) is hoje
