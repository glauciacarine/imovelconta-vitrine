"""Gera sozinho as cobranças do mês seguinte e avisa a administração por e-mail.

Roda pelo cron do servidor no dia 26 de cada mês. No dia 26/12, gera as cobranças
de janeiro, com vencimento no dia 5 (o mesmo que o botão "Gerar cobranças do mês"
faz sem vencimento informado). Rodar de novo não duplica nada: o que já existe é pulado.

Uso:
    .venv/bin/python -m app.gerar_mes_automatico                  # mês seguinte ao de hoje
    .venv/bin/python -m app.gerar_mes_automatico --referencia 2027-01
"""

import argparse
import sys
from datetime import date

from fastapi import HTTPException

from app import models  # noqa: F401  (registra as tabelas)
from app.api import esquemas
from app.api.contas import gerar_cobrancas_do_mes
from app.database import SessionLocal
from app.notificar import avisar as enviar_aviso
from app.regras import mes_seguinte
from app.registro import anotar_erro

NOMES_DOS_MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
                   "agosto", "setembro", "outubro", "novembro", "dezembro"]


def nome_do_mes(referencia: str) -> str:
    ano, mes = referencia.split("-")
    return f"{NOMES_DOS_MESES[int(mes) - 1]}/{ano}"


def gerar(referencia: str, avisar=enviar_aviso) -> bool:
    """Gera as cobranças de `referencia` e manda o aviso. Devolve True se deu certo."""
    db = SessionLocal()
    try:
        resultado = gerar_cobrancas_do_mes(esquemas.GerarMes(referencia=referencia), db)
    except HTTPException as falha:
        db.rollback()
        avisar(f"ImovelConta: não consegui gerar as cobranças de {nome_do_mes(referencia)}. "
               f"Motivo: {falha.detail} Gere pelo site.")
        print(falha.detail, file=sys.stderr)
        return False
    except Exception as falha:
        db.rollback()
        anotar_erro("gerar as cobranças do mês", falha)
        avisar(f"ImovelConta: erro ao gerar as cobranças de {nome_do_mes(referencia)}. "
               "Gere pelo site e veja o log do servidor.")
        print(f"{type(falha).__name__}: {falha}", file=sys.stderr)
        return False
    finally:
        db.close()

    criadas = len(resultado["contas"])
    if criadas:
        texto = (f"ImovelConta: cobranças de {nome_do_mes(referencia)} geradas. "
                 "Confira no site. A água entra quando a conta for lançada.")
    else:
        texto = f"ImovelConta: as cobranças de {nome_do_mes(referencia)} já estavam geradas. Nada mudou."
    avisar(texto)
    print(resultado["mensagem"])
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Gera as cobranças do mês seguinte e avisa por e-mail.")
    parser.add_argument("--referencia", help="Mês das cobranças (AAAA-MM). Padrão: o mês seguinte ao de hoje.")
    args = parser.parse_args()
    referencia = args.referencia or mes_seguinte(date.today().strftime("%Y-%m"))
    sys.exit(0 if gerar(referencia) else 1)


if __name__ == "__main__":
    main()
