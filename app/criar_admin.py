from getpass import getpass

from app import models  # noqa: F401
from app.database import Base, SessionLocal, atualizar_banco, engine
from app.models import Usuario
from app.security import gerar_hash_senha, login_valido


def main():
    Base.metadata.create_all(bind=engine)
    atualizar_banco()

    nome = input("Nome: ").strip()
    email = input("E-mail: ").strip().lower()
    login = input("Usuário (opcional, Enter para pular): ").strip().lower() or None

    if login is not None and not login_valido(login):
        print("Usuário inválido. Use de 3 a 30 letras minúsculas sem acento, números, ponto, hífen ou sublinhado.")
        return
    senha = getpass("Senha (não aparece enquanto você digita): ")

    if len(senha) < 8:
        print("A senha precisa ter pelo menos 8 caracteres.")
        return

    if senha != getpass("Repita a senha: "):
        print("As senhas não conferem.")
        return

    with SessionLocal() as db:
        if db.query(Usuario).filter(Usuario.email == email).first():
            print(f"Já existe um usuário com o e-mail {email}.")
            return

        if login is not None and db.query(Usuario).filter(Usuario.login == login).first():
            print(f"O usuário {login} já está em uso.")
            return

        db.add(
            Usuario(
                nome=nome,
                email=email,
                login=login,
                senha_hash=gerar_hash_senha(senha),
                ativo=True,
                administrador=True,
            )
        )
        db.commit()

    print(f"Administrador {nome} criado com sucesso!")


if __name__ == "__main__":
    main()