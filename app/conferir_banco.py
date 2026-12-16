"""Confere o banco: compara as tabelas e colunas que existem com as que o sistema usa.

Só lê, não muda nada. Uso, na pasta do projeto no servidor, com o ambiente ativado:

    python -m app.conferir_banco

Mostra:
- tabelas e colunas que existem no banco, mas o sistema não usa (sobras de versões antigas);
- tabelas e colunas que o sistema usa, mas faltam no banco (o normal é não ter nenhuma);
- quantas linhas têm as tabelas, e o que ainda há nas sobras conhecidas.
Não mostra nenhum dado pessoal: só nomes de tabelas, de colunas e contagens.
"""

from sqlalchemy import inspect, text

import app.models  # noqa: F401  (registra as tabelas)
from app.database import Base, engine

# Sobras conhecidas, que o sistema ainda lê só para uma migração antiga
SOBRAS_CONHECIDAS = {
    ("tabela", "moradores"): "cadastro antigo de moradores (hoje é a tabela usuarios)",
    ("coluna", "apartamentos.wifi_rede"): "Wi-Fi antigo no apartamento (hoje é a aba Wi-Fi)",
    ("coluna", "apartamentos.wifi_senha"): "Wi-Fi antigo no apartamento (hoje é a aba Wi-Fi)",
}


def main() -> None:
    banco = inspect(engine)
    no_banco = set(banco.get_table_names())
    no_sistema = set(Base.metadata.tables)

    print("== Tabelas")
    with engine.connect() as conexao:
        for tabela in sorted(no_banco | no_sistema):
            if tabela not in no_banco:
                print(f"  {tabela}: FALTA no banco")
                continue
            linhas = conexao.execute(text(f'SELECT COUNT(*) FROM "{tabela}"')).scalar()
            marca = "" if tabela in no_sistema else "  ← o sistema não usa"
            sobra = SOBRAS_CONHECIDAS.get(("tabela", tabela))
            print(f"  {tabela}: {linhas} linha(s){marca}{f' ({sobra})' if sobra else ''}")

        print("\n== Colunas")
        problemas = 0
        for tabela in sorted(no_banco & no_sistema):
            colunas_banco = {c["name"] for c in banco.get_columns(tabela)}
            colunas_sistema = set(Base.metadata.tables[tabela].columns.keys())
            for coluna in sorted(colunas_banco - colunas_sistema):
                problemas += 1
                print(f"  {tabela}.{coluna}: existe no banco, o sistema não usa")
            for coluna in sorted(colunas_sistema - colunas_banco):
                problemas += 1
                print(f"  {tabela}.{coluna}: FALTA no banco")
        for (tipo, nome), explicacao in SOBRAS_CONHECIDAS.items():
            if tipo != "coluna":
                continue
            tabela, coluna = nome.split(".")
            if tabela in no_banco and coluna in {c["name"] for c in banco.get_columns(tabela)}:
                preenchidas = conexao.execute(text(
                    f'SELECT COUNT(*) FROM "{tabela}" WHERE "{coluna}" IS NOT NULL AND "{coluna}" != \'\''
                )).scalar()
                problemas += 1
                print(f"  {nome}: sobra ({explicacao}); preenchida em {preenchidas} linha(s)")
        if not problemas:
            print("  Nenhuma diferença.")


if __name__ == "__main__":
    main()
