"""Menu das contas de luz e água (aberto pelo atalho "ImovelConta - Contas").

Pede a senha do ImovelConta UMA vez, ao abrir, e fica conectado enquanto a janela
estiver aberta. A senha fica só na memória: ao sair (0) ou fechar a janela, ela some.
Se o site encerrar a sessão no meio (por exemplo, o servidor reiniciou), o programa
entra de novo sozinho.

Opções:
  1 - Luz: baixa os PDFs do mês, confere se estão pagos e manda tudo ao ImovelConta,
      com o Chrome aberto uma vez só (um login na RGE). Pode rodar o mesmo mês de novo:
      o que já foi baixado não é baixado outra vez; só confere a situação e envia.
  2 - Água: baixa a conta da CORSAN, lança no ImovelConta e confere se está paga.
  3 - Abre a pasta das contas.
  0 - Sai.
"""

import configparser
import os
import re
import sys
from datetime import date

from baixar_conta_agua import agua_do_mes
from baixar_contas_cpfl import AgenciaCpfl, Baixador, encontrar_ucs
from buscar_contas_luz import PASTA_SCRIPT, conectar, enviar_situacoes, mes_anterior
from conferir_contas_cpfl import conferir_do_mes, resumo_e_planilha, situacoes_para_enviar

CIANO, VERDE, AMARELO, VERMELHO, NORMAL = "\033[96m", "\033[92m", "\033[93m", "\033[91m", "\033[0m"


def limpar_tela() -> None:
    os.system("cls" if os.name == "nt" else "clear")


def pedir_mes() -> str:
    """O mês da conta na RGE ou na CORSAN (o consumo): em dezembro, a de novembro."""
    padrao = mes_anterior(date.today())
    while True:
        mes = input(f"Mês da conta na RGE/CORSAN (AAAA-MM) [Enter = {padrao}]: ").strip()
        if not mes:
            return padrao
        if re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", mes):
            return mes
        print(f"{AMARELO}Use o formato AAAA-MM, por exemplo {padrao}.{NORMAL}")


def luz_completa(config, site, mes: str) -> None:
    """Baixa, confere e envia as contas de luz do mês, com o Chrome aberto uma vez só."""
    baixador = Baixador(config, mes, site)
    cpfl = AgenciaCpfl(PASTA_SCRIPT / "erros")
    try:
        cpfl.esperar_login()
        ucs = [uc for uc, _, _ in encontrar_ucs(cpfl, config)]
        print(f"\n{CIANO}== 1 de 3: baixando as contas de {mes}{NORMAL}")
        baixador.baixar_ucs(cpfl, ucs)
        print(f"\n{CIANO}== 2 de 3: conferindo se estão pagas{NORMAL}")
        resultados = conferir_do_mes(cpfl, mes, ucs)
    finally:
        cpfl.fechar()

    print(f"\n{CIANO}== 3 de 3: mandando ao ImovelConta{NORMAL}")
    baixador.enviar()  # primeiro os PDFs: a situação só entra em conta que já está no sistema
    enviar_situacoes(config, situacoes_para_enviar(mes, resultados), site)

    contagem = resumo_e_planilha(mes, resultados, len(ucs))
    print(f"\n{VERDE}Pronto: {len(ucs)} conta(s) de {mes}: {contagem['paga']} paga(s), "
          f"{contagem['aberto']} em aberto, {contagem['atraso']} em atraso, "
          f"{contagem['minima']} conta(s) mínima(s); {len(baixador.novos)} PDF(s) baixado(s) agora.{NORMAL}")


def abrir_pasta() -> None:
    pasta = PASTA_SCRIPT.parent
    if os.name == "nt":
        os.startfile(pasta)  # abre no Explorador de Arquivos
    else:
        print(f"Pasta das contas: {pasta}")


def main() -> None:
    os.system("")  # liga as cores no terminal do Windows
    arquivo_config = PASTA_SCRIPT / "config.ini"
    if not arquivo_config.exists():
        raise SystemExit("Falta o config.ini. Copie o config.exemplo.ini para config.ini e preencha.")
    config = configparser.ConfigParser(interpolation=None)
    config.read(arquivo_config, encoding="utf-8")

    limpar_tela()
    print(f"{CIANO}ImovelConta - Contas de luz e água{NORMAL}\n")
    site = conectar(config)  # pede a senha uma vez (até 3 tentativas)

    while True:
        limpar_tela()
        print(f"{CIANO}=============================================={NORMAL}")
        print(f"{CIANO}  ImovelConta - Contas de luz e água{NORMAL}")
        print(f"{VERDE}  Conectada ao ImovelConta como {site.usuario}{NORMAL}")
        print(f"{CIANO}=============================================={NORMAL}")
        print()
        print("  1 - Luz: baixar, conferir se está paga e mandar ao ImovelConta")
        print("  2 - Água: baixar a conta, lançar no ImovelConta e conferir se está paga")
        print("  3 - Abrir a pasta das contas")
        print("  0 - Sair")
        print()
        opcao = input("Escolha: ").strip()
        if opcao == "0":
            return
        if opcao == "3":
            abrir_pasta()
            continue
        if opcao not in ("1", "2"):
            print(f"{AMARELO}Opção inválida.{NORMAL}")
            input("Aperte Enter para voltar ao menu")
            continue

        try:
            mes = pedir_mes()
            if opcao == "1":
                luz_completa(config, site, mes)
            elif not agua_do_mes(config, mes, enviar=True, site=site):
                print(f"\n{AMARELO}Não consegui ler a situação da conta de água (veja as mensagens acima).{NORMAL}")
        except KeyboardInterrupt:
            print(f"\n{AMARELO}Cancelado.{NORMAL}")
        except SystemExit as falha:
            print(f"\n{VERMELHO}{falha}{NORMAL}")
        except Exception as falha:
            mensagem = str(falha).splitlines()[0] if str(falha) else type(falha).__name__
            print(f"\n{VERMELHO}Terminou com erro: {mensagem}{NORMAL}")
        print()
        input("Aperte Enter para voltar ao menu")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\nAté logo.")
