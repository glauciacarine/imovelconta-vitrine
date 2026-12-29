"""Automação da luz: o nome do PDF salvo na pasta do mês."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "automacao"))

import baixar_contas_cpfl  # noqa: E402
import buscar_contas_luz  # noqa: E402
import renomear_contas_luz  # noqa: E402

MES = "2026-12"
UC_101, UC_COND, UC_FORA = "111111111111", "999999999999", "333333333333"


class SiteFalso:
    def __init__(self):
        self.enviados = []

    def apartamentos(self):
        return [{"numero": "101", "instalacao_rge": UC_101}, {"numero": "Cond", "instalacao_rge": UC_COND}]

    def enviar_luz(self, arquivo, mes):
        self.enviados.append(arquivo.name)
        return {"apartamento_numero": "101"}


class CpflFalsa:
    def __init__(self):
        self.baixadas = []

    def escolher_uc(self, uc):
        self.baixadas.append(uc)

    def baixar_conta_do_mes(self, mes, uc):
        return b"%PDF-falso"


@pytest.fixture
def baixador(monkeypatch, tmp_path):
    for modulo in (baixar_contas_cpfl, buscar_contas_luz, renomear_contas_luz):
        monkeypatch.setattr(modulo, "PASTA_SCRIPT", tmp_path)  # baixados.txt e enviados.txt
    monkeypatch.setattr(baixar_contas_cpfl.time, "sleep", lambda _s: None)
    config = {"geral": {"pasta": str(tmp_path / "contas")}}
    (tmp_path / "contas" / MES).mkdir(parents=True)
    return baixar_contas_cpfl.Baixador(config, MES, SiteFalso())


@pytest.mark.parametrize("uc, nome", [
    (UC_101, f"2026-12 - 101 - UC {UC_101}.pdf"),
    (UC_COND, f"2026-12 - Cnd - UC {UC_COND}.pdf"),
    (UC_FORA, f"2026-12 - UC {UC_FORA}.pdf"),
])
def test_conta_nova_e_salva_e_enviada_com_o_nome_novo(baixador, uc, nome):
    assert baixador.baixar_lista(CpflFalsa(), [uc]) == []
    assert [p.name for p in baixador.pasta_mes.iterdir()] == [nome]
    baixador.enviar()
    assert baixador.site.enviados == [nome]


@pytest.mark.parametrize("uc, antigo", [
    (UC_101, f"UC {UC_101} - 101 - {MES}.pdf"),
    (UC_101, f"UC {UC_101} - {MES}.pdf"),
    (UC_COND, f"UC {UC_COND} - Cond - {MES}.pdf"),
])
def test_nome_antigo_nao_baixa_nem_envia_de_novo(baixador, tmp_path, uc, antigo):
    arquivo = baixador.pasta_mes / antigo
    arquivo.write_bytes(b"%PDF-antigo")
    baixador.ja_baixados.add(f"conta|{uc}|{MES}")
    buscar_contas_luz.anotar(tmp_path / "enviados.txt", str(arquivo))
    cpfl = CpflFalsa()
    baixador.baixar_lista(cpfl, [uc])
    baixador.enviar()
    assert cpfl.baixadas == []
    assert baixador.site.enviados == []
    assert [p.name for p in baixador.pasta_mes.iterdir()] == [antigo]  # nem renomeia


@pytest.fixture
def pasta_com_antigos(baixador, monkeypatch, tmp_path):
    """Duas contas com o nome antigo, já baixadas e enviadas, e o programa de trocar os nomes."""
    pasta = baixador.pasta_mes
    for uc, nome in ((UC_101, f"UC {UC_101} - 101 - {MES}.pdf"), (UC_COND, f"UC {UC_COND} - Cond - {MES}.pdf")):
        (pasta / nome).write_bytes(uc.encode())
        baixador.ja_baixados.add(f"conta|{uc}|{MES}")
        buscar_contas_luz.anotar(tmp_path / "enviados.txt", str(pasta / nome))
    (tmp_path / "config.ini").write_text(f"[geral]\npasta = {tmp_path / 'contas'}\n", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["renomear_contas_luz.py", MES])
    return pasta


def conteudos(pasta):
    return {p.name: p.read_bytes().decode() for p in pasta.iterdir()}


def test_trocar_os_nomes_do_mes_nao_baixa_nem_envia_de_novo(baixador, pasta_com_antigos, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda _texto="": "sim")
    renomear_contas_luz.main()
    assert conteudos(pasta_com_antigos) == {
        f"{MES} - 101 - UC {UC_101}.pdf": UC_101, f"{MES} - Cnd - UC {UC_COND}.pdf": UC_COND}
    cpfl = CpflFalsa()
    baixador.baixar_lista(cpfl, [UC_101, UC_COND])
    baixador.enviar()
    assert cpfl.baixadas == []
    assert baixador.site.enviados == []


@pytest.mark.parametrize("resposta", ["", "n", "0"])
def test_sem_confirmar_nada_muda(pasta_com_antigos, monkeypatch, resposta):
    antes = conteudos(pasta_com_antigos)
    monkeypatch.setattr("builtins.input", lambda _texto="": resposta)
    renomear_contas_luz.main()
    assert conteudos(pasta_com_antigos) == antes


def test_nao_troca_por_cima_nem_mexe_em_outros_arquivos(pasta_com_antigos, monkeypatch):
    (pasta_com_antigos / f"{MES} - 101 - UC {UC_101}.pdf").write_bytes(b"outro")
    (pasta_com_antigos / "Recibo.pdf").write_bytes(b"recibo")
    monkeypatch.setattr("builtins.input", lambda _texto="": "sim")
    renomear_contas_luz.main()
    assert conteudos(pasta_com_antigos) == {
        f"UC {UC_101} - 101 - {MES}.pdf": UC_101, f"{MES} - 101 - UC {UC_101}.pdf": "outro",
        f"{MES} - Cnd - UC {UC_COND}.pdf": UC_COND, "Recibo.pdf": "recibo"}
