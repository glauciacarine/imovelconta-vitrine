"""Ver painel: a administração vê os mesmos dados que a moradora, e nunca avisa um pagamento por ela."""

import asyncio

import pytest
from fastapi import HTTPException

from app.api.esquemas import Painel
from app.api.pagamentos import informar_pagamento
from app.api.painel import painel, painel_de_outra_pessoa
from app.models import Apartamento, Cobranca, PagamentoInformado, Usuario
from tests.test_mes_so_com_aluguel import db, lancar  # noqa: F401

MES = "2027-01"


def preparar(db):
    for tipo, valor in (("aluguel", 150000), ("agua", 8074), ("internet", 3500)):
        lancar(db, tipo, MES, valor)


def os_dois(db):
    """O que o site manda para a moradora e o que manda para a administração no "Ver painel"."""
    ana = db.query(Usuario).filter_by(administrador=False).one()
    return tuple(Painel.model_validate(d, from_attributes=True).model_dump()
                 for d in (painel(ana, db), painel_de_outra_pessoa(ana.id, db)))


def test_mesmos_dados_em_aberto_informado_e_pago(db):  # noqa: F811
    preparar(db)
    dela, da_administracao = os_dois(db)
    assert len(dela["contas"]) == 3 and dela == da_administracao

    db.add(PagamentoInformado(usuario_id=dela["usuario"]["id"], apartamento_id=db.query(Apartamento).one().id,
                              referencia=MES, tipo="mes"))
    db.commit()
    dela, da_administracao = os_dois(db)
    assert len(dela["pagamentos_informados"]) == 1 and dela == da_administracao

    for cobranca in db.query(Cobranca):
        cobranca.paga = True
    db.commit()
    dela, da_administracao = os_dois(db)
    assert all(c["paga"] for c in dela["contas"]) and dela == da_administracao


def test_administracao_nao_avisa_pagamento_no_lugar_dela(db):  # noqa: F811
    preparar(db)
    adm = Usuario(nome="Administração", senha_hash="x", ativo=True, administrador=True, principal=False)
    db.add(adm)
    db.commit()
    with pytest.raises(HTTPException) as recusa:
        asyncio.run(informar_pagamento(db.query(Apartamento).one().id, MES, "mes", None, adm, db))
    assert recusa.value.status_code == 403
    assert db.query(PagamentoInformado).count() == 0
