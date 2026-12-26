"""Menu das contas de luz e água (aberto pelo atalho "ImovelConta - Contas").

Pede a senha do ImovelConta UMA vez, ao abrir, e fica conectado enquanto a janela
estiver aberta. A senha fica só na memória: ao sair (0) ou fechar a janela, ela some.
Se o site encerrar a sessão no meio (por exemplo, o servidor reiniciou), o programa
entra de novo sozinho.

Opções:
  1 - Luz: baixa os PDFs do mês, confere se estão pagos e manda tudo ao ImovelConta,
      com o Chrome aberto uma vez só (um login na RGE). Pode rodar o mesmo mês de novo:
      o que já foi baixado não é baixado outra vez; só confere a situação e envia.
  2 - Luz de um apartamento: confere na RGE se a conta de um mês está paga e atualiza
      a situação no ImovelConta (não baixa nem envia o PDF).
  3 - Água: baixa a conta da CORSAN, deixa aguardando a sua aprovação no ImovelConta e confere se está paga.
  4 - Água: só confere na CORSAN se a conta do mês está paga e atualiza o ImovelConta
      (não baixa nem envia o PDF).
  5 - Abre a pasta das contas.
  0 - Sai.

Em qualquer pergunta depois de escolher a opção (mês, apartamento), digitar 0 volta ao menu.
"""

import configparser
import os
import re
import sys
from datetime import date

from baixar_conta_agua import agua_do_mes, conferir_uma_agua
from baixar_contas_cpfl import AgenciaCpfl, Baixador, encontrar_ucs
from buscar_contas_luz import NOMES_SITUACAO, PASTA_SCRIPT, conectar, enviar_situacoes, mes_anterior
from conferir_contas_cpfl import conferir_do_mes, resumo_e_planilha, situacoes_para_enviar

CIANO, VERDE, AMARELO, VERMELHO, NORMAL = "\033[96m", "\033[92m", "\033[93m", "\033[91m", "\033[0m"


class VoltarAoMenu(Exception):
    """Digitou 0 numa pergunta: volta ao menu sem fazer nada."""


VOLTAR = f"  {CIANO}(digite 0 para voltar ao menu){NORMAL}"


def perguntar(texto: str) -> str:
    resposta = input(texto).strip()
    if resposta == "0":
        raise VoltarAoMenu
    return resposta


def limpar_tela() -> None:
    os.system("cls" if os.name == "nt" else "clear")


def pedir_mes() -> str:
    """O mês da conta na RGE ou na CORSAN (o consumo): em dezembro, a de novembro."""
    padrao = mes_anterior(date.today())
    print(VOLTAR)
    while True:
        mes = perguntar(f"Mês da conta na RGE/CORSAN (AAAA-MM) [Enter = {padrao}]: ")
        if not mes:
            return padrao
        if re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", mes):
            return mes
        print(f"{AMARELO}Use o formato AAAA-MM, por exemplo {padrao}, ou 0 para voltar ao menu.{NORMAL}")


def luz_completa(config, site, mes: str, escondido: bool = False) -> str:
    """Baixa, confere e envia as contas de luz do mês, com o Chrome aberto uma vez só.

    Devolve o resumo ("11 conta(s) de 2026-12: 9 paga(s)..."). escondido: Chrome minimizado.
    """
    baixador = Baixador(config, mes, site)
    cpfl = AgenciaCpfl(PASTA_SCRIPT / "erros", escondido=escondido)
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
    resumo = (f"{len(ucs)} conta(s) de {mes}: {contagem['paga']} paga(s), "
              f"{contagem['aberto']} em aberto, {contagem['atraso']} em atraso, "
              f"{contagem['minima']} conta(s) mínima(s); {len(baixador.novos)} PDF(s) baixado(s) agora.")
    print(f"\n{VERDE}Pronto: {resumo}{NORMAL}")
    return resumo


def so_digitos(texto) -> str:
    return re.sub(r"\D", "", texto or "")


def escolher_apartamento(site) -> tuple[str, list[str]]:
    """Pergunta o apartamento e devolve (número, [UC atual, UC anterior se houver])."""
    aptos = [a for a in site.apartamentos() if a.get("ativo") and so_digitos(a.get("instalacao_rge"))]
    if not aptos:
        raise SystemExit("Nenhum apartamento ativo tem o número da instalação da RGE no cadastro.")
    numeros = {str(a["numero"]).strip().lower(): a for a in aptos}
    print("Apartamentos com conta de luz: " + ", ".join(str(a["numero"]) for a in aptos))
    print(VOLTAR)
    while True:
        escolhido = perguntar("Apartamento: ").lower()
        if escolhido in numeros:
            apto = numeros[escolhido]
            ucs = [so_digitos(apto.get("instalacao_rge"))]
            anterior = so_digitos(apto.get("instalacao_rge_anterior"))
            if anterior and anterior not in ucs:
                ucs.append(anterior)  # mês antigo pode estar na UC anterior
            return str(apto["numero"]), ucs
        print(f"{AMARELO}Digite um dos números da lista acima, ou 0 para voltar ao menu.{NORMAL}")


def conferir_uma_luz(config, site) -> None:
    """Confere na RGE se a conta de luz de um apartamento, num mês, está paga, e atualiza o ImovelConta."""
    numero, ucs_do_apto = escolher_apartamento(site)
    mes = pedir_mes()
    cpfl = AgenciaCpfl(PASTA_SCRIPT / "erros")
    resultados = []
    try:
        cpfl.esperar_login()
        achadas = {uc for uc, _, _ in encontrar_ucs(cpfl, config)}
        candidatas = [uc for uc in ucs_do_apto if uc in achadas] or ucs_do_apto
        for uc in candidatas:  # primeiro a UC atual; se não achar o mês, a anterior
            resultados = conferir_do_mes(cpfl, mes, [uc])
            if resultados:
                break
    finally:
        cpfl.fechar()

    if not resultados:
        print(f"\n{AMARELO}Não achei na RGE a conta de {mes} do apartamento {numero}.{NORMAL}")
        return
    print(f"\n{CIANO}== Atualizando a situação no ImovelConta{NORMAL}")
    enviar_situacoes(config, situacoes_para_enviar(mes, resultados), site)
    situacao = NOMES_SITUACAO.get(resultados[0]["situacao"], resultados[0]["situacao"])
    print(f"\n{VERDE}Pronto: apartamento {numero}, conta de {mes}: {situacao}.{NORMAL}")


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
        print("  2 - Luz de um apartamento: só conferir se está paga e atualizar o ImovelConta")
        print("  3 - Água: baixar a conta, mandar para a sua aprovação no ImovelConta e conferir se está paga")
        print("  4 - Água: só conferir se está paga e atualizar o ImovelConta")
        print("  5 - Abrir a pasta das contas")
        print("  0 - Sair")
        print()
        opcao = input("Escolha: ").strip()
        if opcao == "0":
            return
        if opcao == "5":
            abrir_pasta()
            continue
        if opcao not in ("1", "2", "3", "4"):
            print(f"{AMARELO}Opção inválida.{NORMAL}")
            input("Aperte Enter para voltar ao menu")
            continue

        try:
            if opcao == "2":
                conferir_uma_luz(config, site)
            elif opcao == "1":
                luz_completa(config, site, pedir_mes())
            elif opcao == "4":
                if not conferir_uma_agua(config, pedir_mes(), site=site):
                    print(f"\n{AMARELO}Não consegui ler a situação da conta de água (veja as mensagens acima).{NORMAL}")
            elif not agua_do_mes(config, pedir_mes(), enviar=True, site=site):
                print(f"\n{AMARELO}Não consegui ler a situação da conta de água (veja as mensagens acima).{NORMAL}")
        except VoltarAoMenu:
            continue  # digitou 0 numa pergunta: volta direto ao menu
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
