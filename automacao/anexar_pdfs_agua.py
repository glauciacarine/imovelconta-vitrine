"""Manda ao ImovelConta os PDFs de água da pasta que ainda não estão no site.

Para as contas de água que já estão lançadas no ImovelConta sem o PDF (por exemplo, as que
vieram da planilha): o PDF é anexado à conta, sem mexer em valores nem em cobranças.
Não abre o Chrome: usa os PDFs que já estão na pasta da CORSAN ("Agua - AAAA-MM.pdf").

Uso (na pasta deste script, com o ambiente do Python ativado):
    python anexar_pdfs_agua.py

A fatura de um mês (consumo de novembro, "Agua - 2026-11.pdf") entra na cobrança do mês
seguinte (dezembro). Conta que ainda não foi lançada é pulada: lance pelo atalho (opção 2).
"""

import configparser
import re
import sys
from pathlib import Path

from baixar_conta_agua import mes_por_extenso, mes_seguinte
from buscar_contas_luz import PASTA_SCRIPT, conectar


def main() -> None:
    arquivo_config = PASTA_SCRIPT / "config.ini"
    if not arquivo_config.exists():
        raise SystemExit("Falta o config.ini. Copie o config.exemplo.ini para config.ini e preencha.")
    config = configparser.ConfigParser(interpolation=None)
    config.read(arquivo_config, encoding="utf-8")
    pasta_luz = Path(config.get("geral", "pasta", fallback=str(PASTA_SCRIPT / "contas")))
    pasta = Path(config.get("corsan", "pasta", fallback=str(pasta_luz.parent / "contasCORSAN")))

    pdfs = []
    for arquivo in sorted(pasta.glob("*.pdf")):
        achado = re.fullmatch(r"(?i)agua - (\d{4}-\d{2})\.pdf", arquivo.name)
        if achado:
            pdfs.append((arquivo, achado.group(1)))
    if not pdfs:
        raise SystemExit(f'Não achei PDFs "Agua - AAAA-MM.pdf" em {pasta}.')
    print(f"{len(pdfs)} PDF(s) de água em {pasta}")

    site = conectar(config)
    anexados = ja_tinham = nao_lancadas = erros = 0
    print("\n== Conferindo cada conta no ImovelConta")
    for arquivo, fatura in pdfs:
        cobranca = mes_seguinte(fatura)
        rotulo = f"{arquivo.name} (cobrança de {mes_por_extenso(cobranca)})"
        try:
            site.anexar_pdf_agua(arquivo, cobranca)
            print(f"  ✓ {rotulo}: PDF anexado")
            anexados += 1
        except RuntimeError as falha:
            if "já tem o PDF" in str(falha):
                print(f"  · {rotulo}: já tinha o PDF")
                ja_tinham += 1
            elif "ainda não foi lançada" in str(falha):
                print(f"  ! {rotulo}: a conta ainda não foi lançada (use a opção 2 do atalho)")
                nao_lancadas += 1
            else:
                print(f"  ✗ {rotulo}: {falha}")
                erros += 1
    print(f"\nPronto: {anexados} anexado(s), {ja_tinham} já tinha(m) o PDF, "
          f"{nao_lancadas} não lançada(s), {erros} com erro.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\nCancelado.")
