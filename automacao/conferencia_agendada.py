"""Conferência automática da luz: a opção 4 do menu, sozinha, para os dois últimos meses.

Roda pelo Agendador de Tarefas do Windows (veja agendar-conferencia.ps1), nos dias 14 e 28 às 10:00:
  1. entra no ImovelConta com a senha guardada no cofre do Windows (guardar_senha.py);
  2. vê quais são os dois meses mais recentes com conta de luz já lançada;
  3. confere na RGE se estão pagas e atualiza a situação. Não baixa nem envia nenhum PDF.

Se o computador estava desligado na hora, a tarefa abre quando você entra no Windows. Com
--se-pendente, ela só trabalha se a última data (14 ou 28) ainda não foi conferida: várias datas
perdidas viram uma conferência só. Se der errado (sem internet, login não feito), a data continua
pendente e ela tenta de novo na próxima vez que você entrar no Windows.

Nada aparece na tela: tudo vai para logs/conferencia-AAAA-MM.txt e uma notificação mostra o resumo.
"""

import configparser
import sys
from datetime import datetime

import aviso_windows
import baixar_contas_cpfl
import menu_contas
from buscar_contas_luz import PASTA_SCRIPT
from luz_agendada import ESPERA_LOGIN_RGE_MIN, entrar_no_imovelconta

DIAS, HORA = (14, 28), 10  # os mesmos do agendar-conferencia.ps1
QUANTOS_MESES = 2
TITULO = "ImovelConta - Conferência da luz"


def arquivo_da_ultima():
    return PASTA_SCRIPT / "logs" / "ultima-conferencia.txt"


def ultima_data(agora: datetime) -> datetime:
    """A data mais recente em que a conferência deveria ter rodado (dia 14 ou 28, às 10:00)."""
    ano, mes = agora.year, agora.month
    while True:
        for dia in sorted(DIAS, reverse=True):
            data = datetime(ano, mes, dia, HORA)
            if data <= agora:
                return data
        ano, mes = (ano - 1, 12) if mes == 1 else (ano, mes - 1)


def pendente(agora: datetime) -> bool:
    try:
        ultima = datetime.fromisoformat(arquivo_da_ultima().read_text(encoding="utf-8-sig").strip())
    except (OSError, ValueError):
        return True
    return ultima < ultima_data(agora)


def anotar_feita(agora: datetime) -> None:
    arquivo_da_ultima().parent.mkdir(parents=True, exist_ok=True)
    arquivo_da_ultima().write_text(agora.isoformat(timespec="seconds"), encoding="utf-8")


def ultimos_meses(site) -> list[str]:
    """Os meses mais recentes com conta de luz já lançada no ImovelConta (o mais novo primeiro)."""
    contas = site._pedir("/api/admin/contas", None)
    return sorted({c["referencia"] for c in contas if c.get("tipo") == "energia"}, reverse=True)[:QUANTOS_MESES]


def conferir() -> str:
    config = configparser.ConfigParser(interpolation=None)
    config.read(PASTA_SCRIPT / "config.ini", encoding="utf-8")
    if not config.has_section("imovelconta"):
        raise SystemExit("Falta o config.ini (ou a parte [imovelconta] dele).")
    site = entrar_no_imovelconta(config)
    meses = ultimos_meses(site)
    if not meses:
        raise SystemExit("Nenhuma conta de luz lançada no ImovelConta para conferir.")
    print(f"Meses: {' e '.join(meses)}")
    baixar_contas_cpfl.ESPERA_LOGIN_MIN = ESPERA_LOGIN_RGE_MIN
    return menu_contas.conferir_todas_luz(config, site, meses, escondido=True)


def main(so_se_pendente: bool) -> None:
    inicio = datetime.now()
    if so_se_pendente and not pendente(inicio):
        return
    for nome in ("CIANO", "VERDE", "AMARELO", "VERMELHO", "NORMAL"):
        setattr(menu_contas, nome, "")  # vai para um arquivo: sem os códigos de cor
    print(f"Início: {inicio:%d/%m/%Y %H:%M}")
    problema = None
    try:
        resumo = conferir()
        anotar_feita(inicio)
        aviso_windows.notificar(TITULO, f"Pronto: {resumo}")
    except SystemExit as falha:
        problema = str(falha)
    except Exception as falha:
        problema = "Terminou com erro: " + (str(falha).splitlines()[0] if str(falha) else type(falha).__name__)
    if problema:
        print(f"\n{problema}")
        aviso_windows.notificar(f"{TITULO}: deu problema",
                                problema[:180] + " Veja o registro na pasta automacao-contas\\logs.")
    print(f"Fim: {datetime.now():%d/%m/%Y %H:%M}")


if __name__ == "__main__":
    main("--se-pendente" in sys.argv)
