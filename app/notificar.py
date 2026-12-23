"""Avisos para a administração: por e-mail (e, se configurado, também por WhatsApp).

Configuração no .env do servidor (nunca no GitHub):

    # E-mail (Gmail com senha de app: myaccount.google.com/apppasswords)
    AVISO_EMAIL_USUARIO=seu-email@gmail.com
    AVISO_EMAIL_SENHA_APP=a-senha-de-app-de-16-letras
    AVISO_EMAIL_PARA=seu-email@gmail.com          # opcional: padrão = o próprio usuário
    AVISO_EMAIL_SERVIDOR=smtp.gmail.com           # opcional
    AVISO_EMAIL_PORTA=587                         # opcional

    # WhatsApp pelo CallMeBot (opcional; deixe vazio para não usar)
    CALLMEBOT_TELEFONE=
    CALLMEBOT_APIKEY=

Cuidados: escreva só o necessário, sem nomes, valores, CPF ou número de instalação.
Todo aviso também é anotado em logs/avisos.log (sem senhas), mesmo quando o envio falha.

Teste no servidor:  .venv/bin/python -m app.notificar "Teste do ImovelConta"
"""

import os
import smtplib
import ssl
import sys
import urllib.parse
import urllib.request
from datetime import datetime
from email.message import EmailMessage

from app.config import BASE_DIR

URL_CALLMEBOT = "https://api.callmebot.com/whatsapp.php"
PASTA_LOGS = BASE_DIR / "logs"


def anotar(texto: str, situacao: str) -> None:
    """Anota o aviso no log (sem e-mail, telefone, senha nem chave)."""
    PASTA_LOGS.mkdir(exist_ok=True)
    quando = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with (PASTA_LOGS / "avisos.log").open("a", encoding="utf-8") as log:
        log.write(f"{quando} [{situacao}] {texto}\n")


def enviar_email(texto: str, smtp=smtplib.SMTP) -> bool | None:
    """Manda o aviso por e-mail. None = e-mail não configurado; True/False = enviou ou falhou."""
    usuario = os.getenv("AVISO_EMAIL_USUARIO", "").strip()
    senha = os.getenv("AVISO_EMAIL_SENHA_APP", "").replace(" ", "").strip()
    if not usuario or not senha:
        return None
    para = os.getenv("AVISO_EMAIL_PARA", "").strip() or usuario
    servidor = os.getenv("AVISO_EMAIL_SERVIDOR", "smtp.gmail.com").strip()
    porta = int(os.getenv("AVISO_EMAIL_PORTA", "587"))

    mensagem = EmailMessage()
    mensagem["Subject"] = texto.split(". ")[0][:120]  # a primeira frase vira o assunto
    mensagem["From"] = usuario
    mensagem["To"] = para
    mensagem.set_content(texto + "\n\nAviso automático do servidor do ImovelConta.")
    try:
        with smtp(servidor, porta, timeout=60) as conexao:
            conexao.starttls(context=ssl.create_default_context())
            conexao.login(usuario, senha)
            conexao.send_message(mensagem)
    except Exception as falha:  # senha errada, sem internet...
        anotar(texto, f"e-mail falhou: {type(falha).__name__}")
        return False
    anotar(texto, "e-mail enviado")
    return True


def enviar_whatsapp(texto: str, abrir=urllib.request.urlopen) -> bool | None:
    """Manda o aviso pelo CallMeBot. None = WhatsApp não configurado."""
    telefone = os.getenv("CALLMEBOT_TELEFONE", "").strip()
    chave = os.getenv("CALLMEBOT_APIKEY", "").strip()
    if not telefone or not chave:
        return None
    parametros = urllib.parse.urlencode({"phone": telefone, "text": texto, "apikey": chave})
    try:
        with abrir(f"{URL_CALLMEBOT}?{parametros}", timeout=60) as resposta:
            corpo = resposta.read().decode("utf-8", "replace").lower()
            aceito = resposta.status == 200 and ("queued" in corpo or "sent" in corpo)
    except Exception as falha:
        anotar(texto, f"WhatsApp falhou: {type(falha).__name__}")
        return False
    anotar(texto, "WhatsApp enviado" if aceito else "WhatsApp recusado")
    return aceito


def avisar(texto: str) -> bool:
    """Manda o aviso por todos os canais configurados. True se pelo menos um entregou."""
    resultados = [enviar_email(texto), enviar_whatsapp(texto)]
    if all(r is None for r in resultados):
        anotar(texto, "nenhum aviso configurado")
        return False
    return any(r is True for r in resultados)


if __name__ == "__main__":
    mensagem = " ".join(sys.argv[1:]) or "Teste do ImovelConta"
    if avisar(mensagem):
        print("Aviso enviado. Confira o seu e-mail.")
    else:
        sys.exit("Não consegui enviar. Veja a última linha de logs/avisos.log e confira o .env.")
