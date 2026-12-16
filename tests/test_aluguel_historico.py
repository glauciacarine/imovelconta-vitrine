"""Histórico do aluguel (valor vigente no mês) e aviso de reajuste."""

from datetime import date

from app.models import AluguelHistorico, Apartamento
from app.regras import aluguel_vigente, aviso_de_reajuste, sincronizar_aluguel_atual, situacao_do_aluguel


def _apto(*linhas, reajuste=None, resolvido=False):
    apto = Apartamento(numero="102", ativo=True, proximo_reajuste=reajuste, reajuste_resolvido=resolvido)
    apto.alugueis = [AluguelHistorico(id=i + 1, valor_centavos=v, desde=d) for i, (v, d) in enumerate(linhas)]
    return apto


def test_valor_vigente_no_mes():
    apto = _apto((90000, None), (100000, date(2027, 2, 1)))
    assert aluguel_vigente(apto.alugueis, "2027-01").valor_centavos == 90000
    assert aluguel_vigente(apto.alugueis, "2027-02").valor_centavos == 100000
    assert aluguel_vigente(apto.alugueis, "2027-05").valor_centavos == 100000


def test_data_no_meio_do_mes_vale_para_o_mes():
    apto = _apto((90000, date(2026, 1, 1)), (95000, date(2026, 3, 10)))
    assert aluguel_vigente(apto.alugueis, "2026-03").valor_centavos == 95000
    assert aluguel_vigente(apto.alugueis, "2026-02").valor_centavos == 90000


def test_antes_do_primeiro_valor_nao_tem_aluguel():
    apto = _apto((90000, date(2026, 6, 1)))
    assert aluguel_vigente(apto.alugueis, "2026-05") is None


def test_sincroniza_o_valor_de_hoje_e_situacao():
    apto = _apto((90000, None), (100000, date(2027, 2, 1)))
    assert sincronizar_aluguel_atual(apto, date(2026, 12, 14))
    assert apto.valor_aluguel_centavos == 90000
    assert [situacao_do_aluguel(l, apto, date(2026, 12, 14)) for l in apto.alugueis] == ["atual", "futuro"]
    assert sincronizar_aluguel_atual(apto, date(2027, 2, 1))
    assert apto.valor_aluguel_centavos == 100000
    assert [situacao_do_aluguel(l, apto, date(2027, 2, 1)) for l in apto.alugueis] == ["anterior", "atual"]


def test_aviso_aparece_no_mes_anterior():
    apto = _apto((90000, None), reajuste=date(2027, 2, 1))
    assert aviso_de_reajuste(apto, date(2026, 12, 31)) is None
    assert aviso_de_reajuste(apto, date(2027, 1, 1)) == date(2027, 2, 1)
    assert aviso_de_reajuste(apto, date(2027, 3, 15)) == date(2027, 2, 1)  # continua até resolver


def test_aviso_de_janeiro_aparece_em_dezembro():
    apto = _apto((90000, None), reajuste=date(2027, 1, 10))
    assert aviso_de_reajuste(apto, date(2026, 12, 1)) == date(2027, 1, 10)
    assert aviso_de_reajuste(apto, date(2026, 11, 30)) is None


def test_aviso_some_com_novo_valor_ou_ja_resolvi():
    apto = _apto((90000, None), (100000, date(2027, 2, 1)), reajuste=date(2027, 2, 1))
    assert aviso_de_reajuste(apto, date(2027, 1, 5)) is None
    apto = _apto((90000, None), reajuste=date(2027, 2, 1), resolvido=True)
    assert aviso_de_reajuste(apto, date(2027, 1, 5)) is None


# ---------- API: gerar cobranças usa o valor do mês; registrar e excluir ----------

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import esquemas
from app.api.apartamentos import excluir_aluguel, registrar_aluguel, reajuste_resolvido, reajustes_pendentes
from app.api.contas import gerar_cobrancas_do_mes
from app.database import Base
from app.models import Conta


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _apto_no_banco(db):
    apto = Apartamento(numero="102", ativo=True, qtd_moradores=1)
    apto.alugueis = [AluguelHistorico(valor_centavos=90000, desde=None)]
    db.add(apto)
    db.commit()
    return apto


def test_gerar_cobrancas_usa_o_aluguel_do_mes(db):
    apto = _apto_no_banco(db)
    registrar_aluguel(apto.id, esquemas.AluguelEntrada(valor="1.000,00", desde="2027-02"), db)
    gerar_cobrancas_do_mes(esquemas.GerarMes(referencia="2027-01"), db)
    gerar_cobrancas_do_mes(esquemas.GerarMes(referencia="2027-02"), db)
    valores = {c.referencia: c.cobrancas[0].valor_centavos for c in db.query(Conta).filter(Conta.tipo == "aluguel")}
    assert valores == {"2027-01": 90000, "2027-02": 100000}


def test_registrar_e_excluir_valor(db):
    apto = _apto_no_banco(db)
    d = registrar_aluguel(apto.id, esquemas.AluguelEntrada(valor="1.000,00", desde="2099-02"), db)
    assert [(l["valor"], l["situacao"]) for l in d["alugueis"]] == [(1000.0, "futuro"), (900.0, "atual")]
    assert d["valor_aluguel"] == 900
    d = excluir_aluguel(apto.id, d["alugueis"][0]["id"], db)
    assert len(d["alugueis"]) == 1


def test_aviso_nas_pendencias_e_ja_resolvi(db):
    apto = _apto_no_banco(db)
    apto.proximo_reajuste = date.today()
    db.commit()
    assert [a["numero"] for a in reajustes_pendentes(db)] == ["102"]
    reajuste_resolvido(apto.id, db)
    assert reajustes_pendentes(db) == []
