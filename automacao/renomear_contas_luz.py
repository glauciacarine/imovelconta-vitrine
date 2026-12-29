"""Troca o nome dos PDFs da luz de um mês, já salvos na pasta, para o padrão novo.

Uso (na pasta deste script):
    python renomear_contas_luz.py 2026-12

De "UC 123456789012 - 101 - 2026-12.pdf" para "2026-12 - 101 - UC 123456789012.pdf" ("Cnd" no
condomínio). Mostra a lista "de > para" e só troca depois que você digitar sim.

Só muda o nome: não apaga nada, não troca por cima de um arquivo que já existe e não mexe em
arquivos com outro tipo de nome. O registro do que já foi enviado (enviados.txt) acompanha o nome
novo, para a conta não ser enviada de novo ao ImovelConta.
"""

import configparser
import re
import sys
from pathlib import Path

from baixar_contas_cpfl import nome_do_apto
from buscar_contas_luz import PASTA_SCRIPT, anotar, ler_registro


def planejar(pasta: Path, mes: str) -> tuple[list[tuple[Path, Path]], list[Path]]:
    """([(arquivo de hoje, nome novo)], [os que ficam como estão])."""
    trocas, ficam = [], []
    for arquivo in sorted(pasta.glob("*.pdf")):
        achado = re.fullmatch(rf"UC (\d+) - (.+) - {re.escape(mes)}\.pdf", arquivo.name)
        novo = pasta / f"{mes} - {nome_do_apto(achado.group(2))} - UC {achado.group(1)}.pdf" if achado else None
        if novo is None or novo.exists():
            ficam.append(arquivo)
        else:
            trocas.append((arquivo, novo))
    return trocas, ficam


def renomear(trocas: list[tuple[Path, Path]]) -> int:
    """Troca os nomes e devolve quantos trocou."""
    registro = PASTA_SCRIPT / "enviados.txt"
    enviados = ler_registro(registro)
    feitos = 0
    for antigo, novo in trocas:
        if novo.exists():
            print(f"  ! {novo.name} já existe: não mexi em {antigo.name}")
            continue
        try:
            antigo.rename(novo)
        except OSError as falha:
            print(f"  ✗ {antigo.name}: não consegui trocar (o PDF está aberto?): {falha.strerror or falha}")
            continue
        if str(antigo) in enviados:
            anotar(registro, str(novo))  # já enviado com o nome antigo: continua enviado
        feitos += 1
    return feitos


def main() -> None:
    mes = sys.argv[1] if len(sys.argv) == 2 else ""
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", mes):
        raise SystemExit("Diga o mês, por exemplo:  python renomear_contas_luz.py 2026-12")
    config = configparser.ConfigParser(interpolation=None)
    config.read(PASTA_SCRIPT / "config.ini", encoding="utf-8")
    if not config.has_option("geral", "pasta"):
        raise SystemExit("Falta o config.ini (ou a pasta das contas nele).")
    pasta = Path(config["geral"]["pasta"]) / mes
    if not pasta.exists():
        raise SystemExit(f"Não achei a pasta {pasta}")

    trocas, ficam = planejar(pasta, mes)
    print(f"Pasta: {pasta}\n")
    for antigo, novo in trocas:
        print(f"  {antigo.name}\n    > {novo.name}")
    if ficam:
        print("\nFicam como estão:")
        for arquivo in ficam:
            print(f"  {arquivo.name}")
    if not trocas:
        print("\nNenhum PDF para trocar o nome.")
        return
    if input(f"\nTrocar o nome de {len(trocas)} PDF(s)? Digite sim para trocar: ").strip().lower() != "sim":
        print("Nada foi trocado.")
        return
    print(f"\nPronto: {renomear(trocas)} de {len(trocas)} PDF(s) com o nome novo.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\nCancelado.")
