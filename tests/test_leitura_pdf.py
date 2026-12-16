"""Leitura do texto das contas (luz da RGE e água da Corsan), sem precisar de PDF real."""

from datetime import date
from types import SimpleNamespace

from app.leitura_pdf import encontrar_apartamentos, encontrar_vencimento, ler_conta_de_agua, ler_valor_fatura

# Trecho no formato da fatura da Corsan (texto extraído com layout), com valores de exemplo
FATURA_AGUA = """
  MATRÍCULA        REFERÊNCIA    EMISSÃO       TOTAL A PAGAR
  1234567-8        11/2026       11/12/2026    R$ 1,034.12
  DESCRIÇÃO                                       VALOR
  VALOR AGUA                                      429.78
  VALOR ESGOTO                                    300.61
  SERVICO BASICO AGUA                             303.73
  TOTAL                                           1,034.12
  REFERÊNCIA   VENCIMENTO    TOTAL
  11/2026      11/12/2026    R$ 1,034.12
"""


class TestValorDaFatura:
    def test_aceita_ponto_ou_virgula_nos_centavos(self):
        assert ler_valor_fatura("1,034.12") == 103412
        assert ler_valor_fatura("1.034,12") == 103412
        assert ler_valor_fatura("429.78") == 42978
        assert ler_valor_fatura("429,78") == 42978


class TestContaDeAgua:
    def test_le_os_valores_da_fatura(self):
        lido = ler_conta_de_agua(FATURA_AGUA)
        assert lido["agua"] == 42978
        assert lido["esgoto"] == 30061
        assert lido["taxa"] == 30373
        assert lido["total"] == 103412

    def test_referencia_e_vencimento_vem_do_quadro_de_pagamento(self):
        lido = ler_conta_de_agua(FATURA_AGUA)
        assert lido["referencia"] == "2026-11"
        assert lido["vencimento"] == date(2026, 12, 11)


class TestContaDeLuz:
    def test_acha_o_apartamento_pelo_numero_da_instalacao_com_pontos(self):
        aptos = [SimpleNamespace(numero="201", instalacao_rge="123456700089"),
                 SimpleNamespace(numero="202", instalacao_rge="999888777666")]
        texto = "Número da UC 1.234.567.000-89  Vencimento 15/12/2026"
        assert [a.numero for a in encontrar_apartamentos(texto, aptos)] == ["201"]

    def test_sem_instalacao_cadastrada_nao_acha_nada(self):
        aptos = [SimpleNamespace(numero="201", instalacao_rge=None)]
        assert encontrar_apartamentos("UC 1.234.567.000-89", aptos) == []

    def test_le_o_vencimento_perto_da_palavra_vencimento(self):
        assert encontrar_vencimento("Emissão 01/12/2026 ... Vencimento 15/12/2026") == date(2026, 12, 15)

    def test_vencimento_da_conta_da_rge_pela_barra_do_mes(self):
        # Na RGE os rótulos são desenho: no texto ficam só "mês/ano vencimento R$ total"
        texto = ("1/2 25/11/2026 24/12/2026 04/01/2027 | Classificação: Convencional B1 Residencial | "
                 "24/11/2026 23/10/2026 32 | Protocolo ... 23:41:09NOV/2026 04/01/2027 R$ 512,40 | Violência")
        assert encontrar_vencimento(texto) == date(2027, 1, 4)

    def test_convencional_nao_e_vencimento(self):
        assert encontrar_vencimento("Classificação: Convencional B1 | 24/11/2026 23/10/2026") is None
