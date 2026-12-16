"""Ajuste único (v28): a cobrança passa a ter o nome do mês do aluguel.

Antes, a cobrança que vence em 05/12 se chamava "novembro" (o mês da água).
Agora ela se chama "dezembro" (o aluguel de 01 a 31/12), como na planilha de controle.
A água que vai nela continua sendo a conta da CORSAN de novembro.

Uso, na pasta do projeto no servidor, com o ambiente do Python ativado:

    python -m app.ajustar_meses --desde 2026-10 --testar
    python -m app.ajustar_meses --desde 2026-10

--desde: o primeiro mês que foi GERADO NO SISTEMA (com a regra antiga). Essas cobranças
         passam para o mês seguinte (o vencimento não muda: 05/12 continua 05/12).
         As contas mais antigas que isso (as do histórico importado da planilha, que já
         usavam o mês da aba) ficam no mesmo mês; só o vencimento passa para o dia 5 do
         próprio mês.
--testar: mostra o que seria feito e não grava nada. Rode primeiro com ele.

A luz (contas da RGE) não muda: continua com o mês da conta da CPFL.
"""

import argparse
import sys
from collections import Counter

from app.database import SessionLocal
from app.models import Conta
from app.regras import ler_referencia, mes_seguinte, vencimento_do_mes

TIPOS = ("aluguel", "agua", "condominio", "iptu", "internet")


def vencimento_antigo(referencia: str):
    """A regra antiga: dia 5 do mês seguinte."""
    return vencimento_do_mes(mes_seguinte(referencia))


def ajustar(desde: str, testar: bool) -> int:
    db = SessionLocal()
    try:
        contas = db.query(Conta).filter(Conta.tipo.in_(TIPOS)).all()
        if not contas:
            print("Nenhuma cobrança no sistema. Nada a fazer.")
            return 0

        print("Cobranças por mês, como estão hoje:")
        por_mes = Counter(c.referencia for c in contas)
        for referencia in sorted(por_mes):
            vencimentos = sorted({c.vencimento.strftime("%d/%m/%Y") for c in contas
                                  if c.referencia == referencia and c.vencimento and c.tipo != "agua"})
            acao = "passa para " + mes_seguinte(referencia) if referencia >= desde else "fica (só o vencimento)"
            print(f"  {referencia}: {por_mes[referencia]} conta(s), vencimento {', '.join(vencimentos) or '-'} → {acao}")

        mudar = [c for c in contas if c.referencia >= desde]
        ficam = [c for c in contas if c.referencia < desde]

        # Proteção: se as cobranças já vencem no dia 5 do próprio mês, o ajuste já foi feito
        ja_ajustadas = [c for c in mudar if c.tipo != "agua" and c.vencimento == vencimento_do_mes(c.referencia)]
        if ja_ajustadas:
            print("\nParece que o ajuste já foi feito: estas cobranças já vencem no dia 5 do próprio mês:")
            for c in ja_ajustadas[:10]:
                print(f"  {c.tipo} {c.referencia}, vence {c.vencimento:%d/%m/%Y}")
            print("Nada foi gravado.")
            return 1

        # Não pode cair em cima de uma conta que já existe no mês seguinte (e que não vai mudar)
        ocupados = {(c.tipo, c.referencia, c.apartamento_id) for c in ficam}
        conflitos = [c for c in mudar if (c.tipo, mes_seguinte(c.referencia), c.apartamento_id) in ocupados]
        if conflitos:
            print("\nNão dá para ajustar: estas contas cairiam em cima de outras que já existem:")
            for c in conflitos:
                print(f"  {c.tipo} {c.referencia} → {mes_seguinte(c.referencia)}")
            print("Confira o --desde. Nada foi gravado.")
            return 1

        movidas = vencimentos = 0
        # do mês mais novo para o mais antigo, para uma não pisar na outra
        for conta in sorted(mudar, key=lambda c: c.referencia, reverse=True):
            antiga = conta.referencia
            conta.referencia = mes_seguinte(antiga)
            # o vencimento é o mesmo dia; na água com PDF fica o vencimento da CORSAN
            if conta.tipo != "agua" or not conta.arquivo:
                conta.vencimento = vencimento_do_mes(conta.referencia)
            movidas += 1
        for conta in ficam:
            if conta.tipo == "agua" and conta.arquivo:
                continue
            if conta.vencimento is None or conta.vencimento == vencimento_antigo(conta.referencia):
                conta.vencimento = vencimento_do_mes(conta.referencia)
                vencimentos += 1

        if testar:
            db.rollback()
            print(f"\nTESTE: {movidas} conta(s) passariam para o mês seguinte e {vencimentos} conta(s) "
                  "antigas teriam o vencimento ajustado. Nada foi gravado.")
        else:
            db.commit()
            print(f"\nPronto: {movidas} conta(s) passaram para o mês seguinte e {vencimentos} conta(s) "
                  "antigas tiveram o vencimento ajustado.")
        return 0
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Ajuste único: a cobrança passa a ter o nome do mês do aluguel.")
    parser.add_argument("--desde", required=True, help="primeiro mês gerado no sistema, AAAA-MM")
    parser.add_argument("--testar", action="store_true", help="só mostra o que seria feito, sem gravar")
    args = parser.parse_args()
    desde, mensagem = ler_referencia(args.desde)
    if mensagem:
        sys.exit(mensagem)
    sys.exit(ajustar(desde, args.testar))


if __name__ == "__main__":
    main()
