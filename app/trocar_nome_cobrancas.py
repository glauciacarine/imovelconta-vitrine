"""Troca o nome do(a) Morador(a) nas cobranças de um apartamento.

Uso, na pasta do projeto no servidor, com o ambiente ativado:

    python -m app.trocar_nome_cobrancas --apto 204 --de "Nome antigo" --para "Nome do cadastro" --testar
    python -m app.trocar_nome_cobrancas --apto 204 --de "Nome antigo" --para "Nome do cadastro"

--de: o nome que está nas cobranças (basta o primeiro nome e um sobrenome; acentos e
maiúsculas não importam). --para: o(a) Morador(a) do cadastro ligado(a) a esse apartamento;
o nome gravado é o do cadastro, escrito como está lá. Só mostra iniciais na tela.
"""

import argparse
import sys

from app.database import SessionLocal
from app.importar_moradora import iniciais
from app.models import Apartamento, Cobranca, Usuario, UsuarioApartamento
from app.regras import mesmo_morador


def trocar(db, apto_numero: str, de: str, para: str) -> tuple[int, str]:
    """Troca (sem commit). Devolve (quantas cobranças, nome do cadastro)."""
    apto = db.query(Apartamento).filter(Apartamento.numero == apto_numero).first()
    if apto is None:
        raise SystemExit(f"O apartamento {apto_numero} não está cadastrado.")
    pessoas = [
        u for u in db.query(Usuario)
        .join(UsuarioApartamento, UsuarioApartamento.usuario_id == Usuario.id)
        .filter(UsuarioApartamento.apartamento_id == apto.id, Usuario.administrador.is_(False)).all()
        if mesmo_morador(u.nome, para)
    ]
    if len(pessoas) != 1:
        raise SystemExit(f"Achei {len(pessoas)} cadastro(s) no apartamento {apto_numero} com o nome {iniciais(para)}; "
                         "confira o nome em Moradores(as).")
    nome = pessoas[0].nome
    cobrancas = [c for c in db.query(Cobranca).filter(Cobranca.apartamento_id == apto.id).all()
                 if c.morador_nome and mesmo_morador(c.morador_nome, de) and not mesmo_morador(nome, c.morador_nome)]
    for c in cobrancas:
        c.morador_nome = nome[:200]
    return len(cobrancas), nome


def main() -> None:
    parser = argparse.ArgumentParser(description="Troca o nome do(a) Morador(a) nas cobranças de um apartamento.")
    parser.add_argument("--apto", required=True)
    parser.add_argument("--de", required=True, help="nome que está nas cobranças")
    parser.add_argument("--para", required=True, help="Morador(a) do cadastro")
    parser.add_argument("--testar", action="store_true", help="só mostra o que faria, não grava nada")
    args = parser.parse_args()
    db = SessionLocal()
    try:
        quantas, nome = trocar(db, args.apto, args.de, args.para)
        print(f"Apto {args.apto}: {quantas} cobrança(s) de {iniciais(args.de)} passam para {iniciais(nome)} (cadastro).")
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
