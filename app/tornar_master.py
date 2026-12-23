"""Marca (ou desmarca) o usuário master. Só pelo servidor: não existe botão no site para isso.

Uso, na pasta do projeto:
    .venv/bin/python -m app.tornar_master SEU_LOGIN          # vira master
    .venv/bin/python -m app.tornar_master SEU_LOGIN --tirar  # deixa de ser
O master precisa ser Administrador. Ele vê o menu "Acessos e visitas"; os outros
Administradores não veem, nem conseguem editar, desativar ou trocar a senha do master.
"""
import sys

from sqlalchemy import or_

from app import models  # noqa: F401
from app.database import Base, SessionLocal, atualizar_banco, engine
from app.models import Usuario


def main() -> None:
    argumentos = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(argumentos) != 1:
        sys.exit("Use: python -m app.tornar_master SEU_LOGIN_OU_EMAIL [--tirar]")
    identificador = argumentos[0].strip().lower()
    Base.metadata.create_all(bind=engine)
    atualizar_banco()
    with SessionLocal() as db:
        usuario = db.query(Usuario).filter(or_(Usuario.login == identificador, Usuario.email == identificador)).first()
        if usuario is None:
            sys.exit(f"Não encontrei ninguém com o login ou e-mail {identificador!r}.")
        if not usuario.administrador:
            sys.exit("Só um Administrador pode ser master.")
        usuario.master = "--tirar" not in sys.argv
        db.commit()
        print(f"{usuario.nome}: {'agora é master' if usuario.master else 'não é mais master'}.")


if __name__ == "__main__":
    main()
