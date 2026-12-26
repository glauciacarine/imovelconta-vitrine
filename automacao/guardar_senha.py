"""Guarda a senha do ImovelConta no cofre do Windows, para a luz rodar sozinha (luz_agendada.py).

Rode uma vez (atalho guardar-senha.ps1) e de novo só se trocar a senha do ImovelConta.
Antes de guardar, confere se a senha está certa entrando no site.
"""

import configparser
import getpass

import cofre
from buscar_contas_luz import PASTA_SCRIPT, ImovelConta

config = configparser.ConfigParser(interpolation=None)
config.read(PASTA_SCRIPT / "config.ini", encoding="utf-8")
secao = config["imovelconta"]
usuario = secao.get("usuario") or input("Usuário do ImovelConta: ").strip()
site = ImovelConta(secao.get("site", "http://localhost:8000"))
for tentativa in range(3):
    senha = getpass.getpass(f"Senha do ImovelConta para {usuario} (não aparece ao digitar; não use Ctrl+V): ")
    try:
        site.entrar(usuario, senha)
    except RuntimeError as falha:
        print(f"  Não entrou: {falha}. Tente de novo.")
        continue
    cofre.guardar(usuario, senha)
    print("\nPronto: a senha está guardada no cofre do Windows (Gerenciador de Credenciais,")
    print(f'"{cofre.ALVO}"). A luz já pode rodar sozinha.')
    break
else:
    print("\nNão guardei nada: a senha não entrou 3 vezes.")
