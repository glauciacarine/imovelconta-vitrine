"""Confere no site da CPFL se as contas de luz do mês estão pagas.

Uso (na pasta deste script, com o ambiente do Python ativado):
    python conferir_contas_cpfl.py                 confere as contas do mês passado
    python conferir_contas_cpfl.py --mes 2026-11   confere as contas de um mês
    python conferir_contas_cpfl.py --enviar        confere e manda a situação ao ImovelConta

Não baixa nenhum PDF. Para cada UC, abre "Débitos e 2ª via de conta" e lê:
- se a conta do mês está em "Minhas contas pagas" (e a data do pagamento), ou
- se está em aberto (e o vencimento; se já venceu, mostra EM ATRASO).

O resultado aparece no terminal e numa planilha "situacao-luz AAAA-MM.csv", nesta pasta.
Com --enviar, o ImovelConta mostra o selo Paga / Em aberto / Em atraso em cada conta
de luz (a conta do mês precisa já estar no sistema).

Usa o mesmo config.ini, o mesmo login do Chrome (pasta perfil-cpfl) e a mesma lista
de UCs do baixar_contas_cpfl.py.
"""

import argparse
import configparser
import csv
import re
import sys
from datetime import date

from baixar_contas_cpfl import AgenciaCpfl, SessaoCaiu, encontrar_ucs, uc_formatada
from buscar_contas_luz import NOMES_SITUACAO, PASTA_SCRIPT, enviar_situacoes, mes_anterior


def data_br(dia: date | None) -> str:
    return dia.strftime("%d/%m/%Y") if dia else ""


def conferir_do_mes(cpfl: AgenciaCpfl, mes: str, ucs: list[str]) -> list[dict]:
    """Lê no site da CPFL a situação da conta do mês de cada UC (o Chrome já está com login)."""
    resultados: list[dict] = []

    def conferir_lista(lista: list[str]) -> list[str]:
        falharam = []
        for uc in lista:
            try:
                try:
                    cpfl.escolher_uc(uc)
                    lido = cpfl.situacao_do_mes(mes, uc)
                except SessaoCaiu:
                    print("\n  ! O site da CPFL desconectou. Entre de novo no Chrome; o script continua desta UC.")
                    cpfl.esperar_login()
                    cpfl.escolher_uc(uc)
                    lido = cpfl.situacao_do_mes(mes, uc)
            except Exception as falha:
                mensagem = str(falha).splitlines()[0] if str(falha) else type(falha).__name__
                print(f"  ✗ UC {uc_formatada(uc)}: {mensagem}{cpfl.salvar_erro(f'conferir UC {uc} - {mes}')}")
                falharam.append(uc)
                continue
            if lido["situacao"] == "paga":
                detalhe = f"paga em {data_br(lido['paga_em'])}" if lido["paga_em"] else "paga"
            else:
                detalhe = f"{NOMES_SITUACAO[lido['situacao']]}, vence {data_br(lido['vencimento'])}"
            valor = f" ({lido['valor']})" if lido["valor"] else ""
            print(f"  {'✓' if lido['situacao'] in ('paga', 'minima') else '!'} UC {uc_formatada(uc)}: {detalhe}{valor}")
            resultados.append({"uc": uc, **lido})
        return falharam

    print(f"\n== Conferindo as contas de {mes}")
    falharam = conferir_lista(ucs)
    if falharam:
        print(f"\n== Tentando de novo {len(falharam)} unidade(s) que falharam")
        cpfl.pagina.wait_for_timeout(3000)
        conferir_lista(falharam)
    return resultados


def resumo_e_planilha(mes: str, resultados: list[dict], total: int) -> dict[str, int]:
    """Mostra o resumo do mês e grava a planilha "situacao-luz AAAA-MM.csv". Devolve a contagem."""
    contagem = {s: sum(1 for r in resultados if r["situacao"] == s) for s in ("paga", "aberto", "atraso", "minima")}
    print(f"\nResumo de {mes}: {contagem['paga']} paga(s), {contagem['aberto']} em aberto, "
          f"{contagem['atraso']} em atraso, {contagem['minima']} conta(s) mínima(s), "
          f"{total - len(resultados)} sem resposta")
    planilha = PASTA_SCRIPT / f"situacao-luz {mes}.csv"
    with planilha.open("w", newline="", encoding="utf-8-sig") as saida:
        escritor = csv.writer(saida, delimiter=";")
        escritor.writerow(["UC", "Mês", "Situação", "Vencimento", "Pago em", "Valor"])
        for r in resultados:
            escritor.writerow([uc_formatada(r["uc"]), mes, NOMES_SITUACAO[r["situacao"]],
                               data_br(r["vencimento"]), data_br(r["paga_em"]), r["valor"] or ""])
    print(f"Planilha: {planilha}")
    return contagem


def situacoes_para_enviar(mes: str, resultados: list[dict]) -> list[dict]:
    return [
        {"tipo": "energia", "referencia": mes, "instalacao": r["uc"], "situacao": r["situacao"],
         "vencimento": r["vencimento"], "paga_em": r["paga_em"], "valor": r["valor"]}
        for r in resultados
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description="Confere no site da CPFL se as contas de luz do mês estão pagas.")
    parser.add_argument("--mes", help="mês de consumo, AAAA-MM (padrão: o mês passado)")
    parser.add_argument("--enviar", action="store_true", help="manda a situação de cada conta ao ImovelConta")
    args = parser.parse_args()

    mes = args.mes or mes_anterior(date.today())
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", mes):
        raise SystemExit("Use o mês no formato AAAA-MM, por exemplo 2026-11.")

    arquivo_config = PASTA_SCRIPT / "config.ini"
    if not arquivo_config.exists():
        raise SystemExit("Falta o config.ini. Copie o config.exemplo.ini para config.ini e preencha.")
    config = configparser.ConfigParser(interpolation=None)
    config.read(arquivo_config, encoding="utf-8")

    cpfl = AgenciaCpfl(PASTA_SCRIPT / "erros")
    try:
        cpfl.esperar_login()
        ucs = [uc for uc, _, _ in encontrar_ucs(cpfl, config)]
        resultados = conferir_do_mes(cpfl, mes, ucs)
    finally:
        cpfl.fechar()

    resumo_e_planilha(mes, resultados, len(ucs))
    if args.enviar:
        enviar_situacoes(config, situacoes_para_enviar(mes, resultados))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\nCancelado.")
