"""Acerto de saída: o exemplo combinado com a administradora (saída em 20/12/2026)."""

from datetime import date

from app.regras import calcular_acerto


def _exemplo(**extra):
    dados = dict(
        aluguel=90000, iptu=3000, internet=3500, condominio=5000, agua=8000,
        leitura_saida=12480, leitura_ultima_conta=12390, kwh_ultima_conta=150, valor_ultima_conta=12000,
        itens=[("Material de pintura", 25000, False), ("Mão de obra", 30000, False), ("Taxa de limpeza", 15000, False)],
    )
    dados.update(extra)
    return calcular_acerto(date(2026, 12, 20), **dados)


def test_exemplo_combinado():
    r = _exemplo()
    assert (r["dias_mes"], r["dias_morados"], r["dias_nao_morados"]) == (30, 20, 10)  # o mês conta como 30 dias
    # aluguel dos dias morados (só informativo): 900 ÷ 30 × 20 = 600
    assert [(l["descricao"], l["valor_centavos"]) for l in r["informativo"]] == [("Aluguel dos 20 dias morados", 60000)]
    # água remanescente inteira (80,00); internet e condomínio pelos 20 dias morados
    # água remanescente inteira (80,00); luz; itens. A internet não entra no acerto.
    assert [l["valor_centavos"] for l in r["cobrar"]] == [8000, 7200, 25000, 30000, 15000]
    assert r["cobrar"][0]["descricao"].startswith("Água remanescente")
    # aluguel, condomínio e IPTU pagos adiantado: 900 − 600; 50 − 33,33; 30 − 20
    assert [l["valor_centavos"] for l in r["devolver"]] == [30000, 1667, 1000]
    assert r["total_cobrar_centavos"] == 85200
    assert r["total_devolver_centavos"] == 32667
    assert r["saldo_centavos"] == 52500  # R$ 525,33 -> R$ 525 (real mais próximo)
    assert r["avisos"] == []


def test_saldo_negativo_a_pessoa_recebe_sem_centavos():
    r = _exemplo(itens=[("Desconto combinado", 100000, True)])
    assert r["diferenca_centavos"] == 15200 - 132667
    assert r["saldo_centavos"] == -117500  # recebe R$ 1.175 (R$ 1.174,67 arredondado)


def test_saida_no_ultimo_dia_nao_devolve_aluguel():
    r = calcular_acerto(date(2026, 11, 30), aluguel=90000, iptu=3000, agua=6000)
    assert r["devolver"] == []
    assert r["cobrar"][0]["valor_centavos"] == 6000


def test_sem_leitura_avisa_e_nao_cobra_luz():
    r = _exemplo(leitura_saida=None)
    assert not any(l["descricao"].startswith("Luz") for l in r["cobrar"])
    assert r["avisos"]


def test_leitura_menor_que_a_ultima_avisa():
    r = _exemplo(leitura_saida=12000)
    assert "menor" in r["avisos"][0]


# ---------- API (montar e salvar) ----------

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import esquemas
from app.api.acerto import montar_acerto, salvar_acerto
from app.api.painel import montar_painel
from app.database import Base
from app.models import Apartamento, Cobranca, Conta, Usuario, UsuarioApartamento


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _pessoa(db):
    apto = Apartamento(numero="102", ativo=True, valor_aluguel_centavos=90000, valor_iptu_centavos=3000,
                       valor_internet_centavos=3500, valor_condominio_centavos=5000)
    db.add(apto)
    db.flush()
    u = Usuario(nome="Ana Souza", senha_hash="x", principal=True, administrador=False, ativo=True,
                data_saida=date(2026, 12, 20), leitura_luz_saida=12480)
    db.add(u)
    db.flush()
    db.add(UsuarioApartamento(usuario_id=u.id, apartamento_id=apto.id))
    agua = Conta(tipo="agua", referencia="2026-11", valor_total_centavos=40000, arquivo="a.pdf")
    db.add(agua)
    db.flush()
    db.add(Cobranca(conta_id=agua.id, apartamento_id=apto.id, valor_centavos=8000, morador_nome="Ana Souza"))
    db.commit()
    return u


def test_sugestao_usa_o_cadastro_e_a_agua_pela_ultima_conta(db):
    u = _pessoa(db)
    a = montar_acerto(db, u)
    assert a["salvo"] is False
    assert (a["aluguel"], a["iptu"], a["condominio"]) == (900, 30, 50)
    # água remanescente: 80,00 da última conta ÷ 30 × 20 dias morados (saída em 20/12)
    assert (a["agua_ultima_conta"], a["agua_sugerida"], a["agua"]) == (80, 53.33, 53.33)
    linha = next(l for l in a["cobrar"] if l["descricao"].startswith("Água"))
    assert linha["conta"] == "80,00 da última conta ÷ 30 × 20 dias"
    assert not any("Internet" in l["descricao"] for l in a["cobrar"])
    assert "Faltam os dados da última conta" in a["avisos"][0]
    assert montar_painel(db, u)["acerto"] is None  # a pessoa só vê depois de salvo


def test_salvar_e_a_pessoa_ve_no_painel_so_se_marcado(db):
    u = _pessoa(db)
    dados = esquemas.AcertoEntrada(
        aluguel="900,00", iptu="30,00", internet="35,00", condominio="50,00", agua="80,00", visivel_morador=True,
        leitura_ultima_conta="12.390", kwh_ultima_conta="150", valor_ultima_conta="120,00",
        itens=[
            {"descricao": "Material de pintura", "valor": "250,00"},
            {"descricao": "Mão de obra", "valor": "300,00"},
            {"descricao": "Taxa de limpeza", "valor": "150,00"},
            {"descricao": "", "valor": ""},
        ],
    )
    a = salvar_acerto(u.id, dados, db)
    assert a["salvo"] and a["saldo"] == 525 and a["total_cobrar"] == 852 and a["total_devolver"] == 326.67
    assert len(a["itens"]) == 3 and a["visivel_morador"]
    assert montar_painel(db, u)["acerto"]["saldo"] == 525
    # Sem marcar "mostrar para o(a) morador(a)": continua salvo, mas só a administração vê
    a = salvar_acerto(u.id, dados.model_copy(update={"visivel_morador": False}), db)
    assert a["salvo"] and not a["visivel_morador"]
    assert montar_painel(db, u)["acerto"] is None


def test_simular_nao_salva(db):
    from app.api.acerto import simular_acerto
    from app.models import AcertoSaida
    u = _pessoa(db)
    a = simular_acerto(u.id, esquemas.AcertoEntrada(aluguel="900,00", itens=[{"descricao": "Limpeza", "valor": "150"}]), db)
    assert a["salvo"] is False and a["total_cobrar"] == 150 and a["total_devolver"] == 300
    assert db.query(AcertoSaida).count() == 0
    assert montar_painel(db, u)["acerto"] is None


def test_mes_de_31_e_fevereiro_contam_como_30():
    # 31/12 (último dia): nada a devolver
    assert calcular_acerto(date(2026, 12, 31), aluguel=90000)["devolver"] == []
    # 28/02 (último dia de fevereiro): também 30 dias morados
    assert calcular_acerto(date(2027, 2, 28), aluguel=90000)["dias_morados"] == 30
    # 10/12: 10 dias morados, 20 a devolver (o exemplo da folha: 1.250 ÷ 30 × 10 = 416,67)
    r = calcular_acerto(date(2026, 12, 10), aluguel=125000)
    assert r["informativo"][0]["valor_centavos"] == 41667
    assert r["devolver"][0]["valor_centavos"] == 125000 - 41667


def test_exemplo_completo_com_arredondamento_do_saldo():
    """Saída em 10/12, aluguel 950, condomínio 60, IPTU 30 (valores fictícios)."""
    r = calcular_acerto(
        date(2026, 12, 10), aluguel=95000, iptu=3000, condominio=6000, agua=4000,
        leitura_saida=12100, leitura_ultima_conta=12000, kwh_ultima_conta=200, valor_ultima_conta=18150,
        itens=[("Limpeza", 15000, False), ("Material da pintura", 60000, False), ("Serviço da pintura", 70000, False)],
    )
    luz = next(l for l in r["cobrar"] if l["descricao"].startswith("Luz"))
    assert luz["valor_centavos"] == 9075  # 100 kWh × 181,50 ÷ 200
    assert r["total_devolver_centavos"] == 69333  # (950 + 60 + 30) − 346,67 dos 10 dias
    assert r["saldo_centavos"] == 88700  # R$ 887,42 -> R$ 887


def test_leitura_da_saida_digitada_no_acerto_vai_para_o_cadastro(db):
    u = _pessoa(db)
    salvar_acerto(u.id, esquemas.AcertoEntrada(leitura_saida="12.100", leitura_ultima_conta="12000",
                                               kwh_ultima_conta="200", valor_ultima_conta="180,00"), db)
    db.refresh(u)
    assert u.leitura_luz_saida == 12100
