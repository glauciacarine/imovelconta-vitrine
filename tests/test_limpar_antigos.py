"""Limpeza das sobras do modelo antigo (tabela moradores e Wi-Fi no apartamento)."""

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.pool import StaticPool

import app.limpar_antigos as limpar


def _banco(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    with engine.begin() as c:
        c.execute(text("CREATE TABLE apartamentos (id INTEGER PRIMARY KEY, numero TEXT, wifi_rede TEXT, wifi_senha TEXT)"))
        c.execute(text("CREATE TABLE redes_wifi (id INTEGER PRIMARY KEY, nome TEXT, senha TEXT)"))
        c.execute(text("CREATE TABLE apartamentos_redes_wifi (apartamento_id INTEGER, rede_id INTEGER)"))
        c.execute(text("CREATE TABLE moradores (id INTEGER PRIMARY KEY, nome TEXT)"))
        c.execute(text("INSERT INTO apartamentos VALUES (1, '101', 'Rede101', 's1'), (2, '102', 'Rede102', 's2'), (3, '103', NULL, NULL)"))
        c.execute(text("INSERT INTO redes_wifi VALUES (1, 'Rede101', 's1')"))
        c.execute(text("INSERT INTO apartamentos_redes_wifi VALUES (1, 1)"))
        c.execute(text("INSERT INTO moradores VALUES (1, 'x'), (2, 'y')"))
    monkeypatch.setattr(limpar, "engine", engine)
    return engine


def test_testar_nao_muda_nada(monkeypatch):
    engine = _banco(monkeypatch)
    limpar.main(testar=True)
    assert "moradores" in inspect(engine).get_table_names()
    assert "wifi_rede" in {c["name"] for c in inspect(engine).get_columns("apartamentos")}


def test_copia_o_wifi_que_falta_e_apaga_as_sobras(monkeypatch):
    engine = _banco(monkeypatch)
    limpar.main(testar=False)
    banco = inspect(engine)
    assert "moradores" not in banco.get_table_names()
    assert not {"wifi_rede", "wifi_senha"} & {c["name"] for c in banco.get_columns("apartamentos")}
    with engine.connect() as c:
        redes = c.execute(text(
            "SELECT a.apartamento_id, r.nome FROM apartamentos_redes_wifi a JOIN redes_wifi r ON r.id = a.rede_id ORDER BY 1"
        )).all()
    assert redes == [(1, "Rede101"), (2, "Rede102")]
    limpar.main(testar=False)  # rodar de novo não quebra
