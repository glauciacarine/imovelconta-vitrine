"""Conferência automática da luz: datas, meses e uma de cada vez na RGE."""

import sys
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "automacao"))

import conferencia_agendada as conferencia  # noqa: E402
from baixar_contas_cpfl import VezNaRge  # noqa: E402


class SiteFalso:
    def __init__(self, *contas):
        self.contas = [{"tipo": tipo, "referencia": referencia} for tipo, referencia in contas]

    def _pedir(self, caminho, corpo):
        assert (caminho, corpo) == ("/api/admin/contas", None)  # só lê
        return self.contas


@pytest.fixture(autouse=True)
def pasta(monkeypatch, tmp_path):
    monkeypatch.setattr(conferencia, "PASTA_SCRIPT", tmp_path)
    monkeypatch.setattr(conferencia.aviso_windows, "notificar", lambda *_a: None)
    for cor in ("CIANO", "VERDE", "AMARELO", "VERMELHO", "NORMAL"):  # main() as apaga: volta no fim
        monkeypatch.setattr(conferencia.menu_contas, cor, getattr(conferencia.menu_contas, cor))
    return tmp_path


@pytest.mark.parametrize("agora, esperada", [
    (datetime(2027, 1, 14, 9, 59), datetime(2026, 12, 28, 10)),
    (datetime(2027, 1, 14, 10, 0), datetime(2027, 1, 14, 10)),
    (datetime(2027, 1, 27, 23, 0), datetime(2027, 1, 14, 10)),
    (datetime(2027, 3, 1, 8, 0), datetime(2027, 2, 28, 10)),
])
def test_ultima_data(agora, esperada):
    assert conferencia.ultima_data(agora) == esperada


def test_datas_perdidas_viram_uma_conferencia_so():
    conferencia.anotar_feita(datetime(2026, 12, 28, 10, 0))
    assert not conferencia.pendente(datetime(2027, 1, 14, 9, 0))
    ligou = datetime(2027, 1, 30, 8, 0)  # desligado no 14 e no 28
    assert conferencia.pendente(ligou)
    conferencia.anotar_feita(ligou)
    assert not conferencia.pendente(datetime(2027, 1, 31, 8, 0))
    assert conferencia.pendente(datetime(2027, 2, 14, 10, 0))


def test_dois_meses_mais_recentes_com_luz_lancada():
    # em 14/01 a conta de janeiro ainda não existe; a água de janeiro não conta
    site = SiteFalso(("agua", "2027-01"), ("energia", "2026-12"), ("energia", "2026-12"),
                     ("energia", "2026-11"), ("energia", "2026-10"))
    assert conferencia.ultimos_meses(site) == ["2026-12", "2026-11"]


def test_se_ja_conferiu_nao_faz_nada(monkeypatch):
    conferencia.anotar_feita(datetime.now())
    monkeypatch.setattr(conferencia, "conferir", lambda: pytest.fail("não era para conferir"))
    conferencia.main(so_se_pendente=True)


def test_so_anota_como_feita_quando_da_certo(monkeypatch):
    def falha():
        raise SystemExit("O login não foi feito a tempo.")

    monkeypatch.setattr(conferencia, "conferir", falha)
    conferencia.main(so_se_pendente=True)
    assert conferencia.pendente(datetime.now())  # tenta de novo na próxima vez

    monkeypatch.setattr(conferencia, "conferir", lambda: "tudo certo")
    conferencia.main(so_se_pendente=True)
    assert not conferencia.pendente(datetime.now())


def test_uma_conferencia_de_cada_vez(tmp_path):
    primeira, segunda = VezNaRge(tmp_path / "logs" / "trava"), VezNaRge(tmp_path / "logs" / "trava")
    primeira.pegar(0)
    with pytest.raises(SystemExit, match="já está sendo usada"):
        segunda.pegar(0)
    primeira.soltar()
    segunda.pegar(0)
    segunda.soltar()
