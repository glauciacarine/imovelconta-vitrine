"""Histórico de um(a) morador(a) em Word (.docx), no formato da tabela de controle:

    Data | Referência | Aluguel | Água | Cond | IPTU | Internet | Total

Uma linha por mês de cobrança, montada sempre a partir das cobranças do sistema: se uma
cobrança for gerada de novo ou excluída, o arquivo baixado já sai atualizado.
- Data: 01/MM/AAAA do mês da cobrança; Referência: o nome do mês ("Dezembro").
- Valores exatos, com os centavos, sem "R$" ("900,00"); o que não tem fica 0,00.
- Total = aluguel + água + condomínio + IPTU + internet.

O .docx é montado à mão (é um zip de XML), sem bibliotecas extras.
"""

import io
import zipfile
from xml.sax.saxutils import escape

NOMES_DOS_MESES = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto",
                   "Setembro", "Outubro", "Novembro", "Dezembro"]
COLUNAS = ["Data", "Referência", "Aluguel", "Água", "Cond", "IPTU", "Internet", "Total"]
TIPOS = ("aluguel", "agua", "condominio", "iptu", "internet")


def valor_br(centavos: int) -> str:
    """90000 → '900,00'; 101574 → '1015,74' (sem separador de milhar, como na tabela)."""
    sinal = "-" if centavos < 0 else ""
    centavos = abs(centavos)
    return f"{sinal}{centavos // 100},{centavos % 100:02d}"


def linhas_do_historico(cobrancas) -> list[list[str]]:
    """cobrancas: as do(a) morador(a), com .conta.tipo, .conta.referencia e .valor_centavos."""
    por_mes: dict[str, dict[str, int]] = {}
    for c in cobrancas:
        if c.conta.tipo not in TIPOS:
            continue
        mes = por_mes.setdefault(c.conta.referencia, dict.fromkeys(TIPOS, 0))
        mes[c.conta.tipo] += c.valor_centavos
    linhas = []
    for referencia in sorted(por_mes):
        ano, mes_num = referencia.split("-")
        v = por_mes[referencia]
        linhas.append([
            f"01/{mes_num}/{ano}", NOMES_DOS_MESES[int(mes_num) - 1],
            valor_br(v["aluguel"]), valor_br(v["agua"]), valor_br(v["condominio"]), valor_br(v["iptu"]),
            valor_br(v["internet"]), valor_br(sum(v.values())),
        ])
    return linhas


def _paragrafo(texto: str, negrito: bool = False, tamanho: int = 22, centro: bool = False) -> str:
    alinhamento = '<w:jc w:val="center"/>' if centro else ""
    estilo = f'<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/>{"<w:b/>" if negrito else ""}<w:sz w:val="{tamanho}"/>'
    return (f'<w:p><w:pPr><w:spacing w:before="0" w:after="0"/>{alinhamento}</w:pPr>'
            f'<w:r><w:rPr>{estilo}</w:rPr><w:t xml:space="preserve">{escape(texto)}</w:t></w:r></w:p>')


def _celula(texto: str, largura: int, cabecalho: bool) -> str:
    return (f'<w:tc><w:tcPr><w:tcW w:w="{largura}" w:type="dxa"/></w:tcPr>'
            f'{_paragrafo(texto, negrito=False, centro=True)}</w:tc>')


def gerar_docx(titulo: str, linhas: list[list[str]]) -> bytes:
    larguras = [1300, 1300, 1150, 1150, 1050, 1050, 1150, 1150]  # soma 9300 (A4 com margens)
    borda = '<w:{0} w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
    bordas = "".join(borda.format(lado) for lado in ("top", "left", "bottom", "right", "insideH", "insideV"))
    grade = "".join(f'<w:gridCol w:w="{l}"/>' for l in larguras)
    cabecalho = "<w:tr>" + "".join(_celula(c, l, True) for c, l in zip(COLUNAS, larguras)) + "</w:tr>"
    corpo = "".join("<w:tr>" + "".join(_celula(t, l, False) for t, l in zip(linha, larguras)) + "</w:tr>"
                    for linha in linhas)
    tabela = (f'<w:tbl><w:tblPr><w:tblW w:w="9300" w:type="dxa"/><w:jc w:val="center"/>'
              f'<w:tblBorders>{bordas}</w:tblBorders></w:tblPr><w:tblGrid>{grade}</w:tblGrid>'
              f'{cabecalho}{corpo}</w:tbl>')
    documento = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
        f'{_paragrafo(titulo, negrito=True, tamanho=26)}{_paragrafo("")}{tabela}{_paragrafo("")}'
        '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" w:header="709" w:footer="709" w:gutter="0"/>'
        '</w:sectPr></w:body></w:document>'
    )
    tipos = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
             '<Default Extension="xml" ContentType="application/xml"/>'
             '<Override PartName="/word/document.xml" '
             'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
             '</Types>')
    relacoes = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" '
                'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
                'Target="word/document.xml"/></Relationships>')
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", tipos)
        z.writestr("_rels/.rels", relacoes)
        z.writestr("word/document.xml", documento)
    return saida.getvalue()
