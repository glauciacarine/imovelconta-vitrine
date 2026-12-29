"""Menu da automação: a opção que só confere a luz de todas as unidades."""

import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "automacao"))

import conferir_contas_cpfl  # noqa: E402
import menu_contas  # noqa: E402

MES = "2026-11"
PAGA, ABERTA, FALHA = "111111111111", "222222222222", "333333333333"
COND = "999999999999"


class CpflFalsa:
    """No lugar do Chrome na RGE. Não tem nada de baixar PDF: se o menu tentasse, daria erro."""

    def __init__(self, pasta_erros, escondido=False):
        self.pagina = self
        self.fechada = False
        self.escondido = escondido
        self.escolhidas = []
        self.cond_falha = False

    def esperar_login(self):
        pass

    def wait_for_timeout(self, _ms):
        pass

    def escolher_uc(self, uc):
        self.escolhidas.append(uc)
        if uc == COND and self.cond_falha:
            raise RuntimeError("a UC não apareceu")

    def salvar_erro(self, nome):
        return ""

    def situacao_do_mes(self, mes, uc):
        assert mes == MES
        if uc == PAGA:
            return {"situacao": "paga", "vencimento": None, "paga_em": date(2026, 12, 3), "valor": "R$ 123,45"}
        if uc == ABERTA:
            return {"situacao": "aberto", "vencimento": date(2026, 12, 20), "paga_em": None, "valor": "R$ 67,89"}
        raise RuntimeError("não achei a conta")

    def fechar(self):
        self.fechada = True


class SiteFalso:
    usuario = "teste"

    def __init__(self):
        self.situacoes = []
        self.aptos = [{"numero": "101", "ativo": True, "instalacao_rge": PAGA},
                      {"numero": "Cond", "ativo": True, "instalacao_rge": COND}]

    def apartamentos(self):
        return self.aptos

    def enviar_situacao(self, dados):
        self.situacoes.append(dados)
        return {"apartamento_numero": "101", "situacao": dados["situacao"]}


@pytest.fixture
def menu(monkeypatch, tmp_path):
    abertas = []

    def abrir(pasta_erros, escondido=False):
        abertas.append(CpflFalsa(pasta_erros, escondido))
        return abertas[-1]

    def proibido(*_args, **_kwargs):
        raise AssertionError("a opção de só conferir não pode baixar nem enviar PDF")

    monkeypatch.setattr(menu_contas, "AgenciaCpfl", abrir)
    monkeypatch.setattr(menu_contas, "Baixador", proibido)
    monkeypatch.setattr(menu_contas, "enviar", proibido)
    monkeypatch.setattr(conferir_contas_cpfl, "PASTA_SCRIPT", tmp_path)  # a planilha do resumo
    return abertas


def com_ucs(monkeypatch, *ucs):
    monkeypatch.setattr(menu_contas, "encontrar_ucs", lambda cpfl, config: [(uc, "", "") for uc in ucs])


def test_confere_todas_e_manda_so_a_situacao(menu, monkeypatch, capsys):
    com_ucs(monkeypatch, PAGA, ABERTA, FALHA)
    site = SiteFalso()
    menu_contas.conferir_todas_luz(None, site, [MES])

    assert [(s["instalacao"], s["situacao"], s["referencia"]) for s in site.situacoes] == [
        (PAGA, "paga", MES), (ABERTA, "aberto", MES)]
    assert site.situacoes[0]["valor"] == "R$ 123,45"  # exato, com os centavos
    assert "1 paga(s), 1 em aberto, 0 em atraso, 0 mínima(s), 1 sem resposta" in capsys.readouterr().out  # a que falhou não some do resumo
    assert menu[0].fechada


def test_sem_nenhuma_leitura_nao_manda_nada(menu, monkeypatch, capsys):
    com_ucs(monkeypatch, FALHA)
    site = SiteFalso()
    with pytest.raises(SystemExit, match="Não consegui ler"):
        menu_contas.conferir_todas_luz(None, site, [MES])
    assert site.situacoes == []
    assert menu[0].fechada
    assert "Não consegui ler" in capsys.readouterr().out


def test_todas_comeca_pelo_condominio(menu, monkeypatch):
    com_ucs(monkeypatch, PAGA, ABERTA)
    menu_contas.conferir_todas_luz(None, SiteFalso(), [MES])
    assert menu[0].escolhidas == [COND, PAGA, ABERTA]


def test_uma_luz_comeca_pelo_condominio_e_confere_a_pedida(menu, monkeypatch):
    com_ucs(monkeypatch, PAGA, COND)
    monkeypatch.setattr(menu_contas, "pedir_mes", lambda: MES)
    monkeypatch.setattr("builtins.input", lambda _texto="": "101")
    site = SiteFalso()
    menu_contas.conferir_uma_luz(None, site)
    assert menu[0].escolhidas == [COND, PAGA]
    assert menu[0].escondido  # o Chrome não aparece na frente
    assert [s["instalacao"] for s in site.situacoes] == [PAGA]  # nunca a do condomínio


def test_condominio_que_nao_abre_avisa_e_segue(capsys):
    cpfl = CpflFalsa(None)
    cpfl.cond_falha = True
    menu_contas.comecar_pelo_condominio(cpfl, SiteFalso())
    assert "sigo com a busca normal" in capsys.readouterr().out


def test_condominio_sem_uc_no_cadastro_avisa_e_segue(capsys):
    cpfl, site = CpflFalsa(None), SiteFalso()
    site.aptos = [{"numero": "Cond", "instalacao_rge": None}]
    menu_contas.comecar_pelo_condominio(cpfl, site)
    assert cpfl.escolhidas == []
    assert "Não achei a UC do condomínio" in capsys.readouterr().out


@pytest.mark.parametrize("opcao, esperado", [
    ("1", "luz_completa"), ("2", "baixar_uma_luz"), ("3", "conferir_uma_luz"), ("4", "conferir_todas_luz"),
    ("5", "agua_do_mes"), ("6", "conferir_uma_agua"), ("7", "abrir_pasta"),
])
def test_cada_numero_do_menu_abre_a_opcao_certa(monkeypatch, tmp_path, opcao, esperado):
    (tmp_path / "config.ini").write_text("", encoding="utf-8")
    monkeypatch.setattr(menu_contas, "PASTA_SCRIPT", tmp_path)
    monkeypatch.setattr(menu_contas, "limpar_tela", lambda: None)
    monkeypatch.setattr(menu_contas, "conectar", lambda config: SiteFalso())
    monkeypatch.setattr(menu_contas, "pedir_mes", lambda: MES)
    chamadas = []
    for nome in ("luz_completa", "baixar_uma_luz", "conferir_uma_luz", "conferir_todas_luz",
                 "agua_do_mes", "conferir_uma_agua", "abrir_pasta"):
        monkeypatch.setattr(menu_contas, nome, lambda *a, _nome=nome, **k: chamadas.append((_nome, k.get("escondido"))) or True)
    respostas = iter([opcao, "0"] if opcao == "7" else [opcao, "", "0"])
    monkeypatch.setattr("builtins.input", lambda _texto="": next(respostas))
    menu_contas.main()
    # as opções da luz de todas trabalham com o Chrome minimizado (as de uma só já nascem assim)
    assert chamadas == [(esperado, True if opcao in ("1", "4") else None)]
