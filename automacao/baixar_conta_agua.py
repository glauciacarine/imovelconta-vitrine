"""Baixa a conta de água do mês na área do cliente da CORSAN.

Uso (na pasta deste script, com o ambiente do Python ativado):
    python baixar_conta_agua.py                 baixa a conta do mês passado
    python baixar_conta_agua.py --mes 2026-11   baixa a conta de um mês
    python baixar_conta_agua.py --enviar        também manda a conta ao ImovelConta (fica aguardando a sua aprovação)
                                                e manda se ela está paga

O mês é o que aparece no cartão do histórico do site (ex.: "NOVEMBRO/26").

Como funciona:
1. O script abre o Chrome na área do cliente da CORSAN. VOCÊ faz o login: CPF/CNPJ
   e matrícula, depois login e senha, e o código de verificação que chega por e-mail.
   O script espera.
2. Depois do login, ele abre "2ª Via da Fatura". Se o mês está em "Faturas em aberto",
   usa esse cartão (o PDF vem do botão "EMITIR 2ª VIA"). Se não, abre o histórico de
   faturas, acha o cartão do mês e baixa o PDF.
3. Salva como "Agua - 2026-11.pdf" direto na pasta e anota no baixados.txt.
   Se você apagar o PDF, ele baixa de novo. Se o PDF já existe, ele só confere a situação.
4. Mostra a situação do cartão (PAGA, EM ABERTO ou EM ATRASO).
5. Com --enviar: o ImovelConta lê o PDF e calcula a divisão entre os apartamentos; o
   script mostra tudo e manda a conta, que fica aguardando a sua aprovação em Contas do mês
   (a fatura de novembro entra na cobrança de dezembro). Depois manda a situação, que aparece
   como selo na conta de água.

O Chrome usa um perfil próprio (pasta perfil-corsan): o site pode lembrar o login e,
nos próximos meses, nem pedir o código de novo.

No config.ini, na parte [corsan], a linha "pasta" diz onde salvar. Sem ela, o script
salva em "contasCORSAN", ao lado da pasta das contas de luz.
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
from buscar_contas_luz import NOMES_SITUACAO, PASTA_SCRIPT, anotar, conectar, enviar_situacoes, ler_registro, mes_anterior

ENTRAR = "https://cliente.corsan.com.br/entrar"
HOME = "https://cliente.corsan.com.br/home"
MESES = ["JANEIRO", "FEVEREIRO", "MARÇO", "ABRIL", "MAIO", "JUNHO", "JULHO",
         "AGOSTO", "SETEMBRO", "OUTUBRO", "NOVEMBRO", "DEZEMBRO"]
ESPERA_LOGIN_MIN = 15
SEGUNDA_VIA = re.compile(r"2?\s*ª\s*Via da Fatura|2.? via da fatura", re.I)


def mes_seguinte(mes: str) -> str:
    ano, numero = (int(x) for x in mes.split("-"))
    return f"{ano + 1}-01" if numero == 12 else f"{ano}-{numero + 1:02d}"


def mes_por_extenso(mes: str) -> str:
    ano, numero = mes.split("-")
    return f"{MESES[int(numero) - 1].lower()}/{ano}"


def reais(valor) -> str:
    if valor is None:
        return "-"
    return "R$ " + f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def lancar_no_imovelconta(site, arquivo: Path, mes: str) -> None:
    """Lê o PDF no ImovelConta, mostra a divisão e deixa a conta aguardando a sua aprovação no site."""
    print(f"\n== Mandando a conta de água para o ImovelConta")
    try:
        leitura = site.ler_agua(arquivo)
    except RuntimeError as falha:
        print(f"  ✗ O ImovelConta não conseguiu ler o PDF: {falha}")
        return
    referencia = leitura.get("referencia_sugerida") or mes_seguinte(mes)
    fatura = leitura.get("referencia_fatura") or mes
    print(f"  Fatura da CORSAN de {mes_por_extenso(fatura)} → entra na cobrança de {mes_por_extenso(referencia)}")
    print(f"  Total {reais(leitura.get('total'))} · serviço básico (taxa) {reais(leitura.get('taxa'))}"
          f" · vencimento da CORSAN {leitura.get('vencimento') or '-'}")
    for parte in leitura.get("divisao", []):
        moradores = parte.get("qtd_moradores")
        moradores = f"{moradores:g} morador(es)" if moradores else "sem moradores"
        print(f"    Apto {parte['apartamento_numero']:<5} {moradores:<16} {reais(parte['valor'])}")
    for aviso in leitura.get("avisos", []):
        print(f"  ! {aviso}")
    if fatura != mes:
        print(f"  ! Atenção: o PDF é da fatura de {mes_por_extenso(fatura)}, e não de {mes_por_extenso(mes)}.")
    if anexar_se_ja_lancada(site, arquivo, referencia):
        return
    if leitura.get("total") is None or leitura.get("taxa") is None:
        print("  ✗ Faltou ler o total ou a taxa: lance esta conta pela tela Contas do mês.")
        return
    try:
        site.agua_para_aprovar(arquivo)
        print(f"  ✓ Conta de água da cobrança de {mes_por_extenso(referencia)} aguardando a sua aprovação: "
              "confira e aprove em Contas do mês, no site.")
    except RuntimeError as falha:
        if "aguardando" in str(falha):
            print(f"  A conta de água de {mes_por_extenso(referencia)} já estava aguardando a sua aprovação no site.")
        elif "já foi lançada" in str(falha):
            anexar_se_ja_lancada(site, arquivo, referencia)
        else:
            print(f"  ✗ Não consegui mandar a conta de água: {falha}")


def anexar_se_ja_lancada(site, arquivo: Path, referencia: str) -> bool:
    """Se a conta de água desta cobrança já está no ImovelConta (ex.: veio da planilha), manda só o PDF.

    Devolve True se a conta já estava lançada (com o PDF anexado agora ou antes).
    """
    try:
        site.anexar_pdf_agua(arquivo, referencia)
        print(f"  ✓ A conta de {mes_por_extenso(referencia)} já estava lançada: anexei o PDF a ela "
              "(valores e cobranças não mudaram)")
        return True
    except RuntimeError as falha:
        if "já tem o PDF" in str(falha):
            print(f"  A conta de água de {mes_por_extenso(referencia)} já estava lançada no ImovelConta, com o PDF.")
            return True
        if "ainda não foi lançada" in str(falha):
            return False  # segue para lançar
        print(f"  ✗ Não consegui anexar o PDF: {falha}")
        return True


def mes_no_pdf(conteudo: bytes, mes: str) -> bool | None:
    """True/False se achou (ou não) o mês no texto do PDF; None se não deu para ler."""
    try:
        from pypdf import PdfReader
        texto = " ".join((pagina.extract_text() or "") for pagina in PdfReader(io.BytesIO(conteudo)).pages)
    except Exception:
        return None
    ano, numero = mes.split("-")
    nome = MESES[int(numero) - 1]
    padroes = [f"{numero}/{ano}", f"{numero}/{ano[2:]}", f"{nome}/{ano}", f"{nome}/{ano[2:]}",
               f"{nome.capitalize()}/{ano}", f"{nome} DE {ano}"]
    texto_maiusculo = texto.upper()
    return any(p.upper() in texto_maiusculo for p in padroes)


class AreaCorsan:
    """Conversa com a área do cliente pelo Chrome. O login é sempre feito por você."""

    def __init__(self, pasta_erros: Path):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            raise SystemExit("Falta o Playwright. Rode uma vez:  pip install playwright") from None
        self.pasta_erros = pasta_erros
        self._pw = sync_playwright().start()
        opcoes = dict(
            user_data_dir=str(PASTA_SCRIPT / "perfil-corsan"),
            channel="chrome",
            headless=False,
            accept_downloads=True,
            locale="pt-BR",
            viewport=None,
        )
        try:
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

    def _talvez_clicar(self, alvo, espera_ms: int = 3000) -> bool:
        try:
            alvo.first.wait_for(state="visible", timeout=espera_ms)
            alvo.first.click()
            return True
        except Exception:
            return False

    def _fechar_cookies(self) -> None:
        """Os cookies e qualquer outro aviso novo por cima da página."""
        p = self.pagina
        self._talvez_clicar(p.get_by_role("button", name=re.compile(r"REJEITAR COOKIES|Rejeitar Todos", re.I)), 2000)
        for titulo in fechar_janelas(p):
            print(f"  (fechei um aviso da CORSAN: {titulo})")

    def salvar_erro(self, nome: str) -> str:
        self.pasta_erros.mkdir(parents=True, exist_ok=True)
        try:
            self.pagina.screenshot(path=str(self.pasta_erros / f"{nome}.png"), full_page=True)
            return f" (veja a imagem erros\\{nome}.png)"
        except Exception:
            return ""

    def _logado(self) -> bool:
        try:
            alvo = self.pagina.get_by_text(SEGUNDA_VIA).locator("visible=true")
            return alvo.count() > 0
        except Exception:
            return False

    def esperar_login(self) -> None:
        p = self.pagina
        try:
            p.goto(HOME, wait_until="domcontentloaded", timeout=60000)
        except Exception:
            pass
        p.wait_for_timeout(5000)
        self._fechar_cookies()
        if self._logado():
            print("Login já estava feito (o site lembrou).")
            return
        if "entrar" not in p.url:
            try:
                p.goto(ENTRAR, wait_until="domcontentloaded", timeout=60000)
            except Exception:
                pass
        self._fechar_cookies()
        print()
        print("==> No Chrome que abriu, faça o login:")
        print("    1. CPF/CNPJ e matrícula > Entrar")
        print("    2. Login e senha > Entrar")
        print("    3. O código de verificação que chega no seu e-mail > Verificar código")
        print("    O script continua sozinho quando aparecer a página inicial.")
        print(f"    (Ele espera até {ESPERA_LOGIN_MIN} minutos. Não feche a janela.)")
        limite = time.time() + ESPERA_LOGIN_MIN * 60
        while time.time() < limite:
            p.wait_for_timeout(2000)
            if self._logado():
                print("Login feito!")
                return
        raise SystemExit("O login não foi feito a tempo. Rode de novo.")

    def _abrir_segunda_via(self) -> None:
        """Abre "2ª Via da Fatura": a página mostra primeiro as faturas EM ABERTO."""
        p = self.pagina
        if not self._logado():
            p.goto(HOME, wait_until="domcontentloaded", timeout=60000)
            p.get_by_text(SEGUNDA_VIA).locator("visible=true").first.wait_for(timeout=40000)
        self._fechar_cookies()
        try:
            p.get_by_text(SEGUNDA_VIA).locator("visible=true").first.click(timeout=20000)
        except Exception:
            self._fechar_cookies()  # um aviso por cima: fecha e tenta de novo
            try:
                p.get_by_text(SEGUNDA_VIA).locator("visible=true").first.click(timeout=20000)
            except Exception:
                print(f"  O que vi na tela da CORSAN: {o_que_tem_na_tela(p)}")
                raise RuntimeError('não achei o botão "2ª Via da Fatura" na CORSAN') from None
        p.wait_for_timeout(4000)  # a página monta os cartões das faturas em aberto
        self._fechar_cookies()

    def _cartao_em_aberto(self, rotulo: str):
        """O cartão do mês em "Faturas em aberto" (ainda não está no histórico), ou None.

        Pega o menor bloco da página que tem o mês e o vencimento: é o cartão da fatura.
        """
        p = self.pagina
        mes_rotulo = re.compile(re.escape(rotulo), re.I)
        try:
            p.get_by_text(mes_rotulo).locator("visible=true").first.wait_for(timeout=8000)
        except Exception:
            return None
        blocos = (p.locator("p-card, mat-card, article, section, div")
                  .filter(has_text=mes_rotulo).filter(has_text=re.compile(r"VENCIMENTO", re.I)))
        melhor, tamanho = None, None
        for i in range(min(blocos.count(), 80)):
            bloco = blocos.nth(i)
            try:
                if not bloco.is_visible():
                    continue
                texto = bloco.inner_text()
            except Exception:
                continue
            if tamanho is None or len(texto) < tamanho:
                melhor, tamanho = bloco, len(texto)
        return melhor

    def _rotulos_visiveis(self) -> str:
        """Os nomes dos botões, links e abas que estão na tela (sem números, para não mostrar dados)."""
        try:
            textos = self.pagina.locator("button, a, [role=tab], [role=button]").evaluate_all(
                "els => els.filter(e => e.offsetParent !== null).map(e => (e.innerText || '').trim())")
        except Exception:
            return "(não consegui ler)"
        vistos = []
        for texto in textos:
            texto = " ".join(texto.split())
            if texto and len(texto) <= 40 and not re.search(r"\d", texto) and texto not in vistos:
                vistos.append(texto)
        return " | ".join(vistos) or "(nenhum)"

    def _abrir_historico(self) -> None:
        """Abre o histórico de faturas (onde ficam as pagas). O nome do botão muda conforme a página."""
        p = self.pagina
        nome = re.compile(r"hist[óo]rico|faturas pagas|faturas anteriores|todas as faturas|ver faturas", re.I)
        alvo = p.locator("button, a, [role=tab], [role=button]").filter(has_text=nome).locator("visible=true")
        try:
            alvo.first.wait_for(timeout=40000)
        except Exception:
            self._fechar_cookies()
        try:
            alvo.first.wait_for(timeout=10000)
        except Exception:
            print(f"  O que vi na tela da CORSAN: {o_que_tem_na_tela(p)}")
            raise RuntimeError("não achei o botão do histórico de faturas na página da CORSAN")
        alvo.first.click()
        p.locator("p-card").first.wait_for(timeout=40000)
        p.wait_for_timeout(2000)  # termina de montar os cartões

    def _cartao_do_mes(self, mes: str):
        """Procura o mês primeiro em "Faturas em aberto" e, se não estiver lá, no histórico.

        Devolve (cartão, rótulo, em_aberto)."""
        p = self.pagina
        ano, numero = mes.split("-")
        rotulo = f"{MESES[int(numero) - 1]}/{ano[2:]}"  # "NOVEMBRO/26"
        self._abrir_segunda_via()
        aberto = self._cartao_em_aberto(rotulo)
        if aberto is not None:
            return aberto, rotulo, True
        self._abrir_historico()
        cartao = p.locator("p-card").filter(has_text=re.compile(re.escape(rotulo), re.I))
        for _ in range(8):
            if cartao.count():
                return cartao.first, rotulo, False
            # o histórico pode carregar mais cartões ao rolar ou com "ver mais"
            p.mouse.wheel(0, 2500)
            self._talvez_clicar(p.get_by_text(re.compile(r"ver mais|carregar mais|mostrar mais", re.I)), 500)
            p.wait_for_timeout(1200)
        raise RuntimeError(f"não achei a conta de {rotulo} no histórico")

    def situacao_do_mes(self, mes: str) -> dict:
        """O que o cartão do mês mostra: PAGA, EM ABERTO ou EM ATRASO, o valor e o vencimento."""
        cartao, _, _ = self._cartao_do_mes(mes)
        texto = " ".join(cartao.inner_text().split()).upper()
        if "ATRASO" in texto:
            situacao = "atraso"
        elif "ABERTO" in texto:
            situacao = "aberto"
        elif re.search(r"\bPAGA\b", texto):
            situacao = "paga"
        else:
            raise RuntimeError("não entendi a situação do cartão (nem PAGA, nem EM ABERTO, nem EM ATRASO)")
        vencimento = None
        achado = re.search(r"VENCIMENTO:?\s*(\d{2})/(\d{2})/(\d{4})", texto)
        if achado:
            dia, mes_, ano = (int(x) for x in achado.groups())
            vencimento = date(ano, mes_, dia)
        if situacao == "aberto" and vencimento and vencimento < date.today():
            situacao = "atraso"
        valor = re.search(r"R\$\s*[\d.,]+", texto)
        return {"situacao": situacao, "vencimento": vencimento, "valor": valor.group(0) if valor else None}

    def baixar_conta_do_mes(self, mes: str) -> bytes:
        p = self.pagina
        cartao, rotulo, em_aberto = self._cartao_do_mes(mes)
        cartao.scroll_into_view_if_needed(timeout=10000)
        if em_aberto:
            # no cartão em aberto o 1º botão é o do Pix: o PDF vem de "EMITIR 2ª VIA"
            botao = cartao.get_by_role("button", name=re.compile(r"EMITIR|2\s*.?\s*VIA|PDF|BAIXAR", re.I)).first
        else:
            botao = cartao.get_by_role("button").first

        # Na gravação o botão baixa o PDF direto. Se abrir uma janela com o PDF,
        # o script pega o PDF que chegar.
        achado: dict[str, bytes] = {}

        def guardar_resposta(resposta):
            try:
                if "pdf" in (resposta.headers.get("content-type") or "").lower() and "pdf" not in achado:
                    corpo = resposta.body()
                    if corpo.startswith(b"%PDF"):
                        achado["pdf"] = corpo
            except Exception:
                pass

        self.contexto.on("response", guardar_resposta)
        try:
            with p.expect_download(timeout=60000) as baixando:
                botao.click(timeout=15000)
            caminho = baixando.value.path()
            conteudo = Path(caminho).read_bytes() if caminho else b""
            if conteudo.startswith(b"%PDF"):
                return conteudo
        except Exception:
            limite = time.time() + 30
            while time.time() < limite and "pdf" not in achado:
                p.wait_for_timeout(1000)
        finally:
            self.contexto.remove_listener("response", guardar_resposta)
        if "pdf" in achado:
            return achado["pdf"]
        raise RuntimeError(f"o botão da conta de {rotulo} não entregou o PDF")

    def fechar(self) -> None:
        try:
            self.contexto.close()
        finally:
            self._pw.stop()


def main() -> None:
    parser = argparse.ArgumentParser(description="Baixa a conta de água do mês na área do cliente da CORSAN.")
    parser.add_argument("--mes", help="mês da conta, AAAA-MM (padrão: o mês passado)")
    parser.add_argument("--enviar", action="store_true", help="manda a situação (paga ou não) ao ImovelConta")
    args = parser.parse_args()

    mes = args.mes or mes_anterior(date.today())
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", mes):
        raise SystemExit("Use o mês no formato AAAA-MM, por exemplo 2026-11.")

    arquivo_config = PASTA_SCRIPT / "config.ini"
    if not arquivo_config.exists():
        raise SystemExit("Falta o config.ini. Copie o config.exemplo.ini para config.ini e preencha.")
    config = configparser.ConfigParser(interpolation=None)
    config.read(arquivo_config, encoding="utf-8")
    if not agua_do_mes(config, mes, enviar=args.enviar):
        sys.exit(1)


def agua_do_mes(config, mes: str, enviar: bool = True, site=None) -> bool:
    """Baixa a conta de água do mês, lê a situação na CORSAN e (com enviar) manda ao ImovelConta para aprovação.

    Usado pelo baixar_conta_agua.py e pelo menu. Devolve False se não conseguiu ler a situação.
    """
    pasta_luz = Path(config.get("geral", "pasta", fallback=str(PASTA_SCRIPT / "contas")))
    pasta = Path(config.get("corsan", "pasta", fallback=str(pasta_luz.parent / "contasCORSAN")))
    destino = pasta / f"Agua - {mes}.pdf"  # direto na pasta, sem subpasta do mês

    registro = PASTA_SCRIPT / "baixados.txt"
    chave = f"agua|{mes}"
    ja_tem = chave in ler_registro(registro) and destino.exists()

    corsan = AreaCorsan(PASTA_SCRIPT / "erros")
    conteudo, situacao = None, None
    try:
        corsan.esperar_login()
        print(f"\n== Conta de água de {mes}")
        for tentativa in range(2):
            try:
                situacao = corsan.situacao_do_mes(mes)
                if not ja_tem:
                    conteudo = corsan.baixar_conta_do_mes(mes)
                break
            except Exception as falha:
                mensagem = str(falha).splitlines()[0] if str(falha) else type(falha).__name__
                if tentativa == 1:
                    print(f"  ✗ {mensagem}{corsan.salvar_erro(f'Agua - {mes}')}")
                else:
                    corsan.pagina.wait_for_timeout(3000)
    finally:
        corsan.fechar()

    if situacao:
        vence = f", vence {situacao['vencimento']:%d/%m/%Y}" if situacao["vencimento"] else ""
        valor = f" ({situacao['valor']})" if situacao["valor"] else ""
        print(f"  {'✓' if situacao['situacao'] == 'paga' else '!'} Situação na CORSAN: "
              f"{NOMES_SITUACAO[situacao['situacao']]}{vence}{valor}")

    if ja_tem:
        print(f"  O PDF já estava baixado: {destino}")
    elif conteudo is not None:
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(conteudo)
        anotar(registro, chave)
        aviso = "  (atenção: não achei o mês no PDF; confira)" if mes_no_pdf(conteudo, mes) is False else ""
        print(f"  ✓ PDF salvo em {destino}{aviso}")

    if enviar and (destino.exists() or situacao):
        site = site or conectar(config)
        if destino.exists():
            lancar_no_imovelconta(site, destino, mes)
        if situacao:
            enviar_situacoes(config, [{
                "tipo": "agua", "referencia": mes, "situacao": situacao["situacao"],
                "vencimento": situacao["vencimento"], "paga_em": None,
            }], site=site)
    return situacao is not None


def conferir_uma_agua(config, mes: str, site=None) -> bool:
    """Só confere na CORSAN se a conta de água do mês está paga e atualiza o ImovelConta.

    Não baixa nem envia o PDF (a conta já precisa estar lançada). Devolve False se não conseguiu ler.
    """
    corsan = AreaCorsan(PASTA_SCRIPT / "erros")
    situacao = None
    try:
        corsan.esperar_login()
        print(f"\n== Conferindo a conta de água de {mes}")
        for tentativa in range(2):
            try:
                situacao = corsan.situacao_do_mes(mes)
                break
            except Exception as falha:
                mensagem = str(falha).splitlines()[0] if str(falha) else type(falha).__name__
                if tentativa == 1:
                    print(f"  ✗ {mensagem}{corsan.salvar_erro(f'Agua - {mes}')}")
                else:
                    corsan.pagina.wait_for_timeout(3000)
    finally:
        corsan.fechar()

    if not situacao:
        return False
    vence = f", vence {situacao['vencimento']:%d/%m/%Y}" if situacao["vencimento"] else ""
    valor = f" ({situacao['valor']})" if situacao["valor"] else ""
    print(f"  {'✓' if situacao['situacao'] == 'paga' else '!'} Situação na CORSAN: "
          f"{NOMES_SITUACAO[situacao['situacao']]}{vence}{valor}")
    enviar_situacoes(config, [{
        "tipo": "agua", "referencia": mes, "situacao": situacao["situacao"],
        "vencimento": situacao["vencimento"], "paga_em": None,
    }], site=site or conectar(config))
    return True


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\nCancelado.")
