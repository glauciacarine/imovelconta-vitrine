"""Trocar a senha encerra o acesso em todos os aparelhos, a página técnica e o registro de erros."""

import json
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app import estatisticas, registro
from app.api import esquemas
from app.api.auth import entrar, sair, trocar_senha
from app.api.dependencias import usuario_logado
from app.api.moradores import gerar_senha_provisoria_para
from app.config import BASE_DIR
from app.models import Usuario
from app.security import gerar_hash_senha
from tests.test_troca_de_apartamento import db  # noqa: F401


@pytest.fixture(autouse=True)
def sem_contar_entradas(monkeypatch):
    monkeypatch.setattr("app.api.auth.registrar_entrada", lambda *_a: None)


@pytest.fixture
def ana(db):  # noqa: F811
    pessoa = db.query(Usuario).filter_by(login="ana").one()
    pessoa.senha_hash = gerar_hash_senha("senha-antiga")
    db.commit()
    return pessoa


def aparelho():
    return SimpleNamespace(session={})


def entrar_em(pedido, db, senha):  # noqa: F811
    entrar(esquemas.LoginEntrada(identificador="ana", senha=senha), pedido, db)
    return pedido


def conectado(pedido, db):  # noqa: F811
    try:
        return usuario_logado(pedido, db).login == "ana"
    except HTTPException as falha:
        assert falha.status_code == 401 and pedido.session == {}
        return False


def test_trocar_a_senha_sai_de_todos_os_aparelhos(db, ana):  # noqa: F811
    celular, computador = entrar_em(aparelho(), db, "senha-antiga"), entrar_em(aparelho(), db, "senha-antiga")
    assert conectado(celular, db) and conectado(computador, db)

    trocar_senha(esquemas.TrocaDeSenha(senha_atual="senha-antiga", nova_senha="senha-nova-1"), ana, db)
    assert not conectado(celular, db) and not conectado(computador, db)

    assert conectado(entrar_em(aparelho(), db, "senha-nova-1"), db)
    with pytest.raises(HTTPException, match="senha inválidos"):
        entrar_em(aparelho(), db, "senha-antiga")


def test_troca_recusada_nao_tira_ninguem(db, ana):  # noqa: F811
    celular = entrar_em(aparelho(), db, "senha-antiga")
    with pytest.raises(HTTPException, match="incorreta"):
        trocar_senha(esquemas.TrocaDeSenha(senha_atual="errada", nova_senha="senha-nova-1"), ana, db)
    assert conectado(celular, db)


def test_senha_provisoria_tambem_encerra_os_acessos(db, ana):  # noqa: F811
    celular = entrar_em(aparelho(), db, "senha-antiga")
    admin = db.query(Usuario).filter_by(administrador=True).one()
    provisoria = gerar_senha_provisoria_para(ana.id, admin, db)["senha"]
    assert not conectado(celular, db)
    assert conectado(entrar_em(aparelho(), db, provisoria), db) and ana.trocar_senha


def test_acesso_de_antes_desta_mudanca_pede_novo_login(db, ana):  # noqa: F811
    assert not conectado(SimpleNamespace(session={"usuario_id": ana.id}), db)


def test_o_cookie_nao_leva_a_senha_e_sair_limpa_tudo(db, ana):  # noqa: F811
    celular = entrar_em(aparelho(), db, "senha-antiga")
    guardado = json.dumps(celular.session)
    assert "senha-antiga" not in guardado and ana.senha_hash not in guardado
    sair(celular)
    assert celular.session == {}


# ---------- Registro de erros ----------

def test_registro_diz_onde_foi_sem_a_mensagem(tmp_path, monkeypatch):
    monkeypatch.setattr(registro, "PASTA_LOGS", tmp_path / "logs")
    monkeypatch.setattr(estatisticas, "_sessao", lambda: (_ for _ in ()).throw(ValueError("Ana Souza R$ 900,00")))
    pessoa = SimpleNamespace(id=1, nome="Ana Souza", login="ana", administrador=False)
    estatisticas.registrar_entrada(pessoa, "102")  # o login continua normal
    texto = (tmp_path / "logs" / "erros.log").read_text(encoding="utf-8")
    assert "[contar a entrada] ValueError em estatisticas.py:" in texto
    assert "Ana" not in texto and "900" not in texto


def test_registro_que_nao_grava_nao_atrapalha(tmp_path, monkeypatch):
    (tmp_path / "logs").write_text("um arquivo no lugar da pasta")
    monkeypatch.setattr(registro, "PASTA_LOGS", tmp_path / "logs")
    registro.anotar_erro("teste", ValueError("x"))


# ---------- Página técnica (/docs) ----------

@pytest.mark.parametrize("ambiente, enderecos", [
    ("producao", []), ("desenvolvimento", ["/docs", "/openapi.json", "/redoc"])])
def test_pagina_tecnica_so_no_computador(tmp_path, ambiente, enderecos):
    codigo = ("import json; from app.main import app; print(json.dumps(sorted(p for p in "
              "(getattr(r, 'path', '') for r in app.routes) if p in ('/docs', '/redoc', '/openapi.json'))))")
    saida = subprocess.run([sys.executable, "-c", codigo], cwd=BASE_DIR, capture_output=True, text=True, check=True,
                           env={**os.environ, "AMBIENTE": ambiente, "SECRET_KEY": "chave-so-para-os-testes",
                                "DATABASE_URL": f"sqlite:///{(tmp_path / 'teste.db').as_posix()}"})
    assert json.loads(saida.stdout.splitlines()[-1]) == enderecos
