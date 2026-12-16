"""Define ou troca o nome de usuário de alguém já cadastrado.

Uso:  python -m app.definir_usuario
"""
from app import models  # noqa: F401
from app.database import Base, SessionLocal, atualizar_banco, engine
from app.models import Usuario
from app.security import login_valido


def main():
    Base.metadata.create_all(bind=engine)
    atualizar_banco()

    email = input("E-mail da pessoa: ").strip().lower()
    login = input("Novo nome de usuário: ").strip().lower()

    if not login_valido(login):
        print("Usuário inválido. Use de 3 a 30 letras minúsculas sem acento, números, ponto, hífen ou sublinhado.")
        return

    with SessionLocal() as db:
        usuario = db.query(Usuario).filter(Usuario.email == email).first()
        if usuario is None:
            print(f"Nenhum usuário com o e-mail {email}.")
            return

        em_uso = (
            db.query(Usuario)
            .filter(Usuario.login == login, Usuario.id != usuario.id)
            .first()
        )
        if em_uso:
            print(f"O usuário {login} já está em uso.")
            return

        usuario.login = login
        nome = usuario.nome
        db.commit()

    print(f"Pronto! {nome} agora pode entrar com o usuário '{login}'.")


if __name__ == "__main__":
    main()
