"""Troca do nome do(a) Morador(a) nas cobranças (dados fictícios)."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import Apartamento, Cobranca, Conta, Usuario, UsuarioApartamento
from app.trocar_nome_cobrancas import trocar


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    s = sessionmaker(bind=engine)()
    apto, outro = Apartamento(numero="204", ativo=True), Apartamento(numero="101", ativo=True)
    s.add_all([apto, outro])
    s.flush()
    carla = Usuario(nome="Carla Mendes Souza", senha_hash="x", ativo=True, administrador=False, principal=True)
    s.add(carla)
    s.flush()
    s.add(UsuarioApartamento(usuario_id=carla.id, apartamento_id=apto.id))
    for apto_id, nome in ((apto.id, "Otávio Duarte"), (apto.id, "Otávio Duarte"), (apto.id, "Outra Pessoa"),
                          (outro.id, "Otávio Duarte")):
        conta = Conta(tipo="aluguel", referencia="2024-01", valor_total_centavos=100, arquivo="")
        conta.cobrancas.append(Cobranca(apartamento_id=apto_id, valor_centavos=100, morador_nome=nome, paga=True))
        s.add(conta)
    s.commit()
    return s


def test_troca_so_no_apartamento_e_usa_o_nome_do_cadastro(db):
    quantas, nome = trocar(db, "204", "otavio duarte", "Carla Souza")
    db.commit()
    assert (quantas, nome) == (2, "Carla Mendes Souza")
    nomes = sorted((c.apartamento.numero, c.morador_nome) for c in db.query(Cobranca).all())
    assert nomes == [("101", "Otávio Duarte"), ("204", "Carla Mendes Souza"), ("204", "Carla Mendes Souza"),
                     ("204", "Outra Pessoa")]


def test_cadastro_nao_encontrado(db):
    with pytest.raises(SystemExit):
        trocar(db, "204", "Otávio Duarte", "Ninguém Assim")
