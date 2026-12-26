"""Luz do mês, sozinha: o que a opção 1 do menu faz, sem perguntar nada.

Roda pelo Agendador de Tarefas do Windows (veja agendar-luz.ps1), todo dia 26 às 13:30:
  1. entra no ImovelConta com a senha guardada no cofre do Windows (guardar_senha.py);
  2. abre o Chrome na RGE. Se a RGE pedir login ou "não sou um robô", espera você por até 2 horas;
  3. baixa as contas de luz DO PRÓPRIO MÊS (no dia 26/12, as de 2026-12), confere se estão
     pagas e manda tudo ao ImovelConta. O que já foi baixado não é baixado de novo.

Com --escondido (o jeito do agendamento), nada aparece na tela: o Chrome fica minimizado,
tudo vai para o registro logs/luz-AAAA-MM.txt e, no fim, uma notificação do Windows mostra o
resumo. Se a RGE pedir login, o Chrome aparece e uma notificação te avisa.

Também dá para rodar à mão:  python luz_agendada.py            (mês de hoje, com janela)
                             python luz_agendada.py 2026-12    (um mês escolhido)
"""

import configparser
import re
import sys
from datetime import date

import aviso_windows
import baixar_contas_cpfl
import cofre
import menu_contas
from buscar_contas_luz import PASTA_SCRIPT, ImovelConta
from menu_contas import AMARELO, CIANO, NORMAL, VERDE, VERMELHO, luz_completa

ESPERA_LOGIN_RGE_MIN = 120  # 2 horas para você fazer o login na RGE, se ela pedir


def entrar_no_imovelconta(config) -> ImovelConta:
    guardado = cofre.ler()
    if not guardado:
        raise SystemExit("A senha do ImovelConta não está no cofre do Windows. "
                         "Na pasta automacao-contas, clique com o botão direito em guardar-senha.ps1 > Executar com o PowerShell.")
    usuario, senha = guardado
    secao = config["imovelconta"]
    site = ImovelConta(secao.get("site", "http://localhost:8000"))
    try:
        site.entrar(secao.get("usuario") or usuario, senha)
    except RuntimeError as falha:
        raise SystemExit(f"Não consegui entrar no ImovelConta com a senha guardada: {falha}. "
                         "Se você trocou a senha, rode de novo o guardar-senha.ps1.") from None
    except OSError as falha:
        raise SystemExit(f"Não consegui falar com o ImovelConta ({falha}). Confira a internet.") from None
    return site


def main(escondido: bool) -> str:
    argumentos = [a for a in sys.argv[1:] if not a.startswith("--")]
    mes = argumentos[0] if argumentos else date.today().strftime("%Y-%m")
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", mes):
        raise SystemExit("Use o mês no formato AAAA-MM, por exemplo 2026-12.")
    config = configparser.ConfigParser(interpolation=None)
    config.read(PASTA_SCRIPT / "config.ini", encoding="utf-8")
    if not config.has_section("imovelconta"):
        raise SystemExit("Falta o config.ini (ou a parte [imovelconta] dele).")

    print(f"{CIANO}ImovelConta - Luz do mês (automático): contas de {mes}{NORMAL}\n")
    site = entrar_no_imovelconta(config)
    print(f"{VERDE}Conectada ao ImovelConta como {site.usuario}{NORMAL}")
    baixar_contas_cpfl.ESPERA_LOGIN_MIN = ESPERA_LOGIN_RGE_MIN
    return luz_completa(config, site, mes, escondido=escondido)


if __name__ == "__main__":
    import os
    from datetime import datetime
    escondido = "--escondido" in sys.argv
    if escondido:  # vai para um arquivo: sem os códigos de cor
        for nome in ("CIANO", "VERDE", "AMARELO", "VERMELHO", "NORMAL"):
            setattr(menu_contas, nome, "")
        AMARELO = VERMELHO = NORMAL = CIANO = VERDE = ""
        print(f"Início: {datetime.now():%d/%m/%Y %H:%M}")
    else:
        os.system("")  # cores no terminal do Windows
    problema = None
    try:
        resumo = main(escondido)
        if escondido:
            aviso_windows.notificar("ImovelConta - Luz do mês", f"Pronto: {resumo}")
    except KeyboardInterrupt:
        print(f"\n{AMARELO}Cancelado.{NORMAL}")
    except SystemExit as falha:
        if falha.code not in (None, 0):
            problema = str(falha)
    except Exception as falha:
        problema = "Terminou com erro: " + (str(falha).splitlines()[0] if str(falha) else type(falha).__name__)
    if problema:
        print(f"\n{VERMELHO}{problema}{NORMAL}")
        if escondido:
            aviso_windows.notificar("ImovelConta - Luz do mês: deu problema",
                                    problema[:180] + " Veja o registro na pasta automacao-contas\\logs.")
    if escondido:
        print(f"Fim: {datetime.now():%d/%m/%Y %H:%M}")
