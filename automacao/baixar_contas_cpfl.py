"""Baixa as contas de luz de todas as unidades (UCs) direto da Agência Virtual da CPFL.

Uso (na pasta deste script, com o ambiente do Python ativado):
    python baixar_contas_cpfl.py                 baixa as contas do mês passado
    python baixar_contas_cpfl.py --mes 2026-11   baixa as contas de um mês
    python baixar_contas_cpfl.py --enviar        baixa e envia ao ImovelConta
    python baixar_contas_cpfl.py --listar        só mostra as UCs encontradas
    python baixar_contas_cpfl.py --manual        você troca o titular na tela; ele baixa as UCs de cada um

Como funciona:
1. O script abre o Chrome no site da CPFL. VOCÊ faz o login (e-mail, senha e a
   verificação "não sou um robô", se aparecer). O script espera.
2. Depois do login, ele passa por todas as UCs da lista "Trocar Unidade Consumidora"
   (todos os titulares que o seu login acessa), abre "Débito e segunda via" e baixa
   a conta completa do mês, paga ou em aberto.
3. Confere se o PDF é da UC e do mês certos, salva na pasta do mês como
   "2026-11 - 101 - UC 123456789012.pdf" e, com --enviar, manda ao ImovelConta.

O Chrome usa um perfil próprio (pasta perfil-cpfl): o site pode lembrar o login e,
nos próximos meses, nem pedir de novo.

Usa o mesmo config.ini e o mesmo registro (baixados.txt) do buscar_contas_luz.py:
uma conta que um dos dois já baixou não é baixada de novo.
"""

import argparse
import configparser
import io
import re
import sys
import time
from datetime import date
from pathlib import Path

from avisos import fechar_janelas, o_que_tem_na_tela

from buscar_contas_luz import (
    PASTA_SCRIPT,
    anotar,
    arquivos_da_pasta,
    conectar,
    enviar,
    ler_registro,
    mes_anterior,
    nome_seguro,
)

SITE = "https://www.cpfl.com.br/"
PAGINA_INICIAL = "https://www.cpfl.com.br/agencia-virtual/pagina-inicial"
# Tela "Meu perfil": escolher o titular e a unidade (UC)
SELECIONAR = "https://www.cpfl.com.br/agencia/area-cliente/selecionar-perfil-instalacao"
HISTORICO = "https://servicosonline.cpfl.com.br/agencia-webapp/#/historico-contas"
MESES = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]
ESPERA_LOGIN_MIN = 10
# Só um programa por vez usa o Chrome da RGE. As tarefas agendadas esperam a vez; o menu põe 0 (avisa e volta)
ESPERA_EM_USO_MIN = 120


def so_digitos(texto: str) -> str:
    return re.sub(r"\D", "", texto or "")


def uc_formatada(uc: str) -> str:
    """123456789012 → 1.234.567.890-12 (como o site mostra)."""
    corpo, final = uc[:-2], uc[-2:]
    grupos = []
    while corpo:
        grupos.insert(0, corpo[-3:])
        corpo = corpo[:-3]
    return ".".join(grupos) + "-" + final


ROTULO_DO_RADIO = (
    "e => e.getAttribute('aria-label') || (e.labels && e.labels[0] && e.labels[0].innerText)"
    " || e.closest('label,li,div')?.innerText || ''"
)


def conferir_pdf(conteudo: bytes, uc: str, mes: str, anteriores=()) -> tuple[bool | None, bool | None]:
    """(é da UC?, é do mês?). None quando não dá para ler o texto do PDF.

    As contas de antes da troca da UC vêm com o número antigo: ele vale também
    (anteriores = a UC anterior cadastrada no ImovelConta).
    """
    try:
        from pypdf import PdfReader
    except ImportError:
        return None, None
    try:
        leitor = PdfReader(io.BytesIO(conteudo))
        if leitor.is_encrypted:
            leitor.decrypt("")
        texto = "".join(pagina.extract_text() or "" for pagina in leitor.pages)
    except Exception:
        return None, None
    if not texto.strip():
        return None, None
    ano, numero = mes.split("-")
    abreviado = MESES[int(numero) - 1].upper()
    do_mes = f"{numero}/{ano}" in texto or f"{abreviado}/{ano}" in texto.upper()
    digitos = so_digitos(texto)
    return any(numero and numero in digitos for numero in (uc, *anteriores)), do_mes


class VezNaRge:
    """Não deixa o menu e as tarefas agendadas usarem o Chrome da RGE ao mesmo tempo.

    É uma trava num arquivo da pasta logs: se o programa fechar ou travar, o Windows a solta sozinho.
    """

    def __init__(self, arquivo: Path):
        self.arquivo = arquivo
        self._aberto = None

    def _tentar(self) -> bool:
        self.arquivo.parent.mkdir(parents=True, exist_ok=True)
        aberto = self.arquivo.open("a+")
        try:
            aberto.seek(0)
            if sys.platform == "win32":
                import msvcrt
                msvcrt.locking(aberto.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(aberto, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            aberto.close()
            return False
        self._aberto = aberto
        return True

    def pegar(self, minutos: float) -> None:
        limite = time.time() + minutos * 60
        avisou = False
        while not self._tentar():
            if time.time() >= limite:
                raise SystemExit("A RGE já está sendo usada por outra conferência ou pela luz automática. "
                                 "Espere ela terminar e tente de novo.")
            if not avisou:
                print("A RGE está sendo usada por outra conferência. Vou esperar ela terminar.")
                avisou = True
            time.sleep(20)

    def soltar(self) -> None:
        if self._aberto is not None:
            self._aberto.close()  # fechar o arquivo solta a trava
            self._aberto = None


class SessaoCaiu(RuntimeError):
    """O site desconectou (apareceu "Entrar" no topo)."""


class AgenciaCpfl:
    """Conversa com a Agência Virtual pelo Chrome. O login é sempre feito por você."""

    def __init__(self, pasta_erros: Path, escondido: bool = False):
        """escondido=True: o Chrome trabalha minimizado (o menu e as tarefas agendadas).
        Se a RGE pedir login, ele aparece para você entrar e depois se minimiza de novo."""
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            raise SystemExit("Falta o Playwright. Rode uma vez:  pip install playwright") from None
        self.pasta_erros = pasta_erros
        self.escondido = escondido
        self._trabalhar_escondido = escondido
        self._vez = VezNaRge(PASTA_SCRIPT / "logs" / "rge-em-uso.trava")
        self._vez.pegar(ESPERA_EM_USO_MIN)
        try:
            self._pw = sync_playwright().start()
            self._abrir_chrome(escondido)
        except BaseException:
            self._vez.soltar()
            raise

    def _abrir_chrome(self, escondido: bool) -> None:
        opcoes = dict(
            user_data_dir=str(PASTA_SCRIPT / "perfil-cpfl"),
            channel="chrome",
            headless=False,  # sempre o Chrome de verdade; escondido = só minimizado
            accept_downloads=True,
            locale="pt-BR",
            viewport=None,
            args=["--start-minimized"] if escondido else [],
        )
        try:
            # com a proteção (sandbox) do Chrome ligada: assim não aparece o aviso "--no-sandbox"
            self.contexto = self._pw.chromium.launch_persistent_context(**opcoes, chromium_sandbox=True)
        except Exception:
            try:
                self.contexto = self._pw.chromium.launch_persistent_context(**opcoes)
            except Exception as falha:
                self._pw.stop()
                raise SystemExit(
                    f"Não consegui abrir o Chrome: {str(falha).splitlines()[0]}\n"
                    "Se uma janela do Chrome deste script ficou aberta, feche-a e rode de novo."
                ) from None
        self.pagina = self.contexto.pages[0] if self.contexto.pages else self.contexto.new_page()

    def mostrar_na_tela(self) -> None:
        """Fecha o Chrome minimizado e abre de novo na tela (mesmo perfil, mesmos cookies)."""
        if not self.escondido:
            return
        try:
            self.contexto.close()
        except Exception:
            pass
        self.escondido = False
        self._abrir_chrome(False)

    def _minimizar(self, pagina) -> bool:
        """Minimiza a janela do Chrome em que a página está."""
        try:
            canal = self.contexto.new_cdp_session(pagina)
            janela = canal.send("Browser.getWindowForTarget")["windowId"]
            canal.send("Browser.setWindowBounds", {"windowId": janela, "bounds": {"windowState": "minimized"}})
            canal.detach()
            return True
        except Exception:
            return False

    # ----- ajudantes -----

    def _talvez_clicar(self, alvo, espera_ms: int = 3000) -> bool:
        """Clica se o elemento aparecer; se não aparecer, segue em frente."""
        try:
            alvo.first.wait_for(state="visible", timeout=espera_ms)
            alvo.first.click()
            return True
        except Exception:
            return False

    def _fechar_avisos(self) -> None:
        """Banner de cookies, o convite do Pix e qualquer outro aviso novo por cima da página."""
        p = self.pagina
        self._talvez_clicar(p.get_by_role("button", name="Rejeitar todos"), 1500)
        self._talvez_clicar(p.get_by_text("Rejeitar todos", exact=True), 500)
        self._fechar_janela_pix(2500)
        for titulo in fechar_janelas(p):
            print(f"  (fechei um aviso da RGE: {titulo})")

    def o_que_tem_na_tela(self) -> str:
        return o_que_tem_na_tela(self.pagina)

    def _fechar_janela_pix(self, espera_ms: int) -> bool:
        """A janela "Receba as suas contas na velocidade do PIX!" (o "não" é um link, não um botão)."""
        p = self.pagina
        alvo = p.get_by_text(re.compile(r"Não desejo me cadastrar agora", re.I)).locator("visible=true")
        if self._talvez_clicar(alvo, espera_ms):
            p.wait_for_timeout(800)
            return True
        janela = p.get_by_text(re.compile(r"velocidade do PIX", re.I)).locator("visible=true")
        if janela.count():
            fechar = p.locator("button.close, [aria-label=Close], [aria-label=Fechar], .modal button:has-text('×')").locator("visible=true")
            if self._talvez_clicar(fechar, 1000):
                p.wait_for_timeout(800)
                return True
            p.keyboard.press("Escape")
        return False

    def salvar_erro(self, nome: str) -> str:
        self.pasta_erros.mkdir(parents=True, exist_ok=True)
        try:
            self.pagina.screenshot(path=str(self.pasta_erros / f"{nome}.png"), full_page=True)
            return f" (veja a imagem erros\\{nome}.png)"
        except Exception:
            return ""

    # ----- login -----

    def _logado(self) -> bool:
        p = self.pagina
        for alvo in (
            p.get_by_role("radio", name=re.compile("Número da UC")),
            p.get_by_text(re.compile(r"Selecione o cliente", re.I)),
            p.get_by_text(re.compile(r"Número da UC:?\s*[\d.]")),
            p.get_by_text("Trocar Unidade Consumidora"),
            p.locator("a").filter(has_text=re.compile(r"Olá,.*UC:", re.S)),
            p.get_by_role("link", name=re.compile("Débito e segunda via")),
        ):
            try:
                if alvo.count() and alvo.first.is_visible():
                    return True
            except Exception:
                continue
        return False

    def deslogado(self) -> bool:
        """No topo aparece "Entrar" (e não "Olá, ...")."""
        p = self.pagina
        try:
            entrar = p.get_by_text("Entrar", exact=True).locator("visible=true").count()
            ola = p.get_by_text(re.compile(r"Olá,")).locator("visible=true").count()
            return entrar > 0 and ola == 0
        except Exception:
            return False

    def esperar_login(self) -> None:
        p = self.pagina
        p.goto(SELECIONAR, wait_until="domcontentloaded")
        p.wait_for_timeout(4000)
        self._fechar_avisos()
        if self._logado():
            # confere também a Agência: às vezes uma parte do site lembra e a outra já caiu
            try:
                p.goto(PAGINA_INICIAL, wait_until="domcontentloaded", timeout=60000)
                p.wait_for_timeout(5000)
            except Exception:
                pass
            if not self.deslogado():
                print("Login já estava feito (o site lembrou).")
                return
        if self.escondido:
            # o login só você faz: o Chrome aparece na tela e o Windows te avisa
            self.mostrar_na_tela()
            p = self.pagina
            try:
                from aviso_windows import notificar
                notificar("ImovelConta - Luz do mês", "A RGE pediu login. Entre no Chrome que abriu; o resto ele faz sozinho.")
            except Exception:
                pass
        p.goto(SITE, wait_until="domcontentloaded")
        self._fechar_avisos()
        self._talvez_clicar(p.get_by_role("link", name=re.compile("Entre com seu login")), 5000)
        print()
        print("==> No Chrome que abriu, faça o login: e-mail, senha e, se aparecer, a verificação")
        print('    "não sou um robô". O script continua sozinho quando você entrar.')
        print(f"    (Ele espera até {ESPERA_LOGIN_MIN} minutos. Não feche a janela.)")
        limite = time.time() + ESPERA_LOGIN_MIN * 60
        while time.time() < limite:
            p.wait_for_timeout(2000)
            if self._logado():
                print("Login feito!")
                if getattr(self, "_trabalhar_escondido", False) and not self.escondido:
                    self.escondido = self._minimizar(p)  # sai da sua frente de novo
                return
        raise SystemExit("O login não foi feito a tempo. Rode de novo.")

    # ----- unidades -----

    def _abrir_lista_de_ucs(self) -> None:
        """Vai direto para a tela "Meu perfil" (titular + unidades)."""
        p = self.pagina
        textos = p.get_by_text(re.compile("Número da UC")).locator("visible=true")
        try:
            if textos.count() and self._caixa_titular() is not None:
                return  # já está nela
        except Exception:
            pass
        p.goto(SELECIONAR, wait_until="domcontentloaded")
        self._fechar_avisos()
        # espera a lista OU o campo do titular (a lista pode vir vazia: o site esconde a UC
        # aberta, e um titular com uma UC só fica sem nenhuma na lista)
        campo = p.get_by_text(re.compile(r"Selecione o cliente", re.I)).locator("visible=true")
        try:
            textos.or_(campo).first.wait_for(timeout=30000)
        except Exception:
            # um aviso novo pode estar por cima: fecha, recarrega e espera de novo
            self._fechar_avisos()
            try:
                p.reload(wait_until="domcontentloaded")
                self._fechar_avisos()
                textos.or_(campo).first.wait_for(timeout=30000)
            except Exception:
                self._abrir_trocar_unidade()  # se o endereço mudar, vai pelo caminho antigo
        self._fechar_avisos()
        p.wait_for_timeout(1500)

    def _ucs_na_tela(self) -> dict[str, str]:
        """{uc: rótulo} de todas as UCs escritas na lista ("Número da UC: ..." + endereço).

        Lê o texto da página, e não só os botões redondos: em alguns cartões o botão
        não traz o número junto.
        """
        try:
            texto = self.pagina.locator("body").inner_text(timeout=10000)
        except Exception:
            return {}
        achadas = {}
        numeros = list(re.finditer(r"Número da UC:?\s*([\d.\-]{6,})", texto))
        for indice, achado in enumerate(numeros):
            # o endereço vai até a próxima UC (no máximo uns 90 caracteres)
            fim = numeros[indice + 1].start() if indice + 1 < len(numeros) else len(texto)
            resto = texto[achado.end():min(fim, achado.end() + 90)]
            resto = re.split(r"(Avançar|Acessar|Cancelar|Anterior|Próximo)", resto)[0]
            rotulo = " ".join(f"Número da UC: {achado.group(1)} {resto}".split())
            rotulo = re.sub(r"\s\d$", "", rotulo)  # tira o "1" que o site põe antes da próxima UC
            achadas.setdefault(so_digitos(achado.group(1)), rotulo)
        return achadas

    def _lista_estavel(self) -> dict[str, str]:
        """Lê a lista até o número de UCs parar de mudar (o site monta a lista aos poucos).

        Lista vazia pode ser só demora do site: espera uns 12 segundos antes de acreditar.
        """
        p = self.pagina
        achadas = self._ucs_na_tela()
        iguais = 0
        for _ in range(12):
            p.wait_for_timeout(1500)
            agora = self._ucs_na_tela()
            if set(agora) == set(achadas):
                iguais += 1
                if iguais >= (2 if achadas else 8):
                    break
            else:
                iguais = 0
                achadas = agora
        return achadas

    def uc_ativa(self) -> str:
        """A UC aberta agora ("Olá, ... UC: 1.234.567.890-12" no topo da Agência).

        Essa UC NÃO aparece na lista de "Meu perfil" (o site esconde a que já está aberta).
        """
        p = self.pagina
        for tentativa in range(2):  # o topo às vezes não carrega: abre a página de novo, uma vez
            try:
                if tentativa or "agencia-virtual" not in p.url:
                    p.goto(PAGINA_INICIAL, wait_until="domcontentloaded", timeout=60000)
                topo = p.get_by_text(re.compile(r"UC:\s*[\d.\-]{6,}")).locator("visible=true").first
                topo.wait_for(timeout=20000)
                achado = re.search(r"UC:\s*([\d.\-]{6,})", topo.inner_text())
                if achado:
                    return so_digitos(achado.group(1))
            except Exception:
                continue
        return ""

    def _ja_esta_aberta(self, uc: str) -> bool:
        """Confere na página de Débitos se a UC já é a que está aberta no site.

        O site esconde da lista a UC aberta. Se o topo não carregou, uc_ativa() não a reconhece,
        e ela parece ter sumido. Só vale com o número escrito na página igual ao procurado.
        """
        try:
            self._ir_para_historico()
        except SessaoCaiu:
            raise
        except Exception:
            return False
        return self._uc_da_pagina() == uc

    def _pesquisar_uc(self, uc: str) -> dict[str, str]:
        """Filtros > "Número da UC" > Pesquisar."""
        p = self.pagina
        try:
            p.get_by_role("button", name=re.compile(r"^\s*Filtros\s*$")).locator("visible=true").first.click(timeout=8000)
            p.wait_for_timeout(1500)
            rotulo = p.get_by_text(re.compile(r"^\s*Número da UC\s*$")).locator("visible=true").first
            campo = rotulo.locator("xpath=following::input[1]")
            for valor in (uc_formatada(uc), uc):
                campo.fill(valor, timeout=8000)
                p.get_by_role("button", name=re.compile(r"Pesquisar")).locator("visible=true").first.click(timeout=8000)
                p.wait_for_timeout(1000)
                na_tela = self._lista_estavel()
                if uc in na_tela:
                    return na_tela
                # o painel pode ter fechado: abre de novo para a segunda forma do número
                if not rotulo.is_visible():
                    p.get_by_role("button", name=re.compile(r"^\s*Filtros\s*$")).locator("visible=true").first.click(timeout=8000)
                    p.wait_for_timeout(1000)
        except Exception:
            pass
        try:
            p.keyboard.press("Escape")
        except Exception:
            pass
        return self._ucs_na_tela()

    def _carregar_lista_toda(self) -> dict[str, tuple[str, object]]:
        """Rola a lista e clica em "ver mais" até não aparecer UC nova."""
        p = self.pagina
        achadas = self._lista_estavel()
        for _ in range(30):
            antes = len(achadas)
            try:
                ultimo = p.get_by_text(re.compile("Número da UC")).locator("visible=true").last
                ultimo.scroll_into_view_if_needed(timeout=3000)
                # rola também a caixa da lista (quando ela tem barra de rolagem própria)
                ultimo.evaluate(
                    "e => { let c = e.parentElement; while (c && c.scrollHeight <= c.clientHeight + 2) c = c.parentElement;"
                    " if (c) c.scrollTop = c.scrollHeight; }"
                )
            except Exception:
                pass
            p.mouse.wheel(0, 2000)
            for texto in ("ver mais", "carregar mais", "mostrar mais", "exibir mais", "mais unidades"):
                self._talvez_clicar(p.get_by_text(re.compile(texto, re.I)), 300)
            p.wait_for_timeout(1200)
            achadas.update(self._ucs_na_tela())
            if len(achadas) == antes:
                # a lista tem páginas ("Anterior" / "Próximo"): vai para a próxima
                if not self._virar_pagina("Próximo"):
                    break
                achadas.update(self._ucs_na_tela())
                if len(achadas) == antes:
                    break
        return achadas

    def _virar_pagina(self, nome: str) -> bool:
        """Clica em "Próximo" ou "Anterior" da lista de UCs. False se não mudou nada."""
        p = self.pagina
        texto = re.compile(rf"^\s*{nome}\s*$", re.I)
        botao = None
        for alvo in (p.get_by_role("button", name=texto), p.get_by_role("link", name=texto),
                     p.get_by_text(texto)):
            visiveis = alvo.locator("visible=true")
            try:
                if visiveis.count():
                    botao = visiveis.last  # o da lista fica embaixo
                    break
            except Exception:
                continue
        if botao is None:
            return False
        try:
            desligado = botao.evaluate(
                "e => e.disabled || e.getAttribute('aria-disabled') === 'true' || /disabled/.test(e.className)"
                " || !!(e.closest('.disabled'))")
            if desligado:
                return False
        except Exception:
            pass
        antes = set(self._ucs_na_tela())
        try:
            botao.scroll_into_view_if_needed(timeout=5000)
            botao.click(timeout=5000)
        except Exception:
            return False
        for _ in range(15):
            p.wait_for_timeout(700)
            if set(self._ucs_na_tela()) != antes:
                return True
        return False

    def _ir_ate_uc(self, uc: str) -> dict[str, str]:
        """Passa pelas páginas da lista (Anterior/Próximo) até a UC aparecer."""
        na_tela = self._ucs_na_tela()
        if uc in na_tela:
            return na_tela
        for _ in range(10):  # volta para a primeira página
            if not self._virar_pagina("Anterior"):
                break
            na_tela = self._ucs_na_tela()
            if uc in na_tela:
                return na_tela
        for _ in range(15):  # e vai avançando
            if not self._virar_pagina("Próximo"):
                break
            na_tela = self._ucs_na_tela()
            if uc in na_tela:
                return na_tela
        return na_tela

    def _na_primeira_lista(self) -> bool:
        """A lista que aparece logo depois do login (botão "Avançar")."""
        botao = self.pagina.get_by_role("button", name="Avançar")
        try:
            return botao.count() > 0 and botao.first.is_visible()
        except Exception:
            return False

    def _abrir_trocar_unidade(self) -> None:
        """Abre a lista do "Trocar Unidade Consumidora", que tem as UCs de TODOS os titulares."""
        p = self.pagina
        if "agencia-virtual" not in p.url:
            p.goto(PAGINA_INICIAL, wait_until="domcontentloaded")
        self._fechar_avisos()
        p.locator("a").filter(has_text=re.compile(r"Olá,.*UC:", re.S)).first.click(timeout=20000)
        p.get_by_text("Trocar Unidade Consumidora").first.click(timeout=20000)
        p.get_by_text(re.compile("Número da UC")).locator("visible=true").first.wait_for(timeout=30000)
        p.wait_for_timeout(1500)

    # ----- titulares ("Selecione o cliente (TITULAR)") -----

    OPCOES = "[role=option], [role=treeitem], li.select2-results__option, .select2-results li, .ng-option, .dropdown-item"

    def _caixa_titular(self):
        """O campo que você clica em "Selecione o cliente (TITULAR)".

        Esse tipo de campo (select2) tem um <select> escondido por trás: mudar o escondido
        NÃO troca a lista de UCs. Por isso o script procura primeiro o campo de clicar
        e só usa um <select> se ele for um campo normal, à vista.
        """
        p = self.pagina
        clicaveis = "[role=combobox]:not(select), .select2-selection, .ng-select-container, [aria-haspopup=listbox]"
        rotulo = p.get_by_text(re.compile(r"Selecione o cliente", re.I)).locator("visible=true")
        if rotulo.count():
            perto = rotulo.first.locator(
                "xpath=following::*[(@role='combobox' and not(self::select)) or contains(@class,'select2-selection')"
                " or contains(@class,'ng-select-container') or @aria-haspopup='listbox'][position() <= 4]"
            ).locator("visible=true")
            if perto.count():
                return perto.first
        caixa = p.locator(clicaveis).locator("visible=true")
        if caixa.count():
            return caixa.first
        # Só um <select> de verdade (sem as marcas de campo escondido)
        nativo = p.locator("select:not(.select2-hidden-accessible):not([aria-hidden=true])").locator("visible=true")
        return nativo.first if nativo.count() else None

    def _abrir_caixa_titular(self, caixa) -> None:
        caixa.click()
        self.pagina.wait_for_timeout(1200)
        if not self.pagina.locator(self.OPCOES).locator("visible=true").count():
            caixa.press("Enter")  # alguns campos abrem pelo teclado
            self.pagina.wait_for_timeout(1000)

    def _ler_titulares(self, caixa) -> list[str]:
        p = self.pagina
        nomes = []
        # o <select> escondido por trás do campo costuma ter a lista completa
        try:
            nomes += p.locator("select").evaluate_all(
                "els => els.flatMap(e => Array.from(e.options).map(o => o.text))")
        except Exception:
            pass
        if caixa.evaluate("e => e.tagName") != "SELECT":
            self._abrir_caixa_titular(caixa)
            p.wait_for_timeout(1500)
            nomes += p.locator(self.OPCOES).locator("visible=true").all_inner_texts()
            p.keyboard.press("Escape")
            p.wait_for_timeout(500)
        return [" ".join(n.split()) for n in nomes]

    def titulares(self, esperados: int = 0) -> list[str]:
        """Os titulares do login, como aparecem no campo (ex.: "123... NOME").

        Lê o campo várias vezes: às vezes o último titular (ex.: o CNPJ) demora a aparecer.
        """
        if self._caixa_titular() is None:
            print("  (não achei o campo \"Selecione o cliente (TITULAR)\")")
            return []
        por_documento: dict[str, str] = {}
        iguais = 0
        for _ in range(6):
            antes = len(por_documento)
            caixa = self._caixa_titular()
            if caixa is None:
                break
            for nome in self._ler_titulares(caixa):
                achado = re.match(r"([\d./\-]{11,})", nome)  # só opções que começam com CPF/CNPJ
                if achado:
                    doc = so_digitos(achado.group(1))
                    # guarda a versão "123... NOME" (com espaço), igual à do campo de clicar
                    if doc not in por_documento or len(nome.split()) > len(por_documento[doc].split()):
                        por_documento[doc] = re.sub(r"^([\d./\-]+)\s*-?\s*", doc + " ", nome)
            if esperados and len(por_documento) >= esperados:
                break
            iguais = iguais + 1 if len(por_documento) == antes else 0
            if not esperados and iguais >= 2 and por_documento:
                break
            self.pagina.wait_for_timeout(2500)
        # CNPJ (14 dígitos) primeiro, depois os CPFs
        nomes = sorted(por_documento.values(), key=lambda n: -len(n.split()[0]))
        print(f"  ({len(nomes)} titular(es) no campo \"Selecione o cliente\")")
        if esperados and len(nomes) < esperados:
            print(f"  ✗ eram para ser {esperados} titulares; veja se algum demorou a aparecer no site")
        return nomes

    def _titular_atual(self) -> str:
        caixa = self._caixa_titular()
        if caixa is None:
            return ""
        if caixa.evaluate("e => e.tagName") == "SELECT":
            return caixa.evaluate("e => e.options[e.selectedIndex] ? e.options[e.selectedIndex].text : ''")
        return caixa.inner_text()

    def escolher_titular(self, titular: str) -> None:
        caixa = self._caixa_titular()
        if caixa is None:
            return
        p = self.pagina
        chave = so_digitos(titular.split()[0])  # o CPF/CNPJ, que é único
        if chave in so_digitos(self._titular_atual()):
            return
        if caixa.evaluate("e => e.tagName") == "SELECT":
            rotulo = next(t for t in caixa.locator("option").all_inner_texts() if chave in so_digitos(t))
            caixa.select_option(label=rotulo)
        else:
            self._abrir_caixa_titular(caixa)
            opcao = None
            limite = time.time() + 15  # a opção pode demorar a aparecer
            while opcao is None and time.time() < limite:
                visiveis = p.locator(self.OPCOES).locator("visible=true")
                for i in range(visiveis.count()):
                    if chave in so_digitos(visiveis.nth(i).inner_text()):
                        opcao = visiveis.nth(i)
                        break
                else:
                    p.wait_for_timeout(1000)
            if opcao is None:
                p.keyboard.press("Escape")
                raise RuntimeError("o titular não apareceu na lista do campo \"Selecione o cliente\"")
            opcao.click(timeout=10000)
        p.wait_for_timeout(3500)  # a lista de unidades recarrega com as do titular escolhido
        if chave not in so_digitos(self._titular_atual()):
            raise RuntimeError("não consegui trocar o titular no campo \"Selecione o cliente\"")

    # ----- unidades -----

    def listar_ucs(self, incluir: list[str], foto: bool = False, esperados: int = 0) -> list[tuple[str, str, str]]:
        """[(UC só com dígitos, titular, nome da UC na lista)] de todos os titulares do login."""
        p = self.pagina
        ativa = self.uc_ativa()
        self._abrir_lista_de_ucs()
        p.wait_for_timeout(1500)
        # O titular que já vem escolhido no campo é o dono da UC aberta
        try:
            doc_inicial = so_digitos(self._titular_atual())
        except Exception:
            doc_inicial = ""
        titulares = self.titulares(esperados) or [""]
        self.lista_titulares = [t for t in titulares if t]
        dono_da_ativa = next((t for t in self.lista_titulares if doc_inicial and t.split()[0] in doc_inicial), "")
        achadas: dict[str, tuple[str, str]] = {}
        anteriores: set[str] = set()
        for titular in titulares:
            nome = " ".join(titular.split()[1:])
            if titular:
                try:
                    self.escolher_titular(titular)
                except Exception as falha:
                    print(f"  ✗ {nome}: {str(falha).splitlines()[0]}{self.salvar_erro('troca-de-titular')}")
                    continue
            desta = self._carregar_lista_toda()
            if anteriores and set(desta) == anteriores:
                print(f"  ✗ {nome}: a lista de UCs não mudou depois de trocar o titular{self.salvar_erro('troca-de-titular')}")
                continue
            anteriores = set(desta)
            for uc, rotulo in desta.items():
                achadas.setdefault(uc, (titular, rotulo))
        if foto:
            self.pasta_erros.mkdir(parents=True, exist_ok=True)
            try:
                p.screenshot(path=str(self.pasta_erros / "lista-de-ucs.png"), full_page=True)
            except Exception:
                pass
        if ativa:
            achadas.setdefault(ativa, (dono_da_ativa, f"Número da UC: {uc_formatada(ativa)} (a que estava aberta no site)"))
        for uc in incluir:
            achadas.setdefault(uc, ("", "(não apareceu em nenhum titular)"))
        self.titular_de = {uc: titular for uc, (titular, _) in achadas.items()}
        return [(uc, titular, rotulo) for uc, (titular, rotulo) in achadas.items()]

    def _abrir_outra_uc(self, uc: str) -> bool:
        """Abre no site uma unidade diferente: a que estava aberta sai de lá e volta para a lista."""
        outras = [(outra, titular) for outra, titular in getattr(self, "titular_de", {}).items()
                  if outra != uc and titular]
        outras.sort(key=lambda item: item[0] != getattr(self, "uc_inicial", ""))  # de preferência, a do condomínio
        for outra, titular in outras[:3]:
            try:
                self._abrir_lista_de_ucs()
                self.escolher_titular(titular)
                self._lista_estavel()
                na_tela = self._ir_ate_uc(outra)
                if outra in na_tela:
                    self._clicar_na_uc(na_tela[outra])
                    return True
            except Exception:
                continue
        return False

    def escolher_uc(self, uc: str, _de_novo: bool = False) -> None:
        p = self.pagina
        if self.uc_ativa() == uc:
            return  # já está aberta (e por isso nem aparece na lista)
        self._abrir_lista_de_ucs()
        titular = getattr(self, "titular_de", {}).get(uc, "")
        if titular:
            try:
                self.escolher_titular(titular)
            except Exception:
                if not getattr(self, "modo_manual", False):
                    raise
        self._lista_estavel()
        na_tela = self._ir_ate_uc(uc)
        if uc not in na_tela:
            na_tela = self._pesquisar_uc(uc)
        if uc not in na_tela and not getattr(self, "modo_manual", False):
            if self._ja_esta_aberta(uc):
                return
            self._abrir_lista_de_ucs()  # saiu da lista para conferir: volta
        if uc not in na_tela:
            # não está no titular anotado (ou não se sabe o titular): procura em cada um dos outros
            for outro in getattr(self, "lista_titulares", []):
                if outro == titular:
                    continue
                try:
                    self.escolher_titular(outro)
                except Exception:
                    continue
                na_tela = self._lista_estavel()
                if uc not in na_tela:
                    na_tela = self._pesquisar_uc(uc)
                if uc in na_tela:
                    self.titular_de = getattr(self, "titular_de", {})
                    self.titular_de[uc] = outro
                    break
        while uc not in na_tela and getattr(self, "modo_manual", False):
            resposta = input(
                f'  A UC {uc} não está na tela. Escolha o titular dela em "Selecione o cliente"\n'
                "  e aperte Enter (ou digite pular e Enter): "
            ).strip().lower()
            if resposta == "pular":
                break
            na_tela = self._ir_ate_uc(uc)
        if uc not in na_tela and not _de_novo and not getattr(self, "modo_manual", False):
            # pode ser a que o site abriu sozinho (e esconde da lista): abre outra e procura de novo
            print("  A unidade não está na lista. Vou abrir outra no site e procurar de novo.")
            if self._abrir_outra_uc(uc):
                return self.escolher_uc(uc, _de_novo=True)
        if uc not in na_tela:
            print(f"  O que vi na tela da RGE: {self.o_que_tem_na_tela()}")
            raise RuntimeError("a UC não apareceu na lista de nenhum titular, nem é a que está aberta no site")
        self._clicar_na_uc(na_tela[uc])

    def _clicar_na_uc(self, rotulo: str) -> None:
        """Abre a unidade que está na lista. Como na gravação: clica no texto e marca o botão do cartão."""
        p = self.pagina
        numero = re.search(r"Número da UC:?\s*([\d.\-]+)", rotulo).group(1)
        cartao_texto = p.get_by_text(re.compile(r"Número da UC:?\s*" + re.escape(numero))).locator("visible=true").last
        cartao_texto.scroll_into_view_if_needed(timeout=10000)
        cartao_texto.click(timeout=10000)
        p.wait_for_timeout(800)
        radio = p.get_by_role("radio", name=re.compile(re.escape(numero)))
        if radio.count():
            radio.first.check()
        else:
            try:
                cartao_texto.locator("xpath=ancestor::*[.//input[@type='radio']][1]//input[@type='radio']").first.check(timeout=5000)
            except Exception:
                pass  # o clique no texto já costuma marcar a UC
        for nome in ("Acessar", "Avançar"):
            if self._talvez_clicar(p.get_by_role("button", name=nome), 2000):
                break
        # espera sair da tela de escolher a unidade (o site demora para "entrar" na UC)
        try:
            p.wait_for_url(lambda url: "selecionar-perfil" not in url, timeout=30000)
        except Exception:
            pass
        try:
            p.wait_for_load_state("networkidle", timeout=15000)
        except Exception:
            pass
        p.wait_for_timeout(3000)

    # ----- a conta do mês -----

    def _uc_da_pagina(self) -> str:
        """A UC escrita no quadro azul ("UNIDADE CONSUMIDORA: 1.234.567.890-12")."""
        try:
            texto = self.pagina.locator("body").inner_text(timeout=10000)
        except Exception:
            return ""
        achado = re.search(r"UNIDADE CONSUMIDORA:?\s*([\d.\-]{6,})", texto, re.I)
        return so_digitos(achado.group(1)) if achado else ""

    def _ir_para_historico(self, uc: str = "") -> None:
        """Abre "Débitos e 2ª via de conta" e espera a página montar (ela demora)."""
        p = self.pagina
        sinais = re.compile(r"D[ée]bitos e 2|contas pagas|Pague sua conta|UNIDADE CONSUMIDORA", re.I)

        def montou(segundos: int) -> bool:
            # lê o texto da página e de todos os quadros (iframes) dela
            limite = time.time() + segundos
            while time.time() < limite:
                for quadro in p.frames:
                    try:
                        if sinais.search(quadro.locator("body").inner_text(timeout=3000)):
                            return True
                    except Exception:
                        continue
                p.wait_for_timeout(2000)
            return False

        # Como na sua gravação: página inicial > clicar em "Débito e segunda via".
        # (Abrir o endereço da página direto às vezes deixa ela em branco.)
        for tentativa in range(2):
            try:
                if "agencia-virtual/pagina-inicial" not in p.url:
                    p.goto(PAGINA_INICIAL, wait_until="domcontentloaded", timeout=60000)
                self._fechar_avisos()
                link = p.get_by_role("link", name=re.compile(r"D[ée]bito e segunda via", re.I)).locator("visible=true")
                link.first.wait_for(timeout=30000)
                link.first.click()
            except Exception:
                pass
            if montou(45):
                break
            # plano B: o endereço direto
            try:
                p.goto(HISTORICO, wait_until="domcontentloaded", timeout=60000)
            except Exception:
                pass
            if montou(30):
                break
            if self.deslogado():
                raise SessaoCaiu("o site desconectou")
            if tentativa == 1:
                raise RuntimeError("a página de Débitos e 2ª via não carregou")
            p.goto(PAGINA_INICIAL, wait_until="domcontentloaded")
            p.wait_for_timeout(3000)
        p.wait_for_timeout(2500)  # termina de montar as listas
        self._fechar_avisos()
        self._fechar_janela_pix(6000)  # a janela do PIX às vezes aparece uns segundos depois
        if uc:
            mostrada = self._uc_da_pagina()
            if mostrada and mostrada != uc:
                raise RuntimeError(f"a página de Débitos abriu a UC {mostrada}, e não a {uc}")

    def _baixar_da_janela(self, abrir_janela) -> bytes:
        """Abre a janela da conta completa e clica em "Baixar" (ou pega o PDF que ela mostrar)."""
        p = self.pagina
        achado: dict[str, bytes] = {}

        def guardar_resposta(resposta):
            try:
                if "pdf" in (resposta.headers.get("content-type") or "").lower() and "pdf" not in achado:
                    corpo = resposta.body()
                    if corpo.startswith(b"%PDF"):
                        achado["pdf"] = corpo
            except Exception:
                pass

        with p.expect_popup(timeout=60000) as info:
            abrir_janela()
        janela = info.value
        if getattr(self, "escondido", False):
            self._minimizar(janela)  # a conta abre numa janela nova: sai da frente também
        janela.on("response", guardar_resposta)
        try:
            janela.wait_for_load_state("domcontentloaded", timeout=60000)
            # O botão "Baixar" fica dentro de um iframe na janela da conta
            limite = time.time() + 60
            while time.time() < limite and "pdf" not in achado:
                try:
                    frame = janela.locator("html > body > iframe").last.content_frame
                    botao = frame.get_by_role("button", name="Baixar")
                    botao.wait_for(state="visible", timeout=5000)
                    with janela.expect_download(timeout=60000) as baixando:
                        botao.click()
                    caminho = baixando.value.path()
                    conteudo = Path(caminho).read_bytes() if caminho else b""
                    if conteudo.startswith(b"%PDF"):
                        return conteudo
                except Exception:
                    janela.wait_for_timeout(1000)
            if "pdf" in achado:
                return achado["pdf"]
            raise RuntimeError("a janela da conta não entregou o PDF")
        finally:
            try:
                janela.close()
            except Exception:
                pass

    # ---------- "Minhas contas pagas" tem páginas (10 meses em cada) ----------

    def _meses_pagos_na_tela(self) -> list[str]:
        """Meses (AAAA-MM) das linhas "Pago" que a página mostra agora."""
        meses = []
        for texto in self.pagina.get_by_role("row", name=re.compile(r"\bPago\b", re.I)).all_inner_texts():
            achado = re.search(r"\b([A-Za-zç]{3})/(\d{4})\b", texto)
            if not achado:
                continue
            abreviado = achado.group(1).capitalize()
            if abreviado in MESES:
                meses.append(f"{achado.group(2)}-{MESES.index(abreviado) + 1:02d}")
        return meses

    def _clicar_pagina(self, numero: int) -> bool:
        """Clica no número da página embaixo da lista de contas pagas."""
        p = self.pagina
        nome = str(numero)

        def alvos():
            return [
                p.locator(".pagination, [class*=paginat], [class*=pager]").get_by_text(nome, exact=True),
                p.get_by_role("link", name=nome, exact=True),
                p.get_by_role("button", name=nome, exact=True),
                p.get_by_text(nome, exact=True),
            ]

        for tentativa in range(2):
            for alvo in alvos():
                visiveis = alvo.locator("visible=true")
                if visiveis.count():
                    visiveis.last.click(timeout=5000)  # o paginador fica embaixo: o último visível
                    p.wait_for_timeout(2000)
                    return True
            if tentativa == 0:
                # o paginador mostra só alguns números: "»" mostra os próximos
                seta = p.get_by_text(re.compile(r"^\s*(»|›|Próximo)\s*$")).locator("visible=true")
                if not seta.count():
                    return False
                seta.last.click(timeout=5000)
                p.wait_for_timeout(2000)
        return False

    def _procurar_nas_paginas(self, linha, mes: str, max_paginas: int = 15) -> bool:
        """Vira as páginas de "Minhas contas pagas" até a linha do mês aparecer.

        Só vira enquanto o mês procurado é mais antigo que todos os da página
        (um mês recente que não está na primeira página não está em nenhuma).
        """
        for numero in range(2, max_paginas + 1):
            na_tela = self._meses_pagos_na_tela()
            if not na_tela or mes >= min(na_tela):
                return False
            if not self._clicar_pagina(numero):
                return False
            try:
                linha.first.wait_for(state="visible", timeout=4000)
                return True
            except Exception:
                continue
        return False

    def baixar_conta_do_mes(self, mes: str, uc: str = "") -> bytes:
        try:
            return self._baixar_conta_do_mes(mes, uc)
        except RuntimeError as falha:
            if "não achei a conta" not in str(falha):
                raise
            self.pagina.wait_for_timeout(3000)
            return self._baixar_conta_do_mes(mes, uc)  # mais uma tentativa (a página pode ter demorado)

    def _baixar_conta_do_mes(self, mes: str, uc: str = "") -> bytes:
        p = self.pagina
        ano, numero = mes.split("-")
        rotulo_mes = f"{MESES[int(numero) - 1]}/{ano}"  # "Nov/2026"
        self._ir_para_historico(uc)

        # 1) Conta já paga: "Minhas contas pagas" > linha "Nov/2026 Fatura Energia" > "Ver conta completa"
        self._fechar_janela_pix(1000)
        # (a barra de "Nov/2026" precisa ir escapada no padrão de busca do Playwright)
        padrao_mes = re.escape(rotulo_mes).replace("/", r"\/")
        # Só a linha com "Pago": a conta em aberto também tem "Nov/2026"
        # (a descrição varia: "Fatura Energia", "Conta Mínima"...; por isso vale só o mês)
        linha = p.get_by_role("row", name=re.compile(rf"{padrao_mes}.*\bPago\b", re.I))
        em_aberto = p.get_by_role("row", name=re.compile(padrao_mes, re.I)).filter(
            has=p.get_by_role("button", name=re.compile("Pague sua conta")))
        try:
            linha.first.wait_for(state="visible", timeout=2000)
        except Exception:
            # a lista "Minhas contas pagas" está fechada: abre (se já estiver aberta, clicar fecharia)
            if not em_aberto.count():
                self._talvez_clicar(p.get_by_role("heading", name=re.compile("Minhas contas pagas")), 5000)
        try:
            if em_aberto.count():
                raise LookupError("está em aberto")
            try:
                linha.first.wait_for(state="visible", timeout=6000)
            except Exception:
                if not self._procurar_nas_paginas(linha, mes):  # mês antigo: nas outras páginas
                    raise
            linha.first.get_by_role("button").first.click()
            return self._baixar_da_janela(
                lambda: p.get_by_role("button", name="Ver conta completa").first.click(timeout=20000)
            )
        except RuntimeError:
            raise
        except Exception:
            pass

        # 2) Conta em aberto: "Pague sua conta" > "Ver 2º via de conta" > "Gerar Conta Completa (PDF)"
        self._fechar_janela_pix(1000)
        botao = em_aberto.get_by_role("button", name=re.compile("Pague sua conta"))
        if not self._talvez_clicar(botao, 8000):
            raise RuntimeError(f"não achei a conta de {rotulo_mes} (nem nas pagas, nem em aberto)")
        p.wait_for_timeout(1500)
        # O menu do "Pague sua conta" fica acima da tabela de contas pagas (que também tem
        # botões "Ver 2º via de conta"): usa o do menu, que é o primeiro visível na página
        no_menu = em_aberto.first.get_by_text(re.compile(r"Ver 2.? via de conta", re.I)).locator("visible=true")
        segundas_vias = no_menu if no_menu.count() else p.get_by_text(
            re.compile(r"Ver 2.? via de conta", re.I)).locator("visible=true")
        if not segundas_vias.count():
            raise RuntimeError(f"não achei a conta de {rotulo_mes} em aberto")
        segundas_vias.first.click(timeout=10000)
        return self._baixar_da_janela(
            lambda: p.get_by_role("button", name=re.compile(r"Gerar Conta Completa")).first.click(timeout=20000)
        )

    def situacao_do_mes(self, mes: str, uc: str) -> dict:
        """Lê na página "Débitos e 2ª via" se a conta do mês está paga ou em aberto.

        Devolve {"situacao": "paga"/"aberto"/"atraso", "vencimento": date|None,
        "paga_em": date|None, "valor": "R$ ..."|None}.
        """
        p = self.pagina
        ano, numero = mes.split("-")
        rotulo_mes = f"{MESES[int(numero) - 1]}/{ano}"  # "Nov/2026"
        padrao_mes = re.escape(rotulo_mes).replace("/", r"\/")
        self._ir_para_historico(uc)
        self._fechar_janela_pix(1000)

        def data(texto: str | None):
            if not texto:
                return None
            dia, mes_, ano_ = (int(x) for x in texto.split("/"))
            return date(ano_, mes_, dia)

        def valor(texto: str):
            achado = re.search(r"R\$\s*[\d.,]+", texto)
            return achado.group(0) if achado else None

        # Em aberto: a linha do mês com o botão "Pague sua conta"
        em_aberto = p.get_by_role("row", name=re.compile(padrao_mes, re.I)).filter(
            has=p.get_by_role("button", name=re.compile("Pague sua conta")))
        if em_aberto.count():
            texto = em_aberto.first.inner_text()
            datas = re.findall(r"\d{2}/\d{2}/\d{4}", texto)
            vencimento = data(datas[-1] if datas else None)
            situacao = "atraso" if vencimento and vencimento < date.today() else "aberto"
            if re.search(r"conta\s+m[ií]nima", texto, re.I):
                situacao = "minima"  # "Conta Mínima": não entra como pendência no ImovelConta
            return {"situacao": situacao, "vencimento": vencimento, "paga_em": None, "valor": valor(texto)}

        # Paga: a linha do mês em "Minhas contas pagas" (abre a lista se estiver fechada)
        paga = p.get_by_role("row", name=re.compile(rf"{padrao_mes}.*\bPago\b", re.I))
        try:
            paga.first.wait_for(state="visible", timeout=2000)
        except Exception:
            self._talvez_clicar(p.get_by_role("heading", name=re.compile("Minhas contas pagas")), 5000)
        try:
            paga.first.wait_for(state="visible", timeout=6000)
        except Exception:
            if not self._procurar_nas_paginas(paga, mes):  # mês antigo: nas outras páginas
                raise RuntimeError(f"não achei a conta de {rotulo_mes} (nem nas pagas, nem em aberto)") from None
        texto = paga.first.inner_text()
        achado = re.search(r"Pago\s+(\d{2}/\d{2}/\d{4})", texto)
        pago_em = achado.group(1) if achado else None
        # O vencimento, se a linha mostrar: a outra data da linha (que não é a do pagamento)
        outras = [d for d in re.findall(r"\d{2}/\d{2}/\d{4}", texto) if d != pago_em]
        return {"situacao": "paga", "vencimento": data(outras[-1] if outras else None), "paga_em": data(pago_em),
                "valor": valor(texto)}

    def fechar(self) -> None:
        try:
            self.contexto.close()
        finally:
            try:
                self._pw.stop()
            finally:
                self._vez.soltar()


def opcoes_das_ucs(config) -> tuple[set[str], list[str], list[str]]:
    """(ignorar, incluir, ucs) da parte [cpfl] do config.ini, só com os dígitos."""
    ignorar = {so_digitos(u) for u in config.get("cpfl", "ignorar", fallback="").split(",") if so_digitos(u)}
    incluir = [so_digitos(u) for u in config.get("cpfl", "incluir", fallback="").split(",") if so_digitos(u)]
    ucs_do_config = [so_digitos(u) for u in re.split(r"[,\n]", config.get("cpfl", "ucs", fallback="")) if so_digitos(u)]
    return ignorar, incluir, ucs_do_config


def encontrar_ucs(cpfl: "AgenciaCpfl", config, foto: bool = False) -> list[tuple[str, str, str]]:
    """As UCs para baixar ou conferir: a lista do site, completada pelo filtro com as do config.ini."""
    ignorar, incluir, ucs_do_config = opcoes_das_ucs(config)
    esperados = config.getint("cpfl", "titulares", fallback=0)
    listadas = cpfl.listar_ucs([], foto=foto, esperados=esperados)
    achadas = {uc for uc, _, _ in listadas}
    if not achadas:
        # lista vazia: um aviso pode ter ficado por cima. Fecha, recarrega e tenta mais uma vez
        print("\nA lista de unidades da RGE veio vazia. Vou fechar os avisos e tentar de novo.")
        cpfl._fechar_avisos()
        try:
            cpfl.pagina.reload(wait_until="domcontentloaded")
        except Exception:
            pass
        listadas = cpfl.listar_ucs([], foto=foto, esperados=esperados)
        achadas = {uc for uc, _, _ in listadas}
        if not achadas:
            print(f"  O que vi na tela da RGE: {cpfl.o_que_tem_na_tela()}")
    if ucs_do_config:
        # Usa a lista do site (rápido) e só procura pelo filtro as do config.ini que faltaram
        faltaram = [uc for uc in ucs_do_config if uc not in achadas]
        ucs = [item for item in listadas if item[0] in ucs_do_config]
        ucs += [(uc, "", "(não veio na lista do site: vou procurar pelo filtro)") for uc in faltaram]
        if faltaram:
            print(f"\nNão vieram na lista do site: {', '.join(uc_formatada(u) for u in faltaram)}"
                  " (vou procurar pelo filtro)")
    else:
        ucs = listadas + [(uc, "", "(não apareceu em nenhum titular)") for uc in incluir if uc not in achadas]
    ucs = [(uc, titular, rotulo) for uc, titular, rotulo in ucs if uc not in ignorar]
    ordem = {t: i for i, t in enumerate(dict.fromkeys(t for _, t, _ in ucs if t))}
    ucs.sort(key=lambda item: ordem.get(item[1], len(ordem)))  # agrupa por titular
    print(f"\n{len(ucs)} unidade(s) encontrada(s):")
    titular_anterior = None
    for uc, titular, rotulo in ucs:
        if titular != titular_anterior:
            print(f"  [{' '.join(titular.split()[1:]) or 'titular'}]")
            titular_anterior = titular
        print(f"    UC {uc}  {rotulo[:65]}")
    if len({t for _, t, _ in ucs}) <= 1:
        print("\nSó apareceu um titular. Se faltar algum, rode com --manual e troque o titular você mesma.")
    return ucs


def nome_do_apto(numero: str) -> str:
    """O apartamento no nome do PDF: o número do cadastro, e "Cnd" para o condomínio."""
    return "Cnd" if numero.strip().lower().startswith("cond") else numero


class Baixador:
    """Baixa os PDFs das contas de luz de um mês (no Chrome já aberto e com login).

    Usado pelo baixar_contas_cpfl.py e pelo menu (opção que baixa, confere e envia).
    """

    def __init__(self, config, mes: str, site=None):
        self.config, self.mes, self.site = config, mes, site
        self.pasta_mes = Path(config["geral"]["pasta"]) / mes
        self.registro = PASTA_SCRIPT / "baixados.txt"
        self.ja_baixados = ler_registro(self.registro)
        self.novos: list[tuple[Path, str]] = []
        self._anteriores: dict[str, list[str]] | None = None
        self._aptos: dict[str, str] | None = None

    def apto_da_uc(self, uc: str) -> str | None:
        """O número do apartamento da UC (pelo cadastro do ImovelConta; atual ou anterior)."""
        if self._aptos is None:
            self._aptos = {}
            try:
                self.site = self.site or conectar(self.config)
                for apto in self.site.apartamentos():
                    for campo in ("instalacao_rge", "instalacao_rge_anterior"):
                        numero_uc = re.sub(r"\D", "", apto.get(campo) or "")
                        if numero_uc:
                            self._aptos.setdefault(numero_uc, str(apto.get("numero")))
            except (SystemExit, RuntimeError, OSError) as falha:
                print(f"  ! Não consegui ver os apartamentos no ImovelConta ({falha}): o nome do PDF fica sem o apto")
        return self._aptos.get(re.sub(r"\D", "", uc))

    def arquivo_da_uc(self, uc: str) -> Path:
        """ "2026-12 - 101 - UC 123456789012.pdf" ("Cnd" no condomínio; sem o apto, se não estiver no cadastro).

        Se o PDF do mês já está na pasta com um dos nomes antigos, continua com ele: assim a
        conta não é baixada nem enviada de novo (os registros guardam o nome do arquivo)."""
        mes, pasta = self.mes, self.pasta_mes
        apto = self.apto_da_uc(uc)
        novo = pasta / nome_seguro(f"{mes} - {nome_do_apto(apto)} - UC {uc}.pdf" if apto else f"{mes} - UC {uc}.pdf")
        antigos = [pasta / f"UC {uc} - {mes}.pdf"]
        if apto:
            antigos.insert(0, pasta / nome_seguro(f"UC {uc} - {apto} - {mes}.pdf"))
        if not novo.exists():
            for antigo in antigos:
                if antigo.exists():
                    return antigo
        return novo

    def ucs_anteriores(self, uc: str) -> list[str]:
        """UC anterior cadastrada no ImovelConta (busca uma vez só, quando um PDF vem com outro número)."""
        if self._anteriores is None:
            print("\n  O PDF não tem a UC atual. Vou ver no ImovelConta se esta UC tem número anterior.")
            try:
                self.site = self.site or conectar(self.config)
                self._anteriores = self.site.ucs_anteriores()
            except (SystemExit, RuntimeError, OSError) as falha:
                print(f"  ! Não consegui ver as UCs anteriores no ImovelConta: {falha}")
                self._anteriores = {}
        return self._anteriores.get(uc, [])

    def baixar_ucs(self, cpfl, ucs) -> None:
        falharam = self.baixar_lista(cpfl, ucs)
        if falharam:
            print(f"\n== Tentando de novo {len(falharam)} unidade(s) que falharam")
            cpfl.pagina.wait_for_timeout(3000)
            self.baixar_lista(cpfl, falharam)

    def baixar_lista(self, cpfl, ucs) -> list[str]:
        mes, pasta_mes = self.mes, self.pasta_mes
        falharam = []
        for uc in ucs:
            chave = f"conta|{uc}|{mes}"
            destino = self.arquivo_da_uc(uc)
            if chave in self.ja_baixados and destino.exists():
                print(f"  UC {uc}: já baixada antes")
                continue
            try:
                try:
                    cpfl.escolher_uc(uc)
                    conteudo = cpfl.baixar_conta_do_mes(mes, uc)
                except SessaoCaiu:
                    print("\n  ! O site da CPFL desconectou. Entre de novo no Chrome; o script continua desta UC.")
                    cpfl.esperar_login()
                    cpfl.escolher_uc(uc)
                    conteudo = cpfl.baixar_conta_do_mes(mes, uc)
            except Exception as falha:
                mensagem = str(falha).splitlines()[0] if str(falha) else type(falha).__name__
                print(f"  ✗ UC {uc}: {mensagem}{cpfl.salvar_erro(f'UC {uc} - {mes}')}")
                falharam.append(uc)
                continue
            e_da_uc, e_do_mes = conferir_pdf(conteudo, uc, mes)
            if e_da_uc is False and self.ucs_anteriores(uc):
                e_da_uc, e_do_mes = conferir_pdf(conteudo, uc, mes, self.ucs_anteriores(uc))
            if e_da_uc is False:
                print(f"  ✗ UC {uc}: o PDF baixado é de outra UC (nem a atual nem a anterior); não salvei")
                falharam.append(uc)
                continue
            pasta_mes.mkdir(parents=True, exist_ok=True)
            destino.write_bytes(conteudo)
            anotar(self.registro, chave)
            self.ja_baixados.add(chave)
            self.novos.append((destino, mes))
            aviso = "  (atenção: não achei o mês no PDF; confira)" if e_do_mes is False else ""
            print(f"  ✓ UC {uc}: salvo como {destino.name}{aviso}")
            time.sleep(2)  # uma pausa entre as unidades
        return falharam

    def enviar(self) -> None:
        """Manda ao ImovelConta os PDFs do mês que ainda não foram (os novos e os que já estavam na pasta)."""
        todos = {str(a): (a, m) for a, m in arquivos_da_pasta(self.config, self.mes)}
        todos.update({str(a): (a, m) for a, m in self.novos})
        enviar(self.config, list(todos.values()), self.site)


def main() -> None:
    parser = argparse.ArgumentParser(description="Baixa as contas de luz de todas as UCs na Agência Virtual da CPFL.")
    parser.add_argument("--mes", help="mês de consumo, AAAA-MM (padrão: o mês passado)")
    parser.add_argument("--enviar", action="store_true", help="envia as contas ao ImovelConta")
    parser.add_argument("--listar", action="store_true", help="só mostra as UCs que o login acessa")
    parser.add_argument("--manual", action="store_true", help="você troca o titular na tela; o script baixa as UCs de cada um")
    args = parser.parse_args()

    mes = args.mes or mes_anterior(date.today())
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", mes):
        raise SystemExit("Use o mês no formato AAAA-MM, por exemplo 2026-11.")

    arquivo_config = PASTA_SCRIPT / "config.ini"
    if not arquivo_config.exists():
        raise SystemExit("Falta o config.ini. Copie o config.exemplo.ini para config.ini e preencha.")
    config = configparser.ConfigParser(interpolation=None)
    config.read(arquivo_config, encoding="utf-8")
    ignorar, _, _ = opcoes_das_ucs(config)

    baixador = Baixador(config, mes)
    baixar_ucs = baixador.baixar_ucs

    cpfl = AgenciaCpfl(PASTA_SCRIPT / "erros")
    try:
        cpfl.esperar_login()

        if args.manual:
            # Modo manual: você escolhe o titular na tela; o script baixa as UCs dele
            while True:
                cpfl.pagina.goto(SELECIONAR, wait_until="domcontentloaded")
                cpfl.pagina.wait_for_timeout(3000)
                print()
                resposta = input(
                    'No Chrome, escolha o titular em "Selecione o cliente (TITULAR)", espere as UCs\n'
                    "aparecerem e aperte Enter aqui (ou digite fim e Enter para terminar): "
                ).strip().lower()
                if resposta == "fim":
                    break
                cpfl.modo_manual = True
                desta = [uc for uc in cpfl._carregar_lista_toda() if uc not in ignorar]
                # Guarda o titular que você escolheu: se o site voltar para outro, o script tenta
                # escolher este de novo (e, se não conseguir, pede para você)
                try:
                    atual = " ".join(cpfl._titular_atual().split())
                except Exception:
                    atual = ""
                cpfl.titular_de = {uc: atual for uc in desta} if re.match(r"\d{6,}", atual) else {}
                print(f"{len(desta)} unidade(s) deste titular: {', '.join(desta) or 'nenhuma'}")
                print(f"== Baixando as contas de {mes}")
                baixar_ucs(cpfl, desta)
        else:
            ucs = encontrar_ucs(cpfl, config, foto=args.listar)
            if args.listar:
                return  # só listar: não baixa nem envia

            print(f"\n== Baixando as contas de {mes}")
            baixar_ucs(cpfl, [uc for uc, _, _ in ucs])
    finally:
        cpfl.fechar()

    print(f"\n{len(baixador.novos)} conta(s) nova(s) em {baixador.pasta_mes}")
    if args.enviar:
        baixador.enviar()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\nCancelado.")
