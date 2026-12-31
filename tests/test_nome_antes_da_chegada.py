"""Quem chega depois não aparece nas cobranças de antes nem vê esses meses no painel."""

from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import contas, painel
from app.api.contas import nome_dos_moradores
from app.api.painel import montar_painel
from app.corrigir_nomes_antes_da_chegada import corrigir, sem_o_nome
from app.database import Base
from app.models import Apartamento, Cobranca, Conta, Usuario, UsuarioApartamento


class DiaFixo(date):
    """Para os testes, hoje é sempre 15/12/2026: o resultado não muda com o passar do tempo."""

    @classmethod
    def today(cls):
        return cls(2026, 12, 15)


@pytest.fixture
def db(monkeypatch):
    monkeypatch.setattr(contas, "date", DiaFixo)
    monkeypatch.setattr(painel, "date", DiaFixo)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    s = sessionmaker(bind=engine)()
    apto = Apartamento(numero="203", ativo=True)
    s.add(apto)
    s.flush()
    sai = Usuario(nome="Ana Souza", senha_hash="x", ativo=True, administrador=False, principal=True,
                  data_chegada=date(2025, 3, 1), data_saida=date(2026, 12, 31))
    chega = Usuario(nome="Bia Lima", senha_hash="x", ativo=True, administrador=False, principal=True,
                    data_chegada=date(2027, 1, 1))
    s.add_all([sai, chega])
    s.flush()
    s.add_all([UsuarioApartamento(usuario_id=sai.id, apartamento_id=apto.id),
               UsuarioApartamento(usuario_id=chega.id, apartamento_id=apto.id)])
    s.commit()
    return s


def test_cobranca_leva_so_quem_mora_no_mes(db):
    apto = db.query(Apartamento).one()
    assert nome_dos_moradores(db, apto.id, "2026-12") == "Ana Souza"  # a Bia só chega em janeiro
    assert nome_dos_moradores(db, apto.id, "2027-01") == "Bia Lima"   # a Ana saiu em 31/12


def test_painel_nao_mostra_meses_antes_da_chegada(db):
    apto = db.query(Apartamento).one()
    conta = Conta(tipo="aluguel", referencia="2026-12", valor_total_centavos=90000, arquivo="")
    conta.cobrancas.append(Cobranca(apartamento_id=apto.id, valor_centavos=90000, morador_nome="Ana Souza e Bia Lima"))
    db.add(conta)
    db.commit()
    bia = db.query(Usuario).filter_by(nome="Bia Lima").one()
    assert montar_painel(db, bia)["contas"] == []  # mesmo com o nome dela gravado por engano


def test_corrige_as_cobrancas_antigas(db):
    apto = db.query(Apartamento).one()
    conta = Conta(tipo="aluguel", referencia="2026-12", valor_total_centavos=90000, arquivo="")
    conta.cobrancas.append(Cobranca(apartamento_id=apto.id, valor_centavos=90000, morador_nome="Ana Souza e Bia Lima"))
    db.add(conta)
    db.commit()
    assert corrigir(db) == [("203", 1)]  # só mostra
    assert db.query(Cobranca).one().morador_nome == "Ana Souza e Bia Lima"
    corrigir(db, gravar=True)
    assert db.query(Cobranca).one().morador_nome == "Ana Souza"
    assert corrigir(db) == []  # rodar de novo não acha mais nada


def test_sem_o_nome():
    assert sem_o_nome("Bia Lima", "Bia Lima") is None
    assert sem_o_nome("Ana Souza e Bia Lima", "Bia Lima") == "Ana Souza"


def test_aluguel_mensal_e_o_do_mes_da_chegada(db):
    from app.models import AluguelHistorico
    apto = db.query(Apartamento).one()
    apto.alugueis = [AluguelHistorico(valor_centavos=75000, desde=date(2024, 1, 1)),
                     AluguelHistorico(valor_centavos=95000, desde=date(2027, 1, 1))]
    apto.valor_aluguel_centavos = 75000  # o que vale hoje (dezembro)
    db.commit()
    bia = db.query(Usuario).filter_by(nome="Bia Lima").one()  # chega em 01/2027
    assert montar_painel(db, bia)["apartamentos"][0].valor_aluguel == 950.0
    ana = db.query(Usuario).filter_by(nome="Ana Souza").one()
    ana.data_saida = None  # quem já mora vê o de hoje
    db.commit()
    assert montar_painel(db, ana)["apartamentos"][0].valor_aluguel == 750.0
