"""Cobranças geradas sozinhas no dia 28 e avisos por e-mail (e WhatsApp opcional)."""

import io

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import gerar_mes_automatico as automatico
from app import notificar
from app.database import Base
from app.models import Apartamento, Conta


@pytest.fixture
def fabrica(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    fabrica = sessionmaker(bind=engine)
    monkeypatch.setattr(automatico, "SessionLocal", fabrica)
    return fabrica


def test_gera_o_mes_avisa_e_nao_duplica(fabrica):
    db = fabrica()
    db.add(Apartamento(numero="101", ativo=True, valor_condominio_centavos=15000))
    db.commit()
    avisos = []

    assert automatico.gerar("2027-01", avisar=avisos.append)
    conta = fabrica().query(Conta).filter_by(tipo="condominio", referencia="2027-01").one()
    assert conta.vencimento.isoformat() == "2027-01-05"  # vence no dia 5 do mês da cobrança
    assert "cobranças de janeiro/2027 geradas" in avisos[-1]

    assert automatico.gerar("2027-01", avisar=avisos.append)  # rodar de novo não duplica
    assert fabrica().query(Conta).filter_by(referencia="2027-01").count() == 1
    assert "já estavam geradas" in avisos[-1]


def test_sem_valores_cadastrados_avisa_o_problema(fabrica):
    avisos = []
    assert not automatico.gerar("2027-01", avisar=avisos.append)
    assert "não consegui gerar" in avisos[-1]


def test_aviso_nao_leva_dados_pessoais(fabrica):
    db = fabrica()
    db.add(Apartamento(numero="101", ativo=True, valor_condominio_centavos=15000))
    db.commit()
    avisos = []
    automatico.gerar("2027-01", avisar=avisos.append)
    assert "101" not in avisos[-1] and "R$" not in avisos[-1]


class _Resposta(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *erro):
        return False


class _SmtpFalso:
    enviados = []

    def __init__(self, servidor, porta, timeout):
        self.servidor, self.porta = servidor, porta

    def __enter__(self):
        return self

    def __exit__(self, *erro):
        return False

    def starttls(self, context):
        pass

    def login(self, usuario, senha):
        if senha != "abcdefghijklmnop":
            raise OSError("senha recusada")

    def send_message(self, mensagem):
        _SmtpFalso.enviados.append(mensagem)


@pytest.fixture
def sem_canais(tmp_path, monkeypatch):
    monkeypatch.setattr(notificar, "PASTA_LOGS", tmp_path)
    for nome in ("AVISO_EMAIL_USUARIO", "AVISO_EMAIL_SENHA_APP", "AVISO_EMAIL_PARA",
                 "CALLMEBOT_TELEFONE", "CALLMEBOT_APIKEY"):
        monkeypatch.delenv(nome, raising=False)
    return tmp_path


def test_email_enviado_e_anotado_no_log(sem_canais, monkeypatch):
    monkeypatch.setenv("AVISO_EMAIL_USUARIO", "adm@exemplo.com")
    monkeypatch.setenv("AVISO_EMAIL_SENHA_APP", "abcd efgh ijkl mnop")  # com espaços, como o Google mostra
    _SmtpFalso.enviados.clear()

    assert notificar.enviar_email("ImovelConta: cobranças de janeiro/2027 geradas. Confira no site.", smtp=_SmtpFalso)
    enviado = _SmtpFalso.enviados[0]
    assert enviado["To"] == "adm@exemplo.com"  # sem AVISO_EMAIL_PARA, vai para o próprio usuário
    assert enviado["Subject"] == "ImovelConta: cobranças de janeiro/2027 geradas"
    log = (sem_canais / "avisos.log").read_text(encoding="utf-8")
    assert "[e-mail enviado]" in log
    assert "abcd" not in log and "adm@exemplo.com" not in log  # o log não guarda senha nem e-mail


def test_senha_errada_anota_a_falha(sem_canais, monkeypatch):
    monkeypatch.setenv("AVISO_EMAIL_USUARIO", "adm@exemplo.com")
    monkeypatch.setenv("AVISO_EMAIL_SENHA_APP", "errada")
    assert notificar.enviar_email("Aviso", smtp=_SmtpFalso) is False
    assert "e-mail falhou: OSError" in (sem_canais / "avisos.log").read_text(encoding="utf-8")


def test_whatsapp_opcional_enviado(sem_canais, monkeypatch):
    monkeypatch.setenv("CALLMEBOT_TELEFONE", "+5551999999999")
    monkeypatch.setenv("CALLMEBOT_APIKEY", "chave-teste")
    pedidos = []

    def abrir(url, timeout):
        pedidos.append(url)
        return _Resposta(b"Message queued. You will receive it in a few seconds.")

    assert notificar.enviar_whatsapp("Teste do ImovelConta", abrir=abrir)
    assert "apikey=chave-teste" in pedidos[0]
    log = (sem_canais / "avisos.log").read_text(encoding="utf-8")
    assert "[WhatsApp enviado]" in log and "chave-teste" not in log


def test_sem_configuracao_so_anota(sem_canais):
    assert not notificar.avisar("Aviso")
    assert "nenhum aviso configurado" in (sem_canais / "avisos.log").read_text(encoding="utf-8")


def test_falha_de_rede_nao_derruba(sem_canais, monkeypatch):
    monkeypatch.setenv("CALLMEBOT_TELEFONE", "+5551999999999")
    monkeypatch.setenv("CALLMEBOT_APIKEY", "chave-teste")

    def abrir(url, timeout):
        raise OSError("sem internet")

    assert notificar.enviar_whatsapp("Aviso", abrir=abrir) is False
    assert "WhatsApp falhou: OSError" in (sem_canais / "avisos.log").read_text(encoding="utf-8")
