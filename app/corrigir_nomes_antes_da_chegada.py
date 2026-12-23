"""Tira o nome de um(a) morador(a) das cobranças de meses ANTES da chegada dele(a).

Antes desta correção, a cobrança de um mês levava o nome de quem estava ligado ao
apartamento no dia em que ela foi gerada, mesmo que a pessoa só chegasse depois
(ex.: as cobranças de dezembro com o nome de quem chega em janeiro).

Para cada pessoa com data de chegada, nas cobranças do(s) apartamento(s) dela de meses
anteriores ao da chegada, o nome dela sai. Os outros nomes, valores e pagamentos não mudam.

Uso no servidor:
    .venv/bin/python -m app.corrigir_nomes_antes_da_chegada            # só mostra
    .venv/bin/python -m app.corrigir_nomes_antes_da_chegada --gravar   # corrige
"""

import argparse
import re

from app import models  # noqa: F401  (registra as tabelas)
from app.database import SessionLocal
from app.models import Apartamento, Cobranca, Conta, Usuario, UsuarioApartamento
from app.regras import mesmo_morador


def sem_o_nome(morador_nome: str | None, nome: str) -> str | None:
    """'Ana Souza e Bia Lima' sem a Bia → 'Ana Souza'. Ninguém sobrando → None."""
    if not morador_nome:
        return morador_nome
    partes = [p.strip() for p in re.split(r"\s+e\s+", morador_nome) if p.strip()]
    ficam = [p for p in partes if not mesmo_morador(nome, p)]
    return " e ".join(ficam)[:200] or None


def corrigir(db, gravar: bool = False) -> list[tuple[str, int]]:
    """Devolve [(apartamento, quantidade de cobranças corrigidas)]."""
    resultado: dict[str, int] = {}
    pessoas = db.query(Usuario).filter(Usuario.administrador.is_(False), Usuario.data_chegada.is_not(None)).all()
    for pessoa in pessoas:
        chegada = pessoa.data_chegada.strftime("%Y-%m")
        aptos = [ua.apartamento_id for ua in db.query(UsuarioApartamento).filter_by(usuario_id=pessoa.id)]
        if not aptos:
            continue
        cobrancas = (db.query(Cobranca).join(Conta, Conta.id == Cobranca.conta_id)
                     .filter(Cobranca.apartamento_id.in_(aptos), Conta.referencia < chegada).all())
        for cobranca in cobrancas:
            if not mesmo_morador(pessoa.nome, cobranca.morador_nome):
                continue
            numero = db.get(Apartamento, cobranca.apartamento_id).numero
            resultado[numero] = resultado.get(numero, 0) + 1
            if gravar:
                cobranca.morador_nome = sem_o_nome(cobranca.morador_nome, pessoa.nome)
    if gravar:
        db.commit()
    return sorted(resultado.items())


def main() -> None:
    parser = argparse.ArgumentParser(description="Tira o nome das cobranças de antes da chegada.")
    parser.add_argument("--gravar", action="store_true", help="Corrige de verdade (sem isso, só mostra).")
    args = parser.parse_args()
    db = SessionLocal()
    try:
        achados = corrigir(db, gravar=args.gravar)
        if not achados:
            print("Nenhuma cobrança com nome de quem ainda não tinha chegado. Nada a corrigir.")
            return
        for numero, quantidade in achados:
            print(f"  Apto {numero}: {quantidade} cobrança(s) de antes da chegada com o nome do(a) morador(a)")
        print("\nCorrigido." if args.gravar else "\nNada foi alterado. Para corrigir, rode de novo com --gravar.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
