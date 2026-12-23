"""Cobranças → Pix: chave com tipo e nome, uma por cobrança, e o que chega ao painel."""

from datetime import date

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import esquemas, pix
from app.api.painel import montar_painel
from app.database import Base
from app.models import Apartamento, Usuario, UsuarioApartamento


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    s = sessionmaker(bind=engine)()
    apto = Apartamento(numero="102", ativo=True)
    s.add(apto)
    s.flush()
    ana = Usuario(nome="Ana", senha_hash="x", ativo=True, administrador=False, principal=True,
                  data_chegada=date(2026, 1, 1))
    s.add(ana)
    s.flush()
    s.add(UsuarioApartamento(usuario_id=ana.id, apartamento_id=apto.id))
    s.commit()
    return s


def entrada(**campos):
    base = {"cobranca": "mes", "tipo": "email", "chave": "Pix@Exemplo.com", "nome": "Maria da Silva"}
    return esquemas.ChavePixEntrada(**{**base, **campos})


@pytest.mark.parametrize("tipo,chave,guardada,formatada", [
    ("cpf", "529.982.247-25", "52998224725", "529.982.247-25"),
    ("cnpj", "11.222.333/0001-81", "11222333000181", "11.222.333/0001-81"),
    ("celular", "+55 (54) 99999-8888", "54999998888", "(54) 99999-8888"),
    ("email", " Pix@Exemplo.com ", "pix@exemplo.com", "pix@exemplo.com"),
    ("aleatoria", "3F2A9C1E7B4D4E8A9C2B5D6E7F8A9B0C", "3f2a9c1e-7b4d-4e8a-9c2b-5d6e7f8a9b0c",
     "3f2a9c1e-7b4d-4e8a-9c2b-5d6e7f8a9b0c"),
])
def test_cada_tipo(db, tipo, chave, guardada, formatada):
    salva = pix.criar(entrada(tipo=tipo, chave=chave), db)
    assert salva["chave"] == guardada and salva["chave_formatada"] == formatada


@pytest.mark.parametrize("tipo,chave", [("cpf", "123.456.789-00"), ("cnpj", "11.222.333/0001-00"),
                                        ("celular", "9999-8888"), ("email", "sem-arroba"), ("aleatoria", "abc"),
                                        ("", "x@y.com")])
def test_recusa_chave_errada(db, tipo, chave):
    with pytest.raises(HTTPException):
        pix.criar(entrada(tipo=tipo, chave=chave), db)


def test_uma_por_cobranca_nome_obrigatorio_e_painel(db):
    with pytest.raises(HTTPException, match="nome de quem recebe"):
        pix.criar(entrada(nome="  "), db)
    mes = pix.criar(entrada(), db)
    with pytest.raises(HTTPException, match="já tem uma chave"):
        pix.criar(entrada(), db)
    pix.criar(entrada(cobranca="internet", tipo="celular", chave="54999998888", nome="João"), db)
    painel = montar_painel(db, db.query(Usuario).first())["pix"]
    assert painel["mes"]["nome"] == "Maria da Silva" and painel["mes"]["tipo_nome"] == "E-mail"
    assert painel["internet"]["chave_formatada"] == "(54) 99999-8888"
    pix.excluir(mes["id"], db)
    assert "mes" not in montar_painel(db, db.query(Usuario).first())["pix"]
