"""Importa o histórico de uma moradora a partir do arquivo Word dela (ex.: "Apto 104 - Nome.docx").

Uso, na pasta do projeto no servidor, com o ambiente ativado (um ou vários arquivos):

    python -m app.importar_moradora ~/importacao/*.docx --testar
    python -m app.importar_moradora ~/importacao/*.docx

Com --testar, só mostra o que faria e não grava nada. Pode rodar de novo e com arquivos
mandados aos poucos: o que já existe é pulado, nada é duplicado.

O que entra:
- Cobranças da tabela "Histórico" até dezembro de 2025 (--ate muda o limite): aluguel,
  água, condomínio, IPTU e internet, como pagas, com o nome da moradora. A coluna
  "Referência" é o mês da cobrança (a linha "01/12/2025 Dezembro" é a cobrança de
  dezembro/2025, que vence em 05/12). Valor zero não cria cobrança. Se o apartamento já
  tem cobrança daquele tipo no mês, ela é mantida como está.
- Histórico do aluguel: cada valor novo que se repete por 2 meses ou mais vira uma linha
  "a partir de" no apartamento. O primeiro mês com valor diferente (mês incompleto da
  chegada) e o último de quem já saiu (mês incompleto da saída) não contam.
- Data da mudança (a entrada no apartamento; sem ela, a data do contrato) e registro de
  luz: viram a data de chegada e a leitura de chegada da moradora, se ainda estiverem em
  branco no cadastro.
- Saída: a data da linha "Saída" da tabela ou, sem ela, o último dia do último mês do
  histórico (se esse mês já passou). Os valores da linha "Saída" (Luz, Pintura, Limpeza...)
  viram o acerto de saída da moradora, se ela ainda não tiver um.
- Moradora que já saiu e não tem cadastro: é criada em "Moradores antigos", sem acesso
  ao sistema.
- Moradora que trocou de apartamento (tem cadastro ligado a outro apartamento): o cadastro
  dela não muda (nem chegada, nem saída); só as cobranças antigas entram com o nome dela.
- Formato antigo, em texto (sem tabela), uma linha por pagamento:
  "01/01/2015 1000,00 (aluguel DE DEZEMBRO) + R$ 30,00 (IPTU) + R$ 47,20 (CONDOMÍNIO TOTAL) = R$ 1077,20."
  A cobrança é a do mês do aluguel (dezembro/2014). Tudo o que fala de água, e também o
  "CONDOMÍNIO TOTAL" (que tinha a água dentro), entra como água; "Cond" entra como condomínio.
  Faxina, limpeza, pintura, mão de obra e material vão para o acerto de saída da moradora.
- Nome da moradora: a linha "NOME – dd/mm/aaaa" ou "CONTRATO DE: NOME"; sem elas, o nome do
  arquivo ("Apto 204 - 05 - Nome Sobrenome.docx"), se tiver nome e sobrenome; senão a primeira
  linha só com o nome, logo depois de "Apartamento:".
- No formato antigo o aluguel também pode vir só com o mês: "1150,00 (FEV)". "Taxa", "consumo"
  e "esgoto" entram como água.

Nenhum nome completo aparece na tela: só as iniciais (também no nome do arquivo).
"""

import argparse
import re
import secrets
import sys
import unicodedata
import zipfile
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from xml.etree import ElementTree

from app.database import SessionLocal
from app.models import (AcertoItem, AcertoSaida, AluguelHistorico, Apartamento, Cobranca, Conta, Usuario,
                        UsuarioApartamento)
from app.regras import aluguel_vigente, mesmo_morador, sincronizar_aluguel_atual, vencimento_do_mes
from app.security import gerar_hash_senha

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
TIPOS = ("aluguel", "agua", "condominio", "iptu", "internet")
COLUNAS = {"aluguel": "aluguel", "agua": "agua", "cond": "condominio", "condominio": "condominio",
           "iptu": "iptu", "internet": "internet", "total": "total", "data": "data", "referencia": "referencia"}
PEQUENAS = {"de", "da", "do", "das", "dos", "e"}


# ---------------- leitura do Word ----------------

@dataclass
class Ficha:
    arquivo: str
    apartamento: str | None = None
    nome: str | None = None
    contrato: date | None = None
    mudanca: date | None = None  # "Data da mudança": a entrada no apartamento
    saida: date | None = None  # linha "Saída" da tabela
    itens_saida: list[tuple[str, int]] = field(default_factory=list)  # (descrição, centavos)
    leitura: float | None = None
    pessoas: float | None = None
    meses: list[dict] = field(default_factory=list)  # {"referencia", "aluguel", ..., "total"} em centavos
    avisos: list[str] = field(default_factory=list)


def _sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn").lower()


def _texto(elemento) -> str:
    return "".join(t.text or "" for t in elemento.iter(f"{W}t")).strip()


def _data(texto: str | None) -> date | None:
    achado = re.search(r"(\d{2})/(\d{2})/(\d{4})", texto or "")
    if not achado:
        return None
    dia, mes, ano = map(int, achado.groups())
    try:
        return date(ano, mes, dia)
    except ValueError:
        return None


def _centavos(texto: str) -> int:
    """ "650,00" / "1.234,56" / "" → centavos (vazio = 0)."""
    limpo = (texto or "").replace("R$", "").replace(" ", "").strip()
    if not limpo or limpo in {"-", "–"}:
        return 0
    if "," in limpo:
        limpo = limpo.replace(".", "").replace(",", ".")
    return int((Decimal(limpo) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def nome_bonito(nome: str) -> str:
    """ "ALICE MARIA DE SOUZA" → "Alice Maria de Souza"."""
    palavras = nome.strip().lower().split()
    return " ".join(p if (p in PEQUENAS and i) else p[:1].upper() + p[1:] for i, p in enumerate(palavras))


def iniciais(nome: str | None) -> str:
    return " ".join(f"{p[0].upper()}." for p in (nome or "?").split() if p.lower() not in PEQUENAS) or "?"


MESES_NOMES = ["janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho", "agosto",
               "setembro", "outubro", "novembro", "dezembro"]


def _numero_do_mes(nome: str) -> int | None:
    """ "DEZEMBRO" / "dez" / "Março" → 12 / 12 / 3."""
    nome = _sem_acento(nome).strip(". ")
    if len(nome) < 3:
        return None
    for numero, completo in enumerate(MESES_NOMES, start=1):
        if completo.startswith(nome[:3]) and completo.startswith(nome):
            return numero
    return None


def _data_escrita(texto: str) -> date | None:
    """ "01/01/2015" ou "01 de janeiro de 2015"."""
    if (dia := _data(texto)) is not None:
        return dia
    achado = re.search(r"(\d{1,2})\s+de\s+([a-zç]+)\s+de\s+(\d{4})", _sem_acento(texto))
    if achado and (mes := _numero_do_mes(achado.group(2))):
        try:
            return date(int(achado.group(3)), mes, int(achado.group(1)))
        except ValueError:
            return None
    return None


def nome_do_arquivo(nome: str) -> str | None:
    """ "Apto 204 - 05 - Caroline Souza.docx" → "Caroline Souza" (None se não tiver nome)."""
    base = re.sub(r"\.docx$", "", nome, flags=re.I).replace("_", " ")
    achado = re.match(r"(?i)^apto\s*\S+\s*[-–]\s*(?:\d+\s*[-–]\s*)?(.+)$", base)
    if not achado:
        return None
    texto = re.sub(r"[-–]", " ", achado.group(1)).strip()
    return nome_bonito(texto) if texto and not re.search(r"\d", texto) else None


def arquivo_curto(nome: str) -> str:
    """ "Apto 101 - 05 - Nome Sobrenome.docx" → "Apto 101 - 05 - N. S." (sem o nome completo)."""
    base = re.sub(r"\.docx$", "", nome, flags=re.I).replace("_", " ")
    achado = re.match(r"(?i)^(apto\s*\S+(?:\s*[-–]\s*\d+)?\s*[-–]?\s*)(.*)$", base)
    if not achado:
        return iniciais(re.sub(r"[-–]", " ", base))
    return achado.group(1) + iniciais(re.sub(r"[-–]", " ", achado.group(2)))


def _tipo_da_parte(rotulo: str) -> str | None:
    """Tipo da cobrança de uma parte do formato antigo, pelo texto entre parênteses."""
    r = _sem_acento(rotulo)
    if "aluguel" in r:
        return "aluguel"
    if "agua" in r or "condominio total" in r or r.startswith(("taxa", "consumo", "esgoto", "corsan")):
        return "agua"
    if "iptu" in r:
        return "iptu"
    if "internet" in r:
        return "internet"
    if r.startswith("cond"):
        return "condominio"
    return None


def _mes_do_aluguel(rotulo: str) -> int | None:
    """ "aluguel DE DEZEMBRO" → 12; "FEV" (só o mês) → 2; outro rótulo → None."""
    r = _sem_acento(rotulo).strip(" .")
    achado = re.fullmatch(r"(?:aluguel\s+(?:de\s+)?)?([a-zç]+)\.?(?:\s*/\s*\d{2,4})?", r)
    return _numero_do_mes(achado.group(1)) if achado else None


ITENS_DE_SAIDA = ("faxina", "limpeza", "pintura", "mao de obra", "material")


def _e_item_de_saida(rotulo: str) -> bool:
    return _sem_acento(rotulo).strip().startswith(ITENS_DE_SAIDA)


def ler_linha_antiga(linha: str, avisos: list[str]) -> dict | None:
    """Uma linha do histórico em texto (formato antigo). None se não for uma.

    A linha começa com a data do pagamento. O aluguel vem como "1000,00 (aluguel DE DEZEMBRO)"
    ou só com o mês, "1150,00 (FEV)".
    """
    inicio = re.match(r"\s*(\d{2}/\d{2}/\d{4}|\d{2}/\d{2}/\d{2}(?!\d)|\d{1,2}\s+de\s+[a-zA-ZçÇ]+\s+de\s+\d{4})",
                      linha)
    data_texto = inicio.group(1) if inicio else ""
    if re.fullmatch(r"\d{2}/\d{2}/\d{2}", data_texto):
        data_texto = data_texto[:6] + "20" + data_texto[6:]  # "01/09/21" → "01/09/2021"
    dia = _data_escrita(data_texto) if inicio else None
    if dia is None:
        return None
    # As partes antes do "=": "valor (rótulo)". Um valor sem rótulo ("R$ 19,35 + R$ 30,75 (água)")
    # é do mesmo tipo da parte seguinte que tem rótulo.
    antes_do_igual = linha[inicio.end():].split("=")[0]
    partes, sem_rotulo = [], []
    for achado in re.finditer(
            r"(?:R\$\s*)?(\d[\d.]*,\d{2})\s*(?:\(([^)]*)\)|([^\W\d_][^\d+=()]*?)(?=\s*(?:\+|$)))?", antes_do_igual):
        valor, rotulo = achado.group(1), achado.group(2) or achado.group(3)  # "(Corsan)" ou "Faxina"
        if rotulo is None:
            sem_rotulo.append(valor)
            continue
        partes += [(v, rotulo) for v in sem_rotulo] + [(valor, rotulo)]
        sem_rotulo = []
    mes_aluguel = None
    for _, rotulo in partes:
        if (numero := _mes_do_aluguel(rotulo)) is not None:
            mes_aluguel = numero
    if mes_aluguel is None and "aluguel" not in _sem_acento(linha):
        return None  # não é uma linha do histórico
    quando = f"{dia:%d/%m/%Y}"
    if mes_aluguel is None:
        avisos.append(f"linha de {quando}: não achei o mês do aluguel; pulada")
        return None
    ano = dia.year - 1 if mes_aluguel > dia.month else dia.year
    mes = {"referencia": f"{ano:04d}-{mes_aluguel:02d}", **{t: 0 for t in TIPOS}}
    for valor, rotulo in partes:
        tipo = "aluguel" if _mes_do_aluguel(rotulo) is not None else _tipo_da_parte(rotulo)
        if tipo is None and _e_item_de_saida(rotulo):
            # Faxina, limpeza, pintura...: vai para o acerto de saída, não para a cobrança do mês
            mes.setdefault("itens_saida", []).append((rotulo.strip()[:150].capitalize(), _centavos(valor)))
            continue
        if tipo is None:
            avisos.append(f"linha de {quando}: não sei o que é \"{rotulo.strip()}\"; essa parte ficou de fora")
            continue
        mes[tipo] += _centavos(valor)
    if sem_rotulo:
        avisos.append(f"linha de {quando}: valor sem nome no fim ({', '.join(sem_rotulo)}); ficou de fora")
    total = re.search(r"=\s*(?:R\$\s*)?(\d[\d.]*,\d{2})", linha)
    mes["total"] = _centavos(total.group(1)) if total else 0
    return mes


def ler_ficha(caminho: Path) -> Ficha:
    xml = ElementTree.fromstring(zipfile.ZipFile(caminho).read("word/document.xml"))
    corpo = xml.find(f"{W}body")
    ficha = Ficha(arquivo=caminho.name)

    # Só os parágrafos fora das tabelas (as células da tabela são lidas mais abaixo)
    nas_tabelas = {id(p) for tabela in corpo.iter(f"{W}tbl") for p in tabela.iter(f"{W}p")}
    paragrafos = [_texto(p) for p in corpo.iter(f"{W}p") if id(p) not in nas_tabelas and _texto(p)]
    cabecalho_acabou = False  # o nome vem antes de "Aluguel:" / "O apartamento contém"
    nome_na_linha = None  # uma linha só com um nome, logo depois de "Apartamento:"
    antigos: list[dict] = []
    for linha in paragrafos:
        normal = _sem_acento(linha)
        if re.match(r"(aluguel|o apartamento)", normal):
            cabecalho_acabou = True
        if ficha.apartamento is None and (m := re.match(r"apartamento:\s*(\S+)", normal)):
            ficha.apartamento = linha.split(":", 1)[1].strip().split()[0]
        elif ficha.nome is None and (m := re.match(r"^(.+?)\s+[-–—]+\s+(\d{2}/\d{2}/\d{4})\s*$", linha)) \
                and not re.match(r"(?i)(rge|data|aluguel)", linha):
            ficha.nome = nome_bonito(m.group(1))
            ficha.contrato = ficha.contrato or _data(m.group(2))
        elif ficha.nome is None and (m := re.match(r"contrato de:\s*(.+)$", normal)):
            ficha.nome = nome_bonito(linha.split(":", 1)[1])
        elif (ficha.nome is None and nome_na_linha is None and ficha.apartamento and not cabecalho_acabou
              and ":" not in linha and not re.search(r"\d", linha) and len(linha.split()) <= 8):
            nome_na_linha = nome_bonito(linha)
        elif (antigo := ler_linha_antiga(linha, ficha.avisos)) is not None:
            antigos.append(antigo)
        else:
            chave = _sem_acento(linha.split(":", 1)[0]) if ":" in linha else ""
            valor = linha.split(":", 1)[1] if ":" in linha else ""
            if chave == "data do contrato":
                ficha.contrato = _data_escrita(valor) or ficha.contrato
            elif chave == "data da mudanca":
                ficha.mudanca = _data_escrita(valor)
            elif chave == "registro de luz":
                numeros = re.sub(r"[^\d,]", "", valor).replace(",", ".")
                ficha.leitura = float(numeros) if numeros and float(numeros) > 0 else None
            elif chave == "moradores":
                numeros = re.sub(r"[^\d,]", "", valor).replace(",", ".")
                ficha.pessoas = float(numeros) if numeros else None

    # A tabela do histórico: a que tem "Referência" e "Aluguel" no cabeçalho
    for tabela in corpo.iter(f"{W}tbl"):
        linhas = [[_texto(c) for c in tr.iter(f"{W}tc")] for tr in tabela.iter(f"{W}tr")]
        if not linhas:
            continue
        cabecalho = [COLUNAS.get(_sem_acento(c).replace(".", "").strip()) for c in linhas[0]]
        if "aluguel" not in cabecalho or "data" not in cabecalho:
            continue
        for celulas in linhas[1:]:
            if celulas and _sem_acento(celulas[0]).startswith("saida"):
                ler_linha_de_saida(ficha, celulas)
                continue
            valores = dict(zip(cabecalho, celulas))
            dia = _data(valores.get("data"))
            if dia is None:
                continue
            mes = {"referencia": f"{dia.year:04d}-{dia.month:02d}"}
            for tipo in (*TIPOS, "total"):
                mes[tipo] = _centavos(valores.get(tipo, ""))
            soma = sum(mes[t] for t in TIPOS)
            if mes["total"] and abs(soma - mes["total"]) > 1:
                ficha.avisos.append(f"{mes['referencia']}: a soma ({soma / 100:.2f}) não bate com o total "
                                    f"({mes['total'] / 100:.2f}); importado pelas partes")
            ficha.meses.append(mes)
        break

    # Nome: "NOME – data" ou "CONTRATO DE: NOME" no arquivo; senão o nome do arquivo
    # ("Apto 204 - 05 - Nome Sobrenome.docx"), se tiver nome e sobrenome; senão a linha só
    # com um nome; por último, o nome do arquivo mesmo com uma palavra só
    if ficha.nome is None:
        do_arquivo = nome_do_arquivo(caminho.name)
        mesma_pessoa = (do_arquivo and nome_na_linha
                        and _sem_acento(do_arquivo).split()[0] == _sem_acento(nome_na_linha).split()[0])
        if mesma_pessoa:
            ficha.nome = max(do_arquivo, nome_na_linha, key=lambda n: len(n.split()))  # o mais completo
        elif do_arquivo and len(do_arquivo.split()) >= 2:
            ficha.nome = do_arquivo
        else:
            ficha.nome = nome_na_linha or do_arquivo

    # Formato antigo (texto): os meses que a tabela já não tem
    na_tabela = {m["referencia"] for m in ficha.meses}
    for mes in antigos:
        itens = mes.pop("itens_saida", [])
        ficha.itens_saida += itens
        soma = sum(mes[t] for t in TIPOS) + sum(v for _, v in itens)
        if mes["total"] and abs(soma - mes["total"]) > 1:
            ficha.avisos.append(f"{mes['referencia']}: a soma ({soma / 100:.2f}) não bate com o total "
                                f"({mes['total'] / 100:.2f}); importado pelas partes")
        if mes["referencia"] in na_tabela:
            ficha.avisos.append(f"{mes['referencia']}: aparece duas vezes; ficou só a primeira")
            continue
        na_tabela.add(mes["referencia"])
        ficha.meses.append(mes)
    ficha.meses.sort(key=lambda m: m["referencia"])
    return ficha


def ler_linha_de_saida(ficha: Ficha, celulas: list[str]) -> None:
    """Linha "Saída | 26/07/2025 | Luz 139,00 | Pintura | 400,00 | Limpeza | 100,00 | 639,00"."""
    texto = " ".join(celulas[1:])
    ficha.saida = _data(texto)
    meio = " ".join(celulas[2:-1]) if len(celulas) > 3 else " ".join(celulas[2:])
    meio = re.sub(r"\d{2}/\d{2}/\d{4}", " ", meio)
    for descricao, valor in re.findall(r"([^\d\s][^\d]*?)\s*(?:R\$\s*)?(\d[\d.]*,\d{2})", meio):
        descricao = descricao.strip(" :+-–=")
        if descricao and _centavos(valor):
            ficha.itens_saida.append((descricao[:150], _centavos(valor)))
    total = _centavos(celulas[-1]) if len(celulas) > 3 and re.fullmatch(r"\s*(R\$\s*)?\d[\d.]*,\d{2}\s*", celulas[-1]) else 0
    soma = sum(v for _, v in ficha.itens_saida)
    if total and soma != total:
        ficha.avisos.append(f"saída: a soma dos itens ({soma / 100:.2f}) não bate com o total ({total / 100:.2f})")


# ---------------- regras da importação ----------------

def _ultimo_dia(referencia: str) -> date:
    ano, mes = map(int, referencia.split("-"))
    return (date(ano + mes // 12, mes % 12 + 1, 1)) - timedelta(days=1)


def mudancas_de_aluguel(meses: list[dict], saiu: bool) -> list[tuple[date, int]]:
    """[(a partir de, valor)] a partir dos aluguéis mês a mês.

    Junta os meses seguidos com o mesmo valor (diferença de centavos, menos de R$ 1,00, conta
    como o mesmo valor: 1100,37 é 1100,00). Um valor que aparece só no primeiro mês (chegada
    no meio do mês) ou só no último de quem saiu (saída no meio do mês) não conta.
    """
    grupos: list[list] = []  # [referencia inicial, valor, quantos meses]
    for m in meses:
        if not m["aluguel"]:
            continue
        if grupos and abs(grupos[-1][1] - m["aluguel"]) < 100:
            grupos[-1][2] += 1
        else:
            grupos.append([m["referencia"], m["aluguel"], 1])
    if len(grupos) > 1 and grupos[0][2] == 1:
        grupos.pop(0)
    if saiu and len(grupos) > 1 and grupos[-1][2] == 1:
        grupos.pop()
    resultado = []
    for ref, valor, _ in grupos:
        ano, mes = map(int, ref.split("-"))
        if not resultado or resultado[-1][1] != valor:
            resultado.append((date(ano, mes, 1), valor))
    return resultado


def importar_ficha(db, ficha: Ficha, ate: str, hoje: date | None = None) -> list[str]:
    """Grava (sem commit) o que vem da ficha e devolve as linhas do resumo."""
    hoje = hoje or date.today()
    resumo: list[str] = []
    if not ficha.apartamento or not ficha.nome or not ficha.meses:
        faltam = [o for o, falta in (("o apartamento", not ficha.apartamento), ("o nome", not ficha.nome),
                                     ("o histórico", not ficha.meses)) if falta]
        return [f"{arquivo_curto(ficha.arquivo)}: não achei {' nem '.join(faltam)}; nada feito."]
    apto = db.query(Apartamento).filter(Apartamento.numero == ficha.apartamento).first()
    if apto is None:
        return [f"{arquivo_curto(ficha.arquivo)}: o apartamento {ficha.apartamento} não está cadastrado; nada feito."]

    ultimo = ficha.meses[-1]["referencia"]
    mes_atual = hoje.strftime("%Y-%m")
    saida = ficha.saida or (_ultimo_dia(ultimo) if ultimo < mes_atual else None)
    chegada = ficha.mudanca or ficha.contrato
    saiu = saida is not None and saida <= hoje
    quem = iniciais(ficha.nome)
    resumo.append(f"Apto {apto.numero} · {quem} · {ficha.meses[0]['referencia']} a {ultimo}"
                  + (f" · saiu em {saida:%d/%m/%Y}" if saiu else " · ainda mora"))

    # 1) Cadastro da moradora
    pessoa = next((u for u in db.query(Usuario).filter(Usuario.administrador.is_(False)).all()
                   if mesmo_morador(u.nome, ficha.nome)), None)
    outro_apto = None
    if pessoa is not None:
        vinculos = {v.apartamento_id for v in
                    db.query(UsuarioApartamento).filter(UsuarioApartamento.usuario_id == pessoa.id).all()}
        if vinculos and apto.id not in vinculos:
            outro = db.get(Apartamento, min(vinculos))
            outro_apto = outro.numero if outro else "?"
    if outro_apto is not None:
        # Trocou de apartamento e ainda mora no prédio: o cadastro dela (chegada, saída) é do
        # apartamento de hoje e fica como está; só as cobranças antigas entram com o nome dela
        resumo.append(f"  cadastro: já existe e hoje mora no apartamento {outro_apto}; cadastro não mexido")
    elif pessoa is not None:
        mudou = []
        if pessoa.data_chegada is None and chegada:
            pessoa.data_chegada = chegada
            mudou.append(f"chegada {chegada:%d/%m/%Y}")
        if pessoa.data_saida is None and saiu:
            pessoa.data_saida = saida
            mudou.append(f"saída {saida:%d/%m/%Y}")
        if pessoa.leitura_luz_chegada is None and ficha.leitura:
            pessoa.leitura_luz_chegada = ficha.leitura
            mudou.append("leitura de chegada")
        resumo.append("  cadastro: já existe" + (f"; preenchido: {', '.join(mudou)}" if mudou else ", nada a mudar"))
    elif saiu:
        pessoa = Usuario(nome=ficha.nome, email=None, login=None, senha_hash=gerar_hash_senha(secrets.token_urlsafe(24)),
                         ativo=False, administrador=False, principal=True, trocar_senha=True,
                         data_chegada=chegada, leitura_luz_chegada=ficha.leitura, data_saida=saida)
        db.add(pessoa)
        db.flush()
        db.add(UsuarioApartamento(usuario_id=pessoa.id, apartamento_id=apto.id))
        resumo.append("  cadastro: criada em Moradores antigos (sem acesso ao sistema)")
    else:
        resumo.append("  cadastro: NÃO encontrada e ainda mora; cadastre em Moradores(as) e rode de novo "
                      "para preencher a chegada (as cobranças entram mesmo assim)")

    # 2) Cobranças até o limite
    criadas = existentes = 0
    for mes in (m for m in ficha.meses if m["referencia"] <= ate):
        referencia = mes["referencia"]
        for tipo in TIPOS:
            valor = mes[tipo]
            if not valor:
                continue
            conta = (db.query(Conta)
                     .filter(Conta.tipo == tipo, Conta.referencia == referencia, Conta.apartamento_id.is_(None))
                     .first())
            if conta is None:
                conta = Conta(tipo=tipo, referencia=referencia, vencimento=vencimento_do_mes(referencia),
                              valor_total_centavos=0, taxa_servico_centavos=0, arquivo="", nome_original=None,
                              apartamento_id=None)
                db.add(conta)
            if any(c.apartamento_id == apto.id for c in conta.cobrancas):
                existentes += 1
                continue
            conta.cobrancas.append(Cobranca(
                apartamento_id=apto.id, valor_centavos=valor, taxa_centavos=0,
                qtd_moradores=ficha.pessoas if tipo == "agua" else None,
                morador_nome=ficha.nome[:200], paga=True, paga_em=None))
            conta.valor_total_centavos += valor
            criadas += 1
        db.flush()
    resumo.append(f"  cobranças até {ate}: {criadas} criada(s), {existentes} já existia(m)")

    # 3) Histórico do aluguel (o histórico antigo não pode mudar o aluguel de hoje)
    antes = aluguel_vigente(apto.alugueis, hoje.strftime("%Y-%m"))
    novas = []
    for desde, valor in mudancas_de_aluguel(ficha.meses, saiu):
        if any(l.desde == desde for l in apto.alugueis):
            continue
        apto.alugueis.append(AluguelHistorico(valor_centavos=valor, desde=desde))
        novas.append(f"{valor / 100:.2f} desde {desde:%m/%Y}".replace(".", ","))
    sem_data = [l for l in apto.alugueis if l.desde is None]
    datadas = sorted((l for l in apto.alugueis if l.desde is not None), key=lambda l: l.desde)
    if novas and len(sem_data) == 1 and datadas and sem_data[0].valor_centavos == datadas[-1].valor_centavos:
        apto.alugueis.remove(sem_data[0])  # o "valor inicial" agora tem data
        novas.append("valor inicial sem data trocado pelo datado")
    agora = aluguel_vigente(apto.alugueis, hoje.strftime("%Y-%m"))
    if novas and antes is None and agora is not None:
        if saiu:
            # O apartamento não tinha aluguel: depois de quem saiu, fica "sem aluguel" (valor 0),
            # para o valor antigo não virar o aluguel de hoje
            fim = _ultimo_dia(ultimo) + timedelta(days=1)
            if not any(l.desde == fim for l in apto.alugueis):
                apto.alugueis.append(AluguelHistorico(valor_centavos=0, desde=fim))
                novas.append(f"sem aluguel desde {fim:%m/%Y}")
        else:
            ficha.avisos.append(f"o apartamento não tinha aluguel cadastrado; o valor de hoje ficou "
                                f"{agora.valor_centavos / 100:.2f} (o último deste arquivo); confira em Apartamentos → Valores")
    elif (novas and antes is not None and antes in apto.alugueis and agora is not antes
            and agora is not None and agora.valor_centavos != antes.valor_centavos):
        if saiu:
            # Histórico de quem já saiu não muda o aluguel de hoje: o valor de hoje passa a
            # valer do mês seguinte ao fim deste histórico
            antes.desde = _ultimo_dia(ultimo) + timedelta(days=1)
            if antes.valor_centavos:
                novas.append(f"valor de hoje ({antes.valor_centavos / 100:.2f}) passa a valer desde "
                             f"{antes.desde:%m/%Y}".replace(".", ",", 1))
            else:
                novas.append(f"sem aluguel desde {antes.desde:%m/%Y}")
        else:
            ficha.avisos.append(f"o aluguel de hoje muda de {antes.valor_centavos / 100:.2f} para "
                                f"{agora.valor_centavos / 100:.2f} (o último valor do arquivo); confira")
    sincronizar_aluguel_atual(apto, hoje)
    resumo.append("  aluguel: " + ("; ".join(novas) if novas else "nada novo"))

    # 4) Acerto de saída (linha "Saída" da tabela)
    if ficha.itens_saida:
        if pessoa is None or pessoa.id is None:
            db.flush()
        if outro_apto is not None:
            resumo.append("  acerto de saída: ela mudou de apartamento; não gravado")
        elif pessoa is None:
            resumo.append("  acerto de saída: sem cadastro da moradora; não gravado")
        elif db.query(AcertoSaida).filter(AcertoSaida.usuario_id == pessoa.id).first():
            resumo.append("  acerto de saída: já existe; mantido")
        else:
            acerto = AcertoSaida(usuario_id=pessoa.id, apartamento_id=apto.id,
                                 observacao="Importado do histórico em Word (linha Saída).")
            for posicao, (descricao, valor) in enumerate(ficha.itens_saida):
                acerto.itens.append(AcertoItem(descricao=descricao, valor_centavos=valor, devolver=False,
                                               posicao=posicao))
            db.add(acerto)
            total = sum(v for _, v in ficha.itens_saida)
            resumo.append(f"  acerto de saída: {len(ficha.itens_saida)} item(ns), total {total / 100:.2f}"
                          .replace(".", ","))

    for aviso in ficha.avisos:
        resumo.append(f"  atenção: {aviso}")
    return resumo


def main() -> None:
    parser = argparse.ArgumentParser(description="Importa o histórico das moradoras a partir dos arquivos Word.")
    parser.add_argument("arquivos", nargs="+", type=Path)
    parser.add_argument("--ate", default="2025-12", help="último mês de cobranças a importar (AAAA-MM)")
    parser.add_argument("--testar", action="store_true", help="só mostra o que faria, não grava nada")
    args = parser.parse_args()

    db = SessionLocal()
    ja_vistos: dict[tuple, str] = {}  # (apto, nome, primeiro mês, último mês) → arquivo
    try:
        for caminho in args.arquivos:
            if caminho.name.startswith("~$"):
                continue  # arquivo temporário do Word (o documento estava aberto)
            if not caminho.exists() or caminho.suffix.lower() != ".docx":
                print(f"{arquivo_curto(caminho.name)}: não é um arquivo .docx; pulado.")
                continue
            ficha = ler_ficha(caminho)
            chave = (ficha.apartamento, _sem_acento(ficha.nome or ""),
                     ficha.meses[0]["referencia"] if ficha.meses else "", ficha.meses[-1]["referencia"] if ficha.meses else "")
            if ficha.meses and chave in ja_vistos:
                print(f"{arquivo_curto(caminho.name)}: repete o arquivo {arquivo_curto(ja_vistos[chave])} "
                      "(mesma pessoa e mesmo período); pulado.")
                print()
                continue
            ja_vistos[chave] = caminho.name
            for linha in importar_ficha(db, ficha, args.ate):
                print(linha)
            print()
        if args.testar:
            db.rollback()
            print("TESTE: nada foi gravado.")
        else:
            db.commit()
            print("Pronto: gravado.")
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
