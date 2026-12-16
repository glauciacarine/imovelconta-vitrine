"""Preenche o vencimento das contas de luz que entraram sem ele (lendo o PDF de novo).

Uso, na pasta do projeto no servidor, com o ambiente ativado:

    python -m app.preencher_vencimento_luz --testar   só mostra o que faria
    python -m app.preencher_vencimento_luz            grava

Só mexe em conta de luz sem vencimento. A conta que já tem vencimento fica como está.
"""

import argparse
import sys

from app.config import PASTA_CONTAS
from app.database import SessionLocal
from app.leitura_pdf import encontrar_vencimento, extrair_texto
from app.models import Conta


def main() -> None:
    parser = argparse.ArgumentParser(description="Preenche o vencimento das contas de luz lendo o PDF.")
    parser.add_argument("--testar", action="store_true", help="só mostra o que faria, não grava nada")
    args = parser.parse_args()

    db = SessionLocal()
    try:
        contas = (db.query(Conta)
                  .filter(Conta.tipo == "energia", Conta.vencimento.is_(None))
                  .order_by(Conta.referencia, Conta.id).all())
        preenchidas, sem_data = 0, []
        for conta in contas:
            arquivo = PASTA_CONTAS / (conta.arquivo or "")
            if not conta.arquivo or not arquivo.is_file():
                sem_data.append(f"{conta.referencia} apto {conta.apartamento.numero if conta.apartamento else '?'}: sem PDF")
                continue
            texto, _ = extrair_texto(arquivo.read_bytes())
            vencimento = encontrar_vencimento(texto or "")
            if vencimento is None:
                sem_data.append(f"{conta.referencia} apto {conta.apartamento.numero if conta.apartamento else '?'}: "
                                "não achei o vencimento no PDF")
                continue
            conta.vencimento = vencimento
            preenchidas += 1
        print(f"Contas de luz sem vencimento: {len(contas)}")
        print(f"Vencimento achado no PDF: {preenchidas}")
        for linha in sem_data:
            print(f"  {linha}")
        if args.testar:
            db.rollback()
            print("TESTE: nada foi gravado.")
        else:
            db.commit()
            print("Pronto: gravado.")
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
