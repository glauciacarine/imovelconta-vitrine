"""Moradia guardada na pessoa: nº de pessoas e quem morava junto não mudam quando o apartamento muda."""

from datetime import date, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import esquemas
from app.api.apartamentos import listar
from app.api.moradores import atualizar, detalhar
from app.database import Base
from app.models import Apartamento, Usuario, UsuarioApartamento


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    s = sessionmaker(bind=engine)()
    s.add(Apartamento(numero="204", ativo=True, qtd_moradores=2))
    admin = Usuario(nome="Admin", senha_hash="x", ativo=True, administrador=True, principal=False)
    ana = Usuario(nome="Ana Souza", login="ana", senha_hash="x", ativo=True, administrador=False, principal=True)
    s.add_all([admin, ana])
    s.flush()
    s.add(UsuarioApartamento(usuario_id=ana.id, apartamento_id=1))
    s.commit()
    return s


def salvar(db, **campos):
    ana = db.query(Usuario).filter_by(login="ana").one()
    admin = db.query(Usuario).filter_by(administrador=True).one()
    base = {"nome": "Ana Souza", "login": "ana", "apartamento_id": 1, "principal": True}
    return atualizar(ana.id, esquemas.MoradorEntrada(**{**base, **campos}), admin, db)


def test_quem_mora_hoje_atualiza_o_apartamento_e_guarda_em_si(db):
    salvar(db, qtd_moradores="2", moradores_junto=" Bia Lima ")
    ana = db.query(Usuario).filter_by(login="ana").one()
    assert ana.pessoas_no_apartamento == 2 and ana.moradores_junto == "Bia Lima"
    assert db.get(Apartamento, 1).qtd_moradores == 2
    assert listar(db)[0].moradores_junto == "Bia Lima"  # aparece na lista de Apartamentos


def test_quem_ja_saiu_guarda_o_historico_sem_mexer_no_apartamento(db):
    salvar(db, qtd_moradores="2", moradores_junto="Bia Lima")
    ontem = (date.today() - timedelta(days=1)).isoformat()
    salvar(db, data_saida=ontem)
    db.get(Apartamento, 1).qtd_moradores = 0  # o apartamento ficou vazio
    db.commit()
    ana = db.query(Usuario).filter_by(login="ana").one()
    admin = db.query(Usuario).filter_by(administrador=True).one()
    assert detalhar(ana.id, admin, db)["qtd_moradores"] == 2  # continua 2 no cadastro dela
    salvar(db, qtd_moradores="3")  # corrigindo o histórico dela
    assert ana.pessoas_no_apartamento == 3 and db.get(Apartamento, 1).qtd_moradores == 0
    assert listar(db)[0].moradores_junto is None  # o apartamento não mostra quem já saiu
    salvar(db, moradores_junto="")
    assert ana.moradores_junto is None


def test_moradora_antiga_sem_login_pode_ser_salva(db):
    """Moradora antiga importada do histórico: sem e-mail e sem usuário, só para guardar a moradia."""
    from app.models import Usuario as U
    antiga = U(nome="Carla Antiga", senha_hash="x", ativo=True, administrador=False, principal=True,
               data_saida=date(2024, 5, 31))
    db.add(antiga)
    db.flush()
    db.add(UsuarioApartamento(usuario_id=antiga.id, apartamento_id=1))
    db.commit()
    admin = db.query(U).filter_by(administrador=True).one()
    atualizar(antiga.id, esquemas.MoradorEntrada(nome="Carla Antiga", apartamento_id=1, principal=True,
                                                 qtd_moradores="2", moradores_junto="Dani Antiga"), admin, db)
    assert antiga.pessoas_no_apartamento == 2 and antiga.moradores_junto == "Dani Antiga"
    assert db.get(Apartamento, 1).qtd_moradores == 2  # o apartamento continua com o número de hoje
    # quem mora hoje continua precisando de e-mail ou usuário
    from fastapi import HTTPException
    with pytest.raises(HTTPException, match="e-mail ou o usuário"):
        atualizar(antiga.id, esquemas.MoradorEntrada(nome="Carla Antiga", apartamento_id=1, data_saida=""),
                  admin, db)


def test_varios_nomes_um_por_linha_e_so_no_responsavel(db):
    salvar(db, qtd_moradores="3", moradores_junto="Bia Lima\n  \nCarlos Lima\n")
    ana = db.query(Usuario).filter_by(login="ana").one()
    assert ana.moradores_junto == "Bia Lima\nCarlos Lima"
    salvar(db, moradores_junto="Dani Lima, Edu Lima")  # o jeito antigo, com vírgula, também vale
    assert ana.moradores_junto == "Dani Lima\nEdu Lima"
    # quem não é responsável não guarda nem muda o número do apartamento
    salvar(db, principal=False, qtd_moradores="9", moradores_junto="Outra Pessoa")
    assert ana.pessoas_no_apartamento == 3 and ana.moradores_junto == "Dani Lima\nEdu Lima"
    assert db.get(Apartamento, 1).qtd_moradores == 3
