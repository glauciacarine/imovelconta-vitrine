"""Leitura das contas em PDF.

Luz: de qual apartamento é e quando vence. O apartamento é descoberto pelo
número da instalação (cadastrado em cada apartamento), que vem impresso na conta.
O vencimento é procurado perto da palavra "vencimento".

Água (Corsan): valor da água, do esgoto, do serviço básico (a taxa de serviço),
total, mês de referência e vencimento.
"""
import io
import re
import unicodedata
from datetime import date

from pypdf import PdfReader
from pypdf.errors import PdfReadError


def extrair_texto(conteudo: bytes, layout: bool = False) -> tuple[str | None, str | None]:
    """Devolve (texto, erro). O erro explica por que não deu para ler.

    layout=True mantém cada linha da tabela junta ("VALOR AGUA ... 429.78"),
    o que facilita achar o valor ao lado de cada descrição.
    """
    try:
        leitor = PdfReader(io.BytesIO(conteudo))
        if leitor.is_encrypted:
            # Alguns PDFs são "protegidos" sem senha de abertura; esses abrem com senha vazia
            if not leitor.decrypt(""):
                return None, "o PDF está protegido por senha"
        modo = {"extraction_mode": "layout"} if layout else {}
        texto = "\n".join(pagina.extract_text(**modo) or "" for pagina in leitor.pages)
    except (PdfReadError, ValueError, KeyError, TypeError):
        return None, "não consegui abrir o PDF"
    except Exception:  # noqa: BLE001 (PDF malformado pode dar qualquer erro)
        return None, "não consegui abrir o PDF"

    if not texto.strip():
        return None, "o PDF não tem texto (parece uma imagem escaneada)"
    return texto, None


def so_digitos(texto: str | None) -> str:
    return re.sub(r"\D", "", texto or "")


def ucs_do_apartamento(apartamento) -> list[str]:
    """Números de UC do apartamento (atual e anterior), só com os dígitos."""
    numeros = (apartamento.instalacao_rge, getattr(apartamento, "instalacao_rge_anterior", None))
    return [so_digitos(n) for n in numeros if n]


def encontrar_apartamentos(texto: str, apartamentos: list) -> list:
    """Apartamentos cujo número de instalação (atual ou anterior) aparece no texto da conta.

    Compara só os dígitos, porque a conta pode mostrar o número com pontos,
    traços ou espaços.
    """
    digitos = so_digitos(texto)
    encontrados = []
    for apartamento in apartamentos:
        if any(len(uc) >= 6 and uc in digitos for uc in ucs_do_apartamento(apartamento)):
            encontrados.append(apartamento)
    return encontrados


def _sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")


_MESES_ABREVIADOS = "jan|fev|mar|abr|mai|jun|jul|ago|set|out|nov|dez"


def encontrar_vencimento(texto: str) -> date | None:
    """Data de vencimento da conta.

    1) Conta da RGE: a barra "Ref: mês/ano | Vencimento | Total a pagar" fica no texto do PDF
       sem os rótulos (eles são desenho), como "NOV/2026 04/01/2027 R$ 512,40". O vencimento é
       a data entre o mês de referência e o "R$".
    2) Senão: a primeira data dd/mm/aaaa logo depois da palavra "vencimento" (a palavra
       inteira: o "venc" de "Convencional" não conta).
    """
    normal = _sem_acento(texto).lower()
    barra = re.search(rf"(?:{_MESES_ABREVIADOS})/\d{{4}}\s*(\d{{2}})/(\d{{2}})/(\d{{4}})\s*r\$", normal)
    if barra:
        dia, mes, ano = (int(x) for x in barra.groups())
        try:
            return date(ano, mes, dia)
        except ValueError:
            pass
    for marca in re.finditer(r"\bvenc", normal):
        trecho = normal[marca.start(): marca.start() + 120]
        achou = re.search(r"(\d{2})/(\d{2})/(\d{4})", trecho)
        if achou:
            dia, mes, ano = (int(x) for x in achou.groups())
            try:
                return date(ano, mes, dia)
            except ValueError:
                continue
    return None


# ---------- Conta de água (Corsan) ----------

# Valor em dinheiro como aparece na fatura: "1,034.12", "1.034,12", "429.78" ou "429,78"
_VALOR = r"\d{1,3}(?:[.,]\d{3})*[.,]\d{2}(?!\d)"


def ler_valor_fatura(texto: str) -> int:
    """Converte "1,034.12" ou "1.034,12" em centavos (103412).

    O separador dos centavos é sempre o último, seguido de dois dígitos.
    """
    so_numeros = re.sub(r"\D", "", texto)
    return int(so_numeros)


def _valor_da_linha(texto: str, descricao: str) -> int | None:
    """Primeiro valor na mesma linha da descrição (ex.: "VALOR ESGOTO ... 300.61")."""
    for linha in texto.splitlines():
        achou = re.search(rf"(?<![A-Z]){descricao}(?![A-Z])(.*)", _sem_acento(linha).upper())
        if achou:
            valor = re.search(_VALOR, achou.group(1))
            if valor:
                return ler_valor_fatura(valor.group())
    return None


def ler_conta_de_agua(texto: str) -> dict:
    """Lê os valores da fatura da Corsan (texto extraído com layout=True).

    Devolve um dicionário com agua, esgoto, taxa e total em centavos (None se não achou),
    referencia ("AAAA-MM", o mês impresso na fatura) e vencimento (date).
    """
    total = _valor_da_linha(texto, "TOTAL")
    # "TOTAL A PAGAR" é só o título do quadro; a linha da tabela é "TOTAL  1,034.12"
    referencia = vencimento = None

    # No quadro de pagamento: "11/2026   11/12/2026   R$ 1,034.12" (mês, vencimento e total).
    # O último que aparece é o certo: o primeiro é a emissão, no cabeçalho.
    pagamento = re.findall(rf"(\d{{2}})/(\d{{4}})\s+(\d{{2}})/(\d{{2}})/(\d{{4}})\s+R\$\s*({_VALOR})", texto)
    if pagamento:
        mes, ano, dia, mes_venc, ano_venc, valor = pagamento[-1]
        referencia = f"{ano}-{mes}"
        try:
            vencimento = date(int(ano_venc), int(mes_venc), int(dia))
        except ValueError:
            vencimento = None
        if total is None:
            total = ler_valor_fatura(valor)
    if vencimento is None:
        vencimento = encontrar_vencimento(texto)

    return {
        "agua": _valor_da_linha(texto, "VALOR AGUA"),
        "esgoto": _valor_da_linha(texto, "VALOR ESGOTO"),
        "taxa": _valor_da_linha(texto, "SERVICO BASICO AGUA"),
        "total": total,
        "referencia": referencia,
        "vencimento": vencimento,
    }
