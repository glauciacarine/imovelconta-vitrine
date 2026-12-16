"""Limpa as sobras do modelo antigo do banco (uma vez só).

- tabela "moradores": cadastro antigo, substituído pela tabela usuarios;
- colunas apartamentos.wifi_rede e wifi_senha: Wi-Fi antigo, substituído pela aba Wi-Fi.

Antes de apagar o Wi-Fi antigo, confere se cada rede já está na aba Wi-Fi do apartamento;
se não estiver, copia. Não mostra nenhum dado pessoal (só contagens e números de apartamento).

Uso, na pasta do projeto no servidor, com o ambiente ativado:

    python -m app.limpar_antigos --testar   # só mostra o que faria
    python -m app.limpar_antigos            # faz (faça backup do banco antes)

Pode rodar de novo: o que já foi limpo é pulado.
"""

import sys

from sqlalchemy import inspect, text

from app.database import engine


def main(testar: bool) -> None:
    banco = inspect(engine)
    tabelas = set(banco.get_table_names())
    colunas = {c["name"] for c in banco.get_columns("apartamentos")}
    prefixo = "[TESTE] " if testar else ""

    with engine.begin() as conexao:
        # 1. Wi-Fi antigo: garante que está na aba Wi-Fi antes de apagar
        if "wifi_rede" in colunas:
            antigos = conexao.execute(text(
                "SELECT id, numero, wifi_rede, wifi_senha FROM apartamentos "
                "WHERE wifi_rede IS NOT NULL AND TRIM(wifi_rede) != ''"
            )).all()
            print(f"Wi-Fi antigo preenchido em {len(antigos)} apartamento(s).")
            for apartamento_id, numero, nome, senha in antigos:
                ja_tem = conexao.execute(text(
                    "SELECT COUNT(*) FROM apartamentos_redes_wifi ar JOIN redes_wifi r ON r.id = ar.rede_id "
                    "WHERE ar.apartamento_id = :a AND r.nome = :n"
                ), {"a": apartamento_id, "n": nome}).scalar()
                if ja_tem:
                    print(f"  Apto {numero}: a rede já está na aba Wi-Fi.")
                    continue
                print(f"  {prefixo}Apto {numero}: a rede NÃO está na aba Wi-Fi; vai ser copiada para lá.")
                if not testar:
                    rede = conexao.execute(text(
                        "SELECT id FROM redes_wifi WHERE nome = :n AND senha IS :s"
                    ), {"n": nome, "s": senha}).scalar()
                    if rede is None:
                        rede = conexao.execute(text(
                            "INSERT INTO redes_wifi (nome, senha) VALUES (:n, :s)"
                        ), {"n": nome, "s": senha}).lastrowid
                    conexao.execute(text(
                        "INSERT INTO apartamentos_redes_wifi (apartamento_id, rede_id) VALUES (:a, :r)"
                    ), {"a": apartamento_id, "r": rede})
            print(f"{prefixo}Apagar as colunas wifi_rede e wifi_senha.")
            if not testar:
                for coluna in ("wifi_rede", "wifi_senha"):
                    conexao.execute(text(f"ALTER TABLE apartamentos DROP COLUMN {coluna}"))
        else:
            print("Wi-Fi antigo: já foi limpo.")

        # 2. Tabela antiga de moradores
        if "moradores" in tabelas:
            linhas = conexao.execute(text("SELECT COUNT(*) FROM moradores")).scalar()
            print(f"{prefixo}Apagar a tabela antiga 'moradores' ({linhas} linha(s), sem uso no sistema).")
            if not testar:
                conexao.execute(text("DROP TABLE moradores"))
        else:
            print("Tabela antiga 'moradores': já foi apagada.")

    print("Teste: nada foi gravado." if testar else "Pronto. Confira com: python -m app.conferir_banco")


if __name__ == "__main__":
    main(testar="--testar" in sys.argv)
