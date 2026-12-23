"""Outros moradores do apartamento (sem acesso ao site): só os nomes, em texto."""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api import esquemas
from app.api.apartamentos import atualizar
from app.database import Base
from app.models import Apartamento


def test_grava_mantem_e_apaga_outros_moradores():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    apto = Apartamento(numero="102", instalacao_rge="222222222222", ativo=True)
    db.add(apto)
    db.commit()

    atualizar(apto.id, esquemas.ApartamentoEntrada(numero="102", instalacao_rge="222222222222",
                                                   outros_moradores="  Bia Lima, Carlos Lima "), db)
    assert apto.outros_moradores == "Bia Lima, Carlos Lima"
    atualizar(apto.id, esquemas.ApartamentoEntrada(numero="102", instalacao_rge="222222222222"), db)  # não enviado
    assert apto.outros_moradores == "Bia Lima, Carlos Lima"
    atualizar(apto.id, esquemas.ApartamentoEntrada(numero="102", instalacao_rge="222222222222",
                                                   outros_moradores=""), db)
    assert apto.outros_moradores is None
