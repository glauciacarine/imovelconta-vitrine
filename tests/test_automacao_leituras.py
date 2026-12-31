"""Automação da luz e da água: o que ela lê dos sites, dos PDFs e dos e-mails, e o que manda ao ImovelConta.

Nenhum teste abre o Chrome nem usa a internet: as telas e o ImovelConta são de mentira.
"""

import configparser
import sys
from datetime import date, timedelta
from email.message import EmailMessage
from pathlib import Path

import pypdf
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "automacao"))

import avisos  # noqa: E402
import baixar_conta_agua as agua  # noqa: E402
import baixar_contas_cpfl as luz  # noqa: E402
import buscar_contas_luz as busca  # noqa: E402
import conferir_contas_cpfl as conferir  # noqa: E402

UC, UC_ANTIGA, OUTRA = "111111111111", "222222222222", "333333333333"
MES = "2026-11"


@pytest.fixture
def texto_do_pdf(monkeypatch):
    """Faz qualquer PDF ter o texto escolhido (ou dar erro ao abrir)."""
    def usar(texto):
        class Leitor:
            is_encrypted = False

            def __init__(self, _arquivo):
                if texto is None:
                    raise ValueError("PDF danificado")
                self.pages = [self]

            def extract_text(self):
                return texto
        monkeypatch.setattr(pypdf, "PdfReader", Leitor)
    return usar


# ---------- O PDF é mesmo da conta pedida? ----------

@pytest.mark.parametrize("texto, esperado", [
    ("UC 111.111.111.111 Referência 11/2026", (True, True)),
    ("UC 111111111111 NOV/2026", (True, True)),
    ("UC 222.222.222.222 11/2026", (True, True)),  # o número antigo da mesma unidade também vale
    ("UC 333.333.333.333 11/2026", (False, True)),
    ("UC 111.111.111.111 Referência 10/2026", (True, False)),
    ("   ", (None, None)),  # PDF só com imagem: não dá para saber
    (None, (None, None)),  # PDF danificado
])
def test_confere_a_uc_e_o_mes_do_pdf_da_luz(texto_do_pdf, texto, esperado):
    texto_do_pdf(texto)
    assert luz.conferir_pdf(b"", UC, MES, anteriores=[UC_ANTIGA]) == esperado


@pytest.mark.parametrize("texto, esperado", [
    ("Referência 11/2026", True), ("NOVEMBRO/2026", True), ("novembro de 2026", True),
    ("Referência 10/2026", False), (None, None),
])
def test_confere_o_mes_do_pdf_da_agua(texto_do_pdf, texto, esperado):
    texto_do_pdf(texto)
    assert agua.mes_no_pdf(b"", MES) is esperado


def test_meses_e_valores():
    assert agua.mes_seguinte("2026-12") == "2027-01" and agua.mes_seguinte("2026-09") == "2026-10"
    assert busca.mes_anterior(date(2027, 1, 14)) == "2026-12"
    assert agua.reais(1234.5) == "R$ 1.234,50" and agua.reais(None) == "-"  # sempre com os centavos


# ---------- Situação na CORSAN ----------

class Cartao:
    def __init__(self, texto):
        self.texto = texto

    def inner_text(self):
        return self.texto


def situacao_da_agua(texto):
    area = object.__new__(agua.AreaCorsan)  # sem abrir o Chrome
    area._cartao_do_mes = lambda _mes: (Cartao(texto), "Novembro/2026", False)
    return area.situacao_do_mes(MES)


def test_situacao_da_agua_paga_aberta_e_atrasada():
    amanha, ontem = date.today() + timedelta(days=1), date.today() - timedelta(days=1)
    assert situacao_da_agua("Novembro/2026\nPaga\nR$ 1.234,56\nVencimento: 10/12/2026") == {
        "situacao": "paga", "vencimento": date(2026, 12, 10), "valor": "R$ 1.234,56"}
    assert situacao_da_agua(f"EM ABERTO Vencimento: {amanha:%d/%m/%Y}")["situacao"] == "aberto"
    assert situacao_da_agua(f"EM ABERTO Vencimento: {ontem:%d/%m/%Y}")["situacao"] == "atraso"
    assert situacao_da_agua("Em atraso R$ 10,00")["situacao"] == "atraso"


def test_situacao_da_agua_que_nao_entende_nao_inventa():
    with pytest.raises(RuntimeError, match="não entendi a situação"):
        situacao_da_agua("Em análise")


# ---------- Conferência da luz ----------

class CpflFalsa:
    def __init__(self, respostas):
        self.respostas = {uc: list(r) for uc, r in respostas.items()}
        self.logins = 0
        self.pagina = self

    def wait_for_timeout(self, _ms):
        pass

    def esperar_login(self):
        self.logins += 1

    def escolher_uc(self, _uc):
        pass

    def salvar_erro(self, _nome):
        return ""

    def situacao_do_mes(self, _mes, uc):
        resposta = self.respostas[uc].pop(0)
        if isinstance(resposta, Exception):
            raise resposta
        return resposta


PAGA = {"situacao": "paga", "vencimento": None, "paga_em": date(2026, 12, 3), "valor": "R$ 123,45"}


def test_se_o_site_desconecta_pede_o_login_e_continua_da_mesma_uc(capsys):
    cpfl = CpflFalsa({UC: [luz.SessaoCaiu("caiu"), PAGA], OUTRA: [PAGA]})
    resultados = conferir.conferir_do_mes(cpfl, MES, [UC, OUTRA])
    assert [r["uc"] for r in resultados] == [UC, OUTRA] and cpfl.logins == 1
    enviar = conferir.situacoes_para_enviar(MES, resultados)
    assert enviar[0] == {"tipo": "energia", "referencia": MES, "instalacao": UC, **PAGA}


def test_uc_que_falha_nao_impede_as_outras_nem_vira_resultado(capsys):
    falhas = [RuntimeError("não achei a conta")] * 5
    resultados = conferir.conferir_do_mes(CpflFalsa({UC: falhas, OUTRA: [PAGA]}), MES, [UC, OUTRA])
    assert [r["uc"] for r in resultados] == [OUTRA]


# ---------- E-mail da distribuidora ----------

def test_le_o_email_e_so_aceita_pdf_de_verdade():
    mensagem = EmailMessage()
    mensagem.set_content("Sua conta chegou")
    mensagem.add_alternative(
        '<p>Número da UC: 111.111.111-111</p><p>Mês de referência: 9/2026</p><p>Data de vencimento: 20/10/2026</p>'
        '<a href="https://exemplo.com/outro">Fale conosco</a><a href="https://exemplo.com/conta">Acesse sua conta</a>',
        subtype="html")
    mensagem.add_attachment(b"%PDF-1.4 conta", maintype="application", subtype="pdf", filename="conta.pdf")
    mensagem.add_attachment(b"MZ programa", maintype="application", subtype="pdf", filename="falso.pdf")
    assert busca.dados_do_email(mensagem) == {
        "link": "https://exemplo.com/conta", "uc": UC, "mes": "2026-09", "vencimento": "20/10/2026"}
    assert busca.pdfs_do_email(mensagem) == [("conta.pdf", b"%PDF-1.4 conta")]


# ---------- Envio ao ImovelConta ----------

class SiteFalso:
    def __init__(self, **respostas):
        self.respostas, self.chamadas = respostas, []

    def __getattr__(self, nome):
        def chamar(*dados):
            self.chamadas.append(nome)
            resposta = self.respostas.get(nome, {})
            if isinstance(resposta, Exception):
                raise resposta
            return resposta
        return chamar


@pytest.mark.parametrize("resposta, fica_anotada", [
    ({"apartamento_numero": "101"}, True),
    (RuntimeError("o apartamento 101 já tem conta de luz neste mês"), True),
    (RuntimeError("site fora do ar"), False),  # falhou: tenta de novo na próxima vez
])
def test_conta_de_luz_so_e_anotada_quando_chegou(monkeypatch, tmp_path, resposta, fica_anotada):
    monkeypatch.setattr(busca, "PASTA_SCRIPT", tmp_path)
    site, arquivo = SiteFalso(enviar_luz=resposta), tmp_path / "conta.pdf"
    busca.enviar(None, [(arquivo, MES)], site=site)
    busca.enviar(None, [(arquivo, MES)], site=site)
    assert site.chamadas.count("enviar_luz") == (1 if fica_anotada else 2)


LEITURA = {"referencia_sugerida": "2026-12", "referencia_fatura": MES, "total": 500.0, "taxa": 100.0}
NAO_LANCADA = RuntimeError("A conta de água da cobrança de 12/2026 ainda não foi lançada.")


@pytest.mark.parametrize("anexar, leitura, esperado", [
    (NAO_LANCADA, LEITURA, ["ler_agua", "anexar_pdf_agua", "agua_para_aprovar"]),  # nova: só para aprovar
    ({}, LEITURA, ["ler_agua", "anexar_pdf_agua"]),  # já lançada sem PDF: só anexa
    (NAO_LANCADA, {**LEITURA, "total": None}, ["ler_agua", "anexar_pdf_agua"]),  # leitura incompleta: não manda
])
def test_agua_nunca_e_lancada_direto(tmp_path, anexar, leitura, esperado):
    site = SiteFalso(ler_agua=leitura, anexar_pdf_agua=anexar)
    agua.lancar_no_imovelconta(site, tmp_path / "Agua.pdf", MES)
    assert site.chamadas == esperado  # "lancar_agua" nunca aparece: quem lança é a aprovação no site


def test_ucs_do_config_so_com_os_digitos():
    config = configparser.ConfigParser()
    config.read_string("[cpfl]\nignorar = 111.111.111-111, \nucs = 222.222.222-222,333333333333\n")
    assert luz.opcoes_das_ucs(config) == ({UC}, [], [UC_ANTIGA, OUTRA])


# ---------- Avisos dos sites ----------

def botao(texto="", rotulo="", classe=""):
    return {"id": texto or rotulo, "texto": texto, "rotulo": rotulo, "classe": classe}


@pytest.mark.parametrize("texto", ["Pagar agora", "Cadastrar", "Aceitar", "Confirmar", "Sim", "Contratar", "Sair"])
def test_nunca_clica_em_pagar_cadastrar_ou_aceitar(texto):
    assert avisos._escolher_botao([botao(texto)]) is None
    assert avisos._escolher_botao([botao(texto, classe="btn-close")]) is None
    assert avisos._escolher_botao([botao(texto), botao(rotulo="Fechar")]) == "Fechar"


def test_a_descricao_da_tela_sai_sem_numeros():
    limpo = avisos._sem_numeros("UC 111.111.111-11 vence 10/12/2026, R$ 1.234,56")
    assert not any(c.isdigit() for c in limpo) and limpo.startswith("UC …")
