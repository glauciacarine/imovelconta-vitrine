"""Regras de dinheiro: rateio da água, valores digitados e vencimento do mês."""

from datetime import date
from types import SimpleNamespace

import pytest

from app.regras import (
    arredondar_centavos,
    dividir_conta_de_agua,
    ler_referencia,
    ler_valor_em_centavos,
    vencimento_do_mes,
)

# Moradores de cada apartamento na planilha de controle de dezembro
PESSOAS = {"101": 0, "102": 1, "103": 1, "104": 1, "105": 1.5, "201": 0, "202": 1, "203": 1, "204": 2, "205": 6}


def apartamento(numero, moradores, ativo=True, divide_taxa=True):
    return SimpleNamespace(numero=numero, qtd_moradores=moradores, ativo=ativo, divide_taxa_agua=divide_taxa)


def predio(**extras):
    aptos = [apartamento(n, p) for n, p in PESSOAS.items()]
    aptos += [apartamento(n, **opcoes) for n, opcoes in extras.items()]
    return aptos


def por_numero(partes):
    return {apto.numero: (taxa, consumo) for apto, taxa, consumo in partes}


class TestRateioDaAgua:
    def test_bate_com_a_planilha_de_dezembro(self):
        # Fatura de R$ 1.034,12 com R$ 303,73 de serviço básico
        partes, erro = dividir_conta_de_agua(103412, 30373, predio())
        assert erro is None
        valores = {n: taxa + consumo for n, (taxa, consumo) in por_numero(partes).items()}
        assert valores["101"] == 3037  # vazio: só a taxa
        assert valores["102"] == 8074  # 1 pessoa
        assert valores["105"] == 10593  # 1,5 pessoa
        assert valores["204"] == 13112  # 2 pessoas
        assert valores["205"] == 33260  # 6 pessoas
        # cada parte é arredondada; os centavos que sobram não são repassados
        assert sum(valores.values()) == 103409

    def test_taxa_dividida_por_todos_que_dividem_inclusive_inativos(self):
        aptos = predio()
        aptos[5].ativo = False  # o 201 está inativo, mas continua dividindo a taxa
        partes, _ = dividir_conta_de_agua(103412, 30373, aptos)
        assert por_numero(partes)["201"][0] == 3037  # 303,73 ÷ 10

    def test_quem_nao_divide_a_taxa_paga_so_o_consumo(self):
        aptos = predio(Cond={"moradores": 1, "divide_taxa": False})
        partes, _ = dividir_conta_de_agua(103412, 30373, aptos)
        taxa, consumo = por_numero(partes)["Cond"]
        assert taxa == 0
        assert consumo > 0
        assert por_numero(partes)["102"][0] == 3037  # a taxa continua dividida por 10

    def test_taxa_maior_que_o_total_da_erro(self):
        partes, erro = dividir_conta_de_agua(10000, 20000, predio())
        assert partes == []
        assert "taxa" in erro.lower()

    def test_sem_moradores_cadastrados_da_erro(self):
        aptos = [apartamento(n, 0) for n in PESSOAS]
        _, erro = dividir_conta_de_agua(103412, 30373, aptos)
        assert "moradores" in erro.lower()


class TestValores:
    @pytest.mark.parametrize(
        ("digitado", "centavos"),
        [("1.034,12", 103412), ("303,73", 30373), ("900", 90000), ("0,5", 50)],
    )
    def test_le_valores_em_reais(self, digitado, centavos):
        valor, erro = ler_valor_em_centavos(digitado)
        assert erro is None
        assert valor == centavos

    def test_arredonda_meio_centavo_para_cima(self):
        assert arredondar_centavos(3037.5) == 3038
        assert arredondar_centavos(3037.4) == 3037

    def test_referencia_aceita_ano_e_mes(self):
        assert ler_referencia("2026-11") == ("2026-11", None)
        assert ler_referencia("2026-13")[1] is not None


class TestVencimento:
    # A cobrança de dezembro (aluguel de 01 a 31/12) vence em 05/12
    def test_vence_no_dia_5_do_proprio_mes(self):
        assert vencimento_do_mes("2026-12") == date(2026, 12, 5)

    def test_janeiro_vence_em_janeiro(self):
        assert vencimento_do_mes("2027-01") == date(2027, 1, 5)


class TestArea:
    def test_aceita_virgula_e_ponto(self):
        from app.regras import ler_area

        assert ler_area("12,5") == (12.5, None)
        assert ler_area("8,175") == (8.175, None)
        assert ler_area("8.175") == (8.175, None)
        assert ler_area("8,1756") == (8.176, None)
        assert ler_area("12.5") == (12.5, None)
        assert ler_area("45 m²") == (45.0, None)
        assert ler_area("") == (None, None)

    def test_recusa_zero_e_texto(self):
        from app.regras import ler_area

        assert ler_area("0")[1] is not None
        assert ler_area("abc")[1] is not None
