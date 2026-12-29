"""Menu das contas de luz e água (aberto pelo atalho "ImovelConta - Contas").

Pede a senha do ImovelConta UMA vez, ao abrir, e fica conectado enquanto a janela
estiver aberta. A senha fica só na memória: ao sair (0) ou fechar a janela, ela some.
Se o site encerrar a sessão no meio (por exemplo, o servidor reiniciou), o programa
entra de novo sozinho.

Opções:
  1 - Luz, todas: baixa os PDFs do mês, confere se estão pagos e manda tudo ao ImovelConta,
      com o Chrome aberto uma vez só (um login na RGE). Pode rodar o mesmo mês de novo:
      o que já foi baixado não é baixado outra vez; só confere a situação e envia.
  2 - Luz de um apartamento: baixa a conta de um mês, confere se está paga e manda ao ImovelConta.
  3 - Luz de um apartamento: só confere na RGE se a conta de um mês está paga e atualiza
      a situação no ImovelConta (não baixa nem envia o PDF).
  4 - Luz, todas: só confere na RGE se as contas de um mês estão pagas e atualiza a
      situação de cada uma no ImovelConta (não baixa nem envia nenhum PDF).
  5 - Água: baixa a conta da CORSAN, deixa aguardando a sua aprovação no ImovelConta e confere se está paga.
  6 - Água: só confere na CORSAN se a conta do mês está paga e atualiza o ImovelConta
      (não baixa nem envia o PDF).
  7 - Abre a pasta das contas.
  0 - Sai.

Nas opções da luz, o Chrome trabalha minimizado e só aparece se a RGE pedir login. O programa abre primeiro na RGE a unidade do condomínio (a "Cond" do cadastro)
e só depois procura as outras.

Em qualquer pergunta depois de escolher a opção (mês, apartamento), digitar 0 volta ao menu.
"""

import configparser
import os
import re
import sys
from datetime import date

from baixar_conta_agua import agua_do_mes, conferir_uma_agua
import baixar_contas_cpfl
from baixar_contas_cpfl import AgenciaCpfl, Baixador, encontrar_ucs
from buscar_contas_luz import NOMES_SITUACAO, PASTA_SCRIPT, conectar, enviar, enviar_situacoes, mes_anterior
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


def comecar_pelo_condominio(cpfl, site) -> None:
    """Abre na RGE a unidade do condomínio, antes de procurar as outras (sem sair do login).

    O site abre sozinho na última unidade usada e a esconde da lista. Começando pelo condomínio,
    as dos apartamentos ficam na lista. A UC vem do cadastro de Apartamentos do ImovelConta (o "Cond").
    Se não der, avisa e segue: a busca de cada unidade continua funcionando sem isso.
    """
    try:
        cond = next((a for a in site.apartamentos()
                     if str(a.get("numero") or "").strip().lower().startswith("cond")
                     and so_digitos(a.get("instalacao_rge"))), None)
        if cond is None:
            print(f"{AMARELO}Não achei a UC do condomínio no cadastro de Apartamentos: sigo sem começar por ela.{NORMAL}")
            return
        uc = so_digitos(cond["instalacao_rge"])
        cpfl.uc_inicial = uc
        print("\nAbrindo primeiro a unidade do condomínio na RGE...")
        cpfl.escolher_uc(uc)
    except Exception as falha:
        mensagem = str(falha).splitlines()[0] if str(falha) else type(falha).__name__
        print(f"{AMARELO}Não consegui começar pela unidade do condomínio ({mensagem}): sigo com a busca normal.{NORMAL}")


def luz_completa(config, site, mes: str, escondido: bool = False) -> str:
    """Baixa, confere e envia as contas de luz do mês, com o Chrome aberto uma vez só.

    Devolve o resumo ("11 conta(s) de 2026-12: 9 paga(s)..."). escondido: Chrome minimizado.
    """
    baixador = Baixador(config, mes, site)
    cpfl = AgenciaCpfl(PASTA_SCRIPT / "erros", escondido=escondido)
    try:
        cpfl.esperar_login()
        ucs = [uc for uc, _, _ in encontrar_ucs(cpfl, config)]
        comecar_pelo_condominio(cpfl, site)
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


def conferir_todas_luz(config, site, meses: list[str], escondido: bool = False) -> str:
    """Confere na RGE se as contas de luz dos meses estão pagas, de todas as unidades da opção 1,
    e atualiza a situação no ImovelConta. Não baixa nem envia nenhum PDF. Devolve o resumo."""
    resumos, lidas = [], 0
    cpfl = AgenciaCpfl(PASTA_SCRIPT / "erros", escondido=escondido)
    try:
        cpfl.esperar_login()
        ucs = [uc for uc, _, _ in encontrar_ucs(cpfl, config)]
        comecar_pelo_condominio(cpfl, site)
        for mes in meses:  # manda cada mês assim que termina: se o seguinte falhar, este já foi
            resultados = conferir_do_mes(cpfl, mes, ucs)
            if not resultados:
                print(f"\n{AMARELO}Não consegui ler na RGE nenhuma conta de {mes} (veja as mensagens acima).{NORMAL}")
                resumos.append(f"{mes}: nenhuma conta lida")
                continue
            lidas += len(resultados)
            print(f"\n{CIANO}== Atualizando a situação de {mes} no ImovelConta{NORMAL}")
            enviar_situacoes(config, situacoes_para_enviar(mes, resultados), site)
            contagem = resumo_e_planilha(mes, resultados, len(ucs))
            resumos.append(f"{mes}: {contagem['paga']} paga(s), {contagem['aberto']} em aberto, "
                           f"{contagem['atraso']} em atraso, {contagem['minima']} mínima(s), "
                           f"{len(ucs) - len(resultados)} sem resposta")
    finally:
        cpfl.fechar()

    if not lidas:
        raise SystemExit("Não consegui ler nenhuma conta na RGE (veja as mensagens acima).")
    resumo = "; ".join(resumos) + "."
    print(f"\n{VERDE}Conferência terminada. {resumo} Nenhum PDF foi baixado.{NORMAL}")
    return resumo


def so_digitos(texto) -> str:
    return re.sub(r"\D", "", texto or "")


def escolher_apartamento(site, inativos: bool = False) -> tuple[str, list[str]]:
    """Pergunta o apartamento e devolve (número, [UC atual, UC anterior se houver]).

    inativos=True: lista também os apartamentos inativos (vazio também recebe conta de luz)."""
    aptos = [a for a in site.apartamentos()
             if (inativos or a.get("ativo")) and so_digitos(a.get("instalacao_rge"))]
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


def baixar_uma_luz(config, site) -> None:
    """Baixa a conta de luz de UM apartamento num mês, confere se está paga e manda ao ImovelConta."""
    numero, ucs_do_apto = escolher_apartamento(site, inativos=True)
    mes = pedir_mes()
    baixador = Baixador(config, mes, site)
    cpfl = AgenciaCpfl(PASTA_SCRIPT / "erros", escondido=True)
    resultados, baixada = [], None
    try:
        cpfl.esperar_login()
        achadas = {uc for uc, _, _ in encontrar_ucs(cpfl, config)}
        comecar_pelo_condominio(cpfl, site)
        candidatas = [uc for uc in ucs_do_apto if uc in achadas] or ucs_do_apto
        for uc in candidatas:  # primeiro a UC atual; se não achar o mês, a anterior
            print(f"\n{CIANO}== Baixando a conta de {mes} do apartamento {numero}{NORMAL}")
            if not baixador.baixar_lista(cpfl, [uc]):  # nada falhou
                baixada = uc
                print(f"\n{CIANO}== Conferindo se está paga{NORMAL}")
                resultados = conferir_do_mes(cpfl, mes, [uc])
                break
    finally:
        cpfl.fechar()

    if not baixada:
        print(f"\n{AMARELO}Não consegui baixar na RGE a conta de {mes} do apartamento {numero} (veja as mensagens acima).{NORMAL}")
        return
    print(f"\n{CIANO}== Mandando ao ImovelConta{NORMAL}")
    arquivo = baixador.arquivo_da_uc(baixada)
    enviar(config, [(arquivo, mes)], site)
    if resultados:
        enviar_situacoes(config, situacoes_para_enviar(mes, resultados), site)
    print(f"\n{VERDE}Pronto: conta de luz de {mes} do apartamento {numero} ({arquivo.name}).{NORMAL}")


def conferir_uma_luz(config, site) -> None:
    """Confere na RGE se a conta de luz de um apartamento, num mês, está paga, e atualiza o ImovelConta."""
    numero, ucs_do_apto = escolher_apartamento(site)
    mes = pedir_mes()
    cpfl = AgenciaCpfl(PASTA_SCRIPT / "erros", escondido=True)
    resultados = []
    try:
        cpfl.esperar_login()
        achadas = {uc for uc, _, _ in encontrar_ucs(cpfl, config)}
        comecar_pelo_condominio(cpfl, site)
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

    baixar_contas_cpfl.ESPERA_EM_USO_MIN = 0  # se a luz automática estiver rodando, avisa e volta ao menu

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
        print("  LUZ (o Chrome trabalha minimizado; só aparece se a RGE pedir login)")
        print("  1 - Luz, todas: baixar, conferir se estão pagas e mandar ao ImovelConta")
        print("  2 - Luz de um apartamento: baixar, conferir se está paga e mandar ao ImovelConta")
        print("  3 - Luz de um apartamento: só conferir se está paga e atualizar o ImovelConta")
        print("  4 - Luz, todas: só conferir se estão pagas e atualizar o ImovelConta")
        print()
        print("  ÁGUA")
        print("  5 - Água: baixar a conta, mandar para a sua aprovação no ImovelConta e conferir se está paga")
        print("  6 - Água: só conferir se está paga e atualizar o ImovelConta")
        print()
        print("  7 - Abrir a pasta das contas")
        print("  0 - Sair")
        print()
        opcao = input("Escolha: ").strip()
        if opcao == "0":
            return
        if opcao == "7":
            abrir_pasta()
            continue
        if opcao not in ("1", "2", "3", "4", "5", "6"):
            print(f"{AMARELO}Opção inválida.{NORMAL}")
            input("Aperte Enter para voltar ao menu")
            continue

        try:
            if opcao == "1":
                luz_completa(config, site, pedir_mes(), escondido=True)
            elif opcao == "2":
                baixar_uma_luz(config, site)
            elif opcao == "3":
                conferir_uma_luz(config, site)
            elif opcao == "4":
                conferir_todas_luz(config, site, [pedir_mes()], escondido=True)
            elif opcao == "6":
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
