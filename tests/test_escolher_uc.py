"""Automação da luz: achar a UC no site da RGE, que esconde da lista a UC que já está aberta."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "automacao"))

from baixar_contas_cpfl import AgenciaCpfl, SessaoCaiu, uc_formatada  # noqa: E402

UC, OUTRA = "111111111111", "222222222222"
TITULAR_A, TITULAR_B = "11111111111 TITULAR A", "22222222222 TITULAR B"


class PaginaFalsa:
    """Aceita qualquer clique ou espera; o que importa nos testes é o caminho escolhido."""

    def __getattr__(self, _nome):
        return self

    def __call__(self, *_a, **_k):
        return self

    def count(self):
        return 1


class SiteFalso(AgenciaCpfl):
    """A lista do site por titular, sem Chrome: a UC aberta não aparece nela."""

    def __init__(self, unidades, aberta, topo_carrega=True, na_pagina=None, caiu=False):
        self.pagina = PaginaFalsa()
        self.unidades, self.aberta, self.topo_carrega = unidades, aberta, topo_carrega
        self.na_pagina = aberta if na_pagina is None else na_pagina
        self.caiu = caiu
        self.na_lista = False
        self.titular = TITULAR_A
        self.lista_titulares = list(unidades)
        self.titular_de = {}
        self.clicou = False
        self.abertas = []

    def uc_ativa(self):
        return self.aberta if self.topo_carrega else ""

    def _abrir_lista_de_ucs(self):
        self.na_lista = True

    def escolher_titular(self, titular):
        assert self.na_lista, "trocou o titular fora da tela da lista"
        self.titular = titular

    def _ucs_na_tela(self):
        if not self.na_lista:
            return {}
        return {uc: f"Número da UC: {uc_formatada(uc)}" for uc in self.unidades[self.titular] if uc != self.aberta}

    def _virar_pagina(self, _nome):
        return False

    def _pesquisar_uc(self, _uc):
        return self._ucs_na_tela()

    def _ir_para_historico(self, uc=""):
        self.na_lista = False
        if self.caiu:
            raise SessaoCaiu("o site desconectou")

    def _uc_da_pagina(self):
        return self.na_pagina

    def _clicar_na_uc(self, rotulo):
        self.clicou = True
        self.aberta = "".join(c for c in rotulo if c.isdigit())
        self.abertas.append(self.aberta)
        self.na_lista = False

    def o_que_tem_na_tela(self):
        return ""


def test_uc_ja_aberta_com_o_topo_sem_carregar_e_reconhecida():
    site = SiteFalso({TITULAR_A: [UC, OUTRA]}, aberta=UC, topo_carrega=False)
    site.titular_de = {UC: TITULAR_A}
    site.escolher_uc(UC)
    assert not site.clicou  # já estava aberta: não escolheu outra


@pytest.mark.parametrize("na_pagina", [OUTRA, ""])
def test_sem_o_numero_certo_na_pagina_nao_aceita(na_pagina):
    site = SiteFalso({TITULAR_A: [OUTRA]}, aberta=OUTRA, topo_carrega=False, na_pagina=na_pagina)
    with pytest.raises(RuntimeError, match="a UC não apareceu"):
        site.escolher_uc(UC)


def test_sem_saber_qual_esta_aberta_abre_outra_e_volta_para_a_pedida():
    site = SiteFalso({TITULAR_A: [UC, OUTRA]}, aberta=UC, topo_carrega=False, na_pagina="")
    site.titular_de = {UC: TITULAR_A, OUTRA: TITULAR_A}
    site.escolher_uc(UC)
    assert site.abertas == [OUTRA, UC]  # termina na pedida, nunca na outra


def test_procura_nos_outros_titulares_quando_o_anotado_esta_errado():
    site = SiteFalso({TITULAR_A: [OUTRA], TITULAR_B: [UC]}, aberta=OUTRA)
    site.titular_de = {UC: TITULAR_A}
    site.escolher_uc(UC)
    assert site.clicou
    assert site.titular_de[UC] == TITULAR_B


def test_site_desconectado_pede_o_login_em_vez_de_dizer_que_a_uc_sumiu():
    site = SiteFalso({TITULAR_A: [OUTRA]}, aberta=OUTRA, topo_carrega=False, caiu=True)
    with pytest.raises(SessaoCaiu):
        site.escolher_uc(UC)


def test_lista_que_demora_a_carregar_nao_e_tida_como_vazia():
    site = SiteFalso({TITULAR_A: [UC]}, aberta=OUTRA)
    leituras = iter([{}] * 6)  # uns 7 segundos vazia, e só então a UC aparece
    cheia = {UC: "Número da UC: 1"}
    site._ucs_na_tela = lambda: next(leituras, cheia)
    assert site._lista_estavel() == cheia
