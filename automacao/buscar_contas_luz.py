"""Busca as contas de luz da concessionária nos e-mails e, se quiser, envia para o ImovelConta.

Uso (na pasta deste script):
    python buscar_contas_luz.py              baixa as contas novas
    python buscar_contas_luz.py --listar     só mostra os e-mails encontrados (não baixa)
    python buscar_contas_luz.py --enviar     baixa e envia ao ImovelConta
    python buscar_contas_luz.py --enviar --mes 2026-11

Como a conta chega:
- Se vier em PDF anexado, o script salva o anexo.
- Se vier com o botão "Acesse sua conta" (modo guiado): o script abre a conta no seu
  Chrome de sempre. Você clica em "Acesse sua conta", digita os 4 primeiros dígitos do
  CPF do titular e clica em "Veja sua conta". O script percebe o PDF novo na pasta
  Downloads, confere se é da UC certa, guarda na pasta do mês e abre a próxima conta.
  (O site usa o reCAPTCHA do Google, então quem acessa a conta é você, não um robô.)

O mês da conta vem do próprio e-mail ("Mês de referência"). Se não achar, usa --mes
ou o mês anterior ao do e-mail (a conta que chega em dezembro é de novembro).

Não precisa instalar nada além do Python. Se o pypdf estiver instalado (está no
ambiente do ImovelConta), ele confere se o PDF baixado é da UC certa.
"""

import argparse
import configparser
import email
import getpass
import http.cookiejar
import imaplib
import os
import json
import re
import subprocess
import sys
import time
import unicodedata
import uuid
from datetime import date, timedelta
from html.parser import HTMLParser
from email.header import decode_header, make_header
from email.utils import parsedate_to_datetime
from pathlib import Path
import webbrowser
from urllib import error, request

PASTA_SCRIPT = Path(__file__).resolve().parent

# No terminal do Windows, um símbolo que ele não conhece vira "?" em vez de dar erro
for saida in (sys.stdout, sys.stderr):
    try:
        saida.reconfigure(errors="replace")
    except AttributeError:
        pass
MESES_IMAP = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


# ---------- Ajudantes ----------

def texto(valor) -> str:
    """Decodifica assuntos e nomes de arquivo com acento (=?utf-8?...?=)."""
    if not valor:
        return ""
    return str(make_header(decode_header(valor)))


def mes_anterior(dia: date) -> str:
    primeiro = dia.replace(day=1) - timedelta(days=1)
    return f"{primeiro.year}-{primeiro.month:02d}"


def nome_seguro(nome: str) -> str:
    """Tira do nome do arquivo o que o Windows não aceita."""
    nome = re.sub(r'[\\/:*?"<>|]+', "_", nome).strip(" .")
    return nome or "conta.pdf"


def ler_registro(arquivo: Path) -> set[str]:
    return set(arquivo.read_text(encoding="utf-8").split("\n")) if arquivo.exists() else set()


def anotar(arquivo: Path, linha: str) -> None:
    with arquivo.open("a", encoding="utf-8") as saida:
        saida.write(linha + "\n")


# ---------- E-mail ----------

class _LeitorHtml(HTMLParser):
    """Guarda o texto do e-mail e os links com o texto de cada um."""

    def __init__(self):
        super().__init__()
        self.texto: list[str] = []
        self.links: list[tuple[str, str]] = []
        self._link: str | None = None
        self._texto_link: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._link = dict(attrs).get("href")
            self._texto_link = []
        elif tag in ("br", "p", "div", "tr", "td", "li"):
            self.texto.append("\n")

    def handle_endtag(self, tag):
        if tag == "a" and self._link:
            self.links.append((self._link, " ".join("".join(self._texto_link).split())))
            self._link = None

    def handle_data(self, data):
        self.texto.append(data)
        if self._link is not None:
            self._texto_link.append(data)


def sem_acento(texto_: str) -> str:
    return unicodedata.normalize("NFKD", texto_).encode("ascii", "ignore").decode().lower()


def dados_do_email(mensagem) -> dict:
    """Do corpo do e-mail: link do "Acesse sua conta", número da UC, mês de referência e vencimento."""
    html, simples = "", ""
    for parte in mensagem.walk():
        if parte.get_content_maintype() == "multipart" or parte.get_filename():
            continue
        bruto = parte.get_payload(decode=True)
        if not bruto:
            continue
        conteudo = bruto.decode(parte.get_content_charset() or "utf-8", errors="replace")
        if parte.get_content_type() == "text/html":
            html += conteudo
        elif parte.get_content_type() == "text/plain":
            simples += conteudo

    leitor = _LeitorHtml()
    leitor.feed(html)
    texto_corpo = " ".join(("".join(leitor.texto) + "\n" + simples).split())

    link = None
    for endereco, rotulo in leitor.links:
        if "acesse sua conta" in sem_acento(rotulo) and endereco and endereco.startswith("http"):
            link = endereco
            break

    uc = re.search(r"N[uú]mero da UC:?\s*([\d.\-]{6,})", texto_corpo, re.I)
    referencia = re.search(r"M[eê]s de refer[eê]ncia:?\s*(\d{1,2})/(\d{4})", texto_corpo, re.I)
    vencimento = re.search(r"Data de vencimento:?\s*(\d{2}/\d{2}/\d{4})", texto_corpo, re.I)
    return {
        "link": link,
        "uc": re.sub(r"\D", "", uc.group(1)) if uc else None,
        "mes": f"{referencia.group(2)}-{int(referencia.group(1)):02d}" if referencia else None,
        "vencimento": vencimento.group(1) if vencimento else None,
    }


def pdfs_do_email(mensagem) -> list[tuple[str, bytes]]:
    """Os anexos em PDF de um e-mail: [(nome, conteúdo)]."""
    anexos = []
    for parte in mensagem.walk():
        if parte.get_content_maintype() == "multipart":
            continue
        nome = texto(parte.get_filename())
        tipo = parte.get_content_type()
        if tipo == "application/pdf" or nome.lower().endswith(".pdf"):
            conteudo = parte.get_payload(decode=True)
            if conteudo and conteudo.startswith(b"%PDF"):
                anexos.append((nome or "conta.pdf", conteudo))
    return anexos


def caminho_do_chrome() -> str | None:
    """Onde o Google Chrome está instalado no Windows (ou None)."""
    candidatos = [
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
    ]
    return next((str(c) for c in candidatos if c.is_file()), None)


def abrir_no_chrome(link: str) -> None:
    """Abre o link no Chrome de sempre da pessoa (não é controlado pelo script)."""
    chrome = caminho_do_chrome()
    if chrome:
        subprocess.Popen([chrome, link])
    else:
        webbrowser.open(link)  # navegador padrão do Windows


def pdfs_na_pasta(pasta: Path) -> dict[Path, float]:
    return {p: p.stat().st_mtime for p in pasta.glob("*.pdf")} if pasta.exists() else {}


def esperar_pdf_novo(pasta: Path, antes: dict[Path, float], minutos: int) -> Path | None:
    """Espera aparecer um PDF novo (ou atualizado) na pasta de downloads e terminar de baixar."""
    limite = time.time() + minutos * 60
    while time.time() < limite:
        time.sleep(1)
        for arquivo, modificado in pdfs_na_pasta(pasta).items():
            if arquivo in antes and antes[arquivo] >= modificado:
                continue
            # Espera o arquivo parar de crescer (download terminado)
            tamanho = -1
            for _ in range(10):
                atual = arquivo.stat().st_size if arquivo.exists() else -1
                if atual == tamanho and atual > 0:
                    break
                tamanho = atual
                time.sleep(0.5)
            try:
                if arquivo.read_bytes()[:4] == b"%PDF":
                    return arquivo
            except OSError:
                continue
    return None


def pdf_tem_uc(arquivo: Path, uc: str) -> bool | None:
    """Confere se o número da UC aparece no PDF. None se não deu para ler o PDF."""
    try:
        from pypdf import PdfReader
    except ImportError:
        return None
    try:
        leitor = PdfReader(str(arquivo))
        if leitor.is_encrypted:
            leitor.decrypt("")
        texto_pdf = "".join(pagina.extract_text() or "" for pagina in leitor.pages)
    except Exception:
        return None
    if not texto_pdf.strip():
        return None
    return uc in re.sub(r"\D", "", texto_pdf)


def buscar_emails(secao, geral) -> list:
    """Entra no e-mail e devolve as mensagens da concessionária dos últimos dias
    (procura as palavras do config no remetente e no assunto, para pegar também os encaminhados)."""
    desde = date.today() - timedelta(days=geral.getint("dias", 40))
    desde_imap = f"{desde.day:02d}-{MESES_IMAP[desde.month - 1]}-{desde.year}"
    remetentes = [r.strip() for r in geral.get("remetentes", "rge").split(",") if r.strip()]
    pastas = [p.strip() for p in geral.get("pastas", "INBOX").split(",") if p.strip()]

    conexao = imaplib.IMAP4_SSL(secao["servidor"])
    try:
        conexao.login(secao["usuario"], secao["senha_de_app"].replace(" ", ""))
    except imaplib.IMAP4.error as falha:
        raise SystemExit(
            f"Não consegui entrar em {secao['usuario']}: {falha}.\n"
            "Confira o usuário e a SENHA DE APP no config.ini (não é a senha normal do e-mail)."
        ) from None

    mensagens = []
    try:
        for pasta in pastas:
            status, _ = conexao.select(f'"{pasta}"', readonly=True)
            if status != "OK":
                print(f"  Pasta não encontrada: {pasta}")
                continue
            ids = set()
            for palavra in remetentes:
                # No remetente (e-mail que veio direto da concessionária) ou no assunto
                # (e-mail encaminhado: o remetente é você, mas o assunto continua "...CPFL...")
                for campo in ("FROM", "SUBJECT"):
                    status, dados = conexao.search(None, "SINCE", desde_imap, campo, f'"{palavra}"')
                    if status == "OK" and dados[0]:
                        ids.update(dados[0].split())
            for numero in sorted(ids, key=int):
                status, dados = conexao.fetch(numero, "(RFC822)")
                if status == "OK" and dados and dados[0]:
                    mensagens.append(email.message_from_bytes(dados[0][1]))
    finally:
        try:
            conexao.logout()
        except Exception:
            pass
    return mensagens


def baixar(config, listar: bool, mes_fixo: str | None) -> list[tuple[Path, str]]:
    """Baixa as contas novas. Devolve [(arquivo, mês da conta)]."""
    geral = config["geral"]
    pasta_base = Path(geral["pasta"])
    registro = PASTA_SCRIPT / "baixados.txt"
    ja_baixados = ler_registro(registro)
    novos = []
    pasta_downloads = Path(geral.get("downloads", "").strip() or Path.home() / "Downloads")
    minutos_espera = geral.getint("minutos_espera", 5)
    abertas = 0
    baixados_downloads: list[Path] = []

    contas_email = [config[s] for s in config.sections() if s.startswith("email") and config[s].get("usuario")]
    if not contas_email:
        raise SystemExit("Nenhum e-mail preenchido no config.ini.")

    for secao in contas_email:
        print(f"\n== {secao['usuario']}")
        cpf4 = re.sub(r"\D", "", secao.get("cpf4", ""))
        mensagens = buscar_emails(secao, geral)
        if not mensagens:
            print("  Nenhum e-mail da concessionária no período.")
        for mensagem in mensagens:
            assunto = texto(mensagem.get("Subject"))
            try:
                recebido = parsedate_to_datetime(mensagem.get("Date")).date()
            except (TypeError, ValueError):
                recebido = date.today()
            pdfs = pdfs_do_email(mensagem)
            dados = dados_do_email(mensagem)
            como = f"{len(pdfs)} PDF anexado" if pdfs else ("link da conta" if dados["link"] else "sem PDF e sem link")
            extra = f" · UC {dados['uc']}" if dados["uc"] else ""
            extra += f" · ref. {dados['mes']}" if dados["mes"] else ""
            print(f"  {recebido:%d/%m/%Y}  {assunto[:50]:50}  ({como}{extra})")
            if listar or (not pdfs and not dados["link"]):
                continue

            mes = mes_fixo or dados["mes"] or mes_anterior(recebido)
            identificador = (mensagem.get("Message-ID") or f"{recebido}-{assunto}").strip()
            pasta_mes = pasta_base / mes

            # Proteção contra repetidas: a mesma conta (mesma UC e mês) só é baixada
            # uma vez, venha direto da concessionária ou encaminhada, de qualquer e-mail
            chave_conta = f"conta|{dados['uc']}|{mes}" if dados["uc"] else None
            if chave_conta and chave_conta in ja_baixados:
                print(f"    já baixada antes (UC {dados['uc']}, {mes})")
                continue

            if not pdfs:
                chave = f"{secao['usuario']}|{identificador}|link"
                if chave in ja_baixados:
                    continue
                # Modo guiado: abre a conta no seu Chrome; você digita o CPF e baixa;
                # o script pega o PDF novo da pasta Downloads
                if abertas:
                    time.sleep(3)
                abertas += 1
                antes = pdfs_na_pasta(pasta_downloads)
                cpf_dica = f" ({cpf4})" if cpf4 else ""
                print(f"    → Abri a conta no Chrome. Clique em \"Acesse sua conta\", digite os 4 dígitos do CPF{cpf_dica}")
                print(f"      e clique em \"Veja sua conta\". Se o PDF abrir numa aba, clique no ícone de baixar.")
                print(f"      Esperando o PDF chegar em {pasta_downloads} ... (Ctrl+C para parar tudo)")
                abrir_no_chrome(dados["link"])
                baixado = esperar_pdf_novo(pasta_downloads, antes, minutos_espera)
                if baixado is None:
                    print(f"    ✗ o PDF não chegou em {minutos_espera} minutos: pulei esta conta")
                    continue
                if dados["uc"]:
                    confere = pdf_tem_uc(baixado, dados["uc"])
                    if confere is False:
                        print(f"    ✗ o PDF baixado ({baixado.name}) não é da UC {dados['uc']}: deixei ele em Downloads e pulei")
                        continue
                nome = f"UC {dados['uc'] or 'sem-numero'} - {mes}.pdf"
                pdfs = [(nome, baixado.read_bytes())]
                baixados_downloads.append(baixado)
            else:
                chave = None

            for nome, conteudo in pdfs:
                chave_arquivo = chave or f"{secao['usuario']}|{identificador}|{nome}"
                if chave_arquivo in ja_baixados:
                    continue
                pasta_mes.mkdir(parents=True, exist_ok=True)
                destino = pasta_mes / nome_seguro(nome if chave else f"{recebido:%Y-%m-%d} {nome}")
                n = 2
                while destino.exists():
                    destino = pasta_mes / nome_seguro(f"({n}) {nome}")
                    n += 1
                destino.write_bytes(conteudo)
                for marca in (chave_arquivo, chave_conta):
                    if marca:
                        anotar(registro, marca)
                        ja_baixados.add(marca)  # vale já nesta mesma rodada
                novos.append((destino, mes))
                print(f"    ✓ salvo: {destino}")
    # Os PDFs que foram para a pasta do mês saem de Downloads (sem ficar duplicados)
    for arquivo in baixados_downloads:
        try:
            arquivo.unlink()
        except OSError:
            pass
    return novos


# ---------- ImovelConta ----------

class ImovelConta:
    def __init__(self, site: str):
        self.site = site.rstrip("/")
        self.abridor = request.build_opener(request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        # Usuário e senha ficam só na memória, enquanto o programa está aberto: se o site
        # encerrar a sessão (por exemplo, o servidor reiniciou), o programa entra de novo sozinho
        self._login: tuple[str, str] | None = None
        self.usuario = ""

    def _pedir(self, caminho: str, corpo: bytes | None, tipo: str = "application/json", _de_novo: bool = False):
        pedido = request.Request(
            self.site + caminho,
            data=corpo,
            method="GET" if corpo is None else "POST",
            headers={"Content-Type": tipo, "User-Agent": "ImovelConta-contas-de-luz/1.0", "Accept": "application/json"},
        )
        try:
            with self.abridor.open(pedido, timeout=60) as resposta:
                return json.loads(resposta.read() or b"{}")
        except error.HTTPError as falha:
            if falha.code == 401 and self._login and caminho != "/api/auth/login" and not _de_novo:
                print("  (a sessão no ImovelConta tinha caído; entrando de novo)")
                self.entrar(*self._login)
                return self._pedir(caminho, corpo, tipo, _de_novo=True)
            try:
                detalhe = json.loads(falha.read()).get("detail")
            except Exception:
                detalhe = None
            raise RuntimeError(detalhe if isinstance(detalhe, str) else f"o site respondeu {falha.code}") from None

    def entrar(self, usuario: str, senha: str) -> None:
        self._pedir("/api/auth/login", json.dumps({"identificador": usuario, "senha": senha}).encode(), "application/json")
        self._login = (usuario, senha)
        self.usuario = usuario

    def _enviar_pdf(self, caminho: str, campos: dict, arquivo: Path) -> dict:
        """Formulário com campos de texto e o PDF (como a tela do site manda)."""
        separador = uuid.uuid4().hex
        partes = []
        for campo, valor in campos.items():
            partes.append(f'--{separador}\r\nContent-Disposition: form-data; name="{campo}"\r\n\r\n{valor}\r\n'.encode())
        nome = arquivo.name.encode("ascii", "replace").decode().replace('"', "")
        partes.append(
            f'--{separador}\r\nContent-Disposition: form-data; name="arquivo"; filename="{nome}"\r\n'
            "Content-Type: application/pdf\r\n\r\n".encode()
        )
        partes.append(arquivo.read_bytes())
        partes.append(f"\r\n--{separador}--\r\n".encode())
        return self._pedir(caminho, b"".join(partes), f"multipart/form-data; boundary={separador}")

    def enviar_luz(self, arquivo: Path, mes: str) -> dict:
        return self._enviar_pdf("/api/admin/contas/luz-automatica", {"referencia": mes, "vencimento": ""}, arquivo)

    def ler_agua(self, arquivo: Path) -> dict:
        """O site lê o PDF da CORSAN e calcula a divisão. Não grava nada."""
        return self._enviar_pdf("/api/admin/contas/agua/ler", {}, arquivo)

    def agua_para_aprovar(self, arquivo: Path) -> dict:
        """Manda o PDF da água para o ImovelConta, que deixa aguardando a aprovação na tela Contas do mês."""
        return self._enviar_pdf("/api/admin/contas/agua/pendente", {}, arquivo)

    def lancar_agua(self, arquivo: Path, referencia: str, valor: str, taxa: str, vencimento: str) -> dict:
        """Lança a conta de água (como o botão "Lançar" da tela Contas do mês)."""
        campos = {"tipo": "agua", "referencia": referencia, "valor": valor, "taxa_servico": taxa,
                  "vencimento": vencimento}
        return self._enviar_pdf("/api/admin/contas", campos, arquivo)

    def anexar_pdf_agua(self, arquivo: Path, referencia: str) -> dict:
        """Anexa o PDF da CORSAN à conta de água já lançada sem ele (não mexe em valores)."""
        return self._enviar_pdf("/api/admin/contas/agua/anexar-pdf", {"referencia": referencia}, arquivo)

    def apartamentos(self) -> list[dict]:
        """Os apartamentos cadastrados (número, UC atual e UC anterior, ativo...)."""
        return self._pedir("/api/admin/apartamentos", None)

    def ucs_anteriores(self) -> dict[str, list[str]]:
        """{UC atual: [UC anterior]} dos apartamentos que têm a UC anterior no cadastro."""
        anteriores = {}
        for apto in self._pedir("/api/admin/apartamentos", None):
            atual = re.sub(r"\D", "", apto.get("instalacao_rge") or "")
            antiga = re.sub(r"\D", "", apto.get("instalacao_rge_anterior") or "")
            if atual and antiga:
                anteriores.setdefault(atual, []).append(antiga)
        return anteriores

    def enviar_situacao(self, dados: dict) -> dict:
        """Situação de uma conta na concessionária (paga, aberto ou atraso)."""
        corpo = {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in dados.items()}
        return self._pedir("/api/admin/contas/situacao", json.dumps(corpo).encode(), "application/json")


TENTATIVAS_DE_SENHA = 3


def conectar(config) -> ImovelConta:
    """Entra no ImovelConta com o usuário do config.ini (a senha é pedida na hora).

    Senha errada: pede de novo, até 3 vezes. Outros erros (site fora do ar, sem internet)
    encerram com a mensagem.
    """
    secao = config["imovelconta"]
    usuario = secao.get("usuario") or input("Usuário do ImovelConta: ")
    site = ImovelConta(secao.get("site", "http://localhost:8000"))
    for tentativa in range(1, TENTATIVAS_DE_SENHA + 1):
        senha = getpass.getpass(f"Senha do ImovelConta para {usuario} (não aparece ao digitar; não use Ctrl+V): ")
        try:
            site.entrar(usuario, senha)
            return site
        except RuntimeError as falha:
            senha_errada = "inválid" in str(falha).lower() or "senha" in str(falha).lower()
            if senha_errada and tentativa < TENTATIVAS_DE_SENHA:
                print(f"  Senha errada. Digite de novo (tentativa {tentativa + 1} de {TENTATIVAS_DE_SENHA}).")
                continue
            raise SystemExit(f"Não consegui entrar no ImovelConta: {falha}") from None
        except OSError as falha:
            raise SystemExit(f"Não consegui falar com o ImovelConta ({falha}). Confira a internet e tente de novo.") from None
    raise SystemExit("Não consegui entrar no ImovelConta.")


NOMES_SITUACAO = {"paga": "paga", "aberto": "em aberto", "atraso": "EM ATRASO", "minima": "conta mínima"}


def enviar_situacoes(config, situacoes: list[dict], site: "ImovelConta | None" = None) -> None:
    """Manda ao ImovelConta a situação de cada conta (luz ou água)."""
    if not situacoes:
        return
    site = site or conectar(config)
    print(f"\n== Enviando a situação de {len(situacoes)} conta(s) ao ImovelConta")
    for dados in situacoes:
        nome = f"UC {dados['instalacao']}" if dados.get("instalacao") else "Água"
        try:
            resposta = site.enviar_situacao(dados)
            apto = f" (apto {resposta['apartamento_numero']})" if resposta.get("apartamento_numero") else ""
            print(f"  ✓ {nome}{apto}: {NOMES_SITUACAO.get(resposta.get('situacao'), resposta.get('situacao'))}")
        except RuntimeError as falha:
            dica = ""
            if "ainda não foi lançada" in str(falha):
                dica = " (lance a conta do mês no ImovelConta e rode de novo)"
            print(f"  ✗ {nome}: {falha}{dica}")


def enviar(config, arquivos: list[tuple[Path, str]], site: "ImovelConta | None" = None) -> None:
    registro = PASTA_SCRIPT / "enviados.txt"
    ja_enviados = ler_registro(registro)
    pendentes = [(a, m) for a, m in arquivos if str(a) not in ja_enviados]
    if not pendentes:
        print("\nNada novo para enviar ao ImovelConta.")
        return

    site = site or conectar(config)

    print(f"\n== Enviando {len(pendentes)} conta(s) ao ImovelConta")
    for arquivo, mes in pendentes:
        try:
            resposta = site.enviar_luz(arquivo, mes)
            print(f"  ✓ {arquivo.name}: apto {resposta.get('apartamento_numero')} ({mes})")
            anotar(registro, str(arquivo))
        except RuntimeError as falha:
            if "já tem conta de luz neste mês" in str(falha):
                print(f"  = {arquivo.name}: já estava no ImovelConta")
                anotar(registro, str(arquivo))
            else:
                print(f"  ✗ {arquivo.name}: {falha}")


def arquivos_da_pasta(config, mes: str) -> list[tuple[Path, str]]:
    """PDFs que já estão na pasta do mês (para reenviar o que ficou faltando)."""
    pasta = Path(config["geral"]["pasta"]) / mes
    return [(p, mes) for p in sorted(pasta.glob("*.pdf"))] if pasta.exists() else []


def main() -> None:
    parser = argparse.ArgumentParser(description="Busca as contas de luz da RGE nos e-mails.")
    parser.add_argument("--listar", action="store_true", help="só mostra os e-mails encontrados, sem baixar")
    parser.add_argument("--enviar", action="store_true", help="envia os PDFs ao ImovelConta")
    parser.add_argument("--mes", help="mês de consumo das contas, AAAA-MM (padrão: o do e-mail)")

    args = parser.parse_args()

    if args.mes and not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", args.mes):
        raise SystemExit("Use o mês no formato AAAA-MM, por exemplo 2026-11.")

    arquivo_config = PASTA_SCRIPT / "config.ini"
    if not arquivo_config.exists():
        raise SystemExit("Falta o config.ini. Copie o config.exemplo.ini para config.ini e preencha.")
    config = configparser.ConfigParser(interpolation=None)
    config.read(arquivo_config, encoding="utf-8")

    novos = baixar(config, args.listar, args.mes)
    if args.listar:
        return
    print(f"\n{len(novos)} PDF(s) novo(s) salvo(s).")

    if args.enviar:
        # Envia os novos e também o que ficou na pasta do mês sem enviar
        meses = {m for _, m in novos} | ({args.mes} if args.mes else {mes_anterior(date.today())})
        todos = {str(a): (a, m) for m in meses for a, m in arquivos_da_pasta(config, m)}
        todos.update({str(a): (a, m) for a, m in novos})
        enviar(config, list(todos.values()))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\nCancelado.")
