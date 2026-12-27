"""Contas e cobranças.

Luz: só o PDF, enviado para o apartamento (a moradora paga direto à companhia).
Água: PDF e divisão entre os apartamentos. Aluguel, condomínio, IPTU e internet: geradas todo mês.
"""
import calendar
import uuid
from datetime import date, datetime

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api import esquemas
from app.api.dependencias import administradora_da_api, erro, usuario_da_api
from app.config import ESPACO_PDFS_MB, PASTA_COMPROVANTES, PASTA_CONTAS, PDF_MAXIMO_MB, TAMANHO_MAXIMO_PDF
from app.leitura_pdf import encontrar_apartamentos, ucs_do_apartamento, encontrar_vencimento, extrair_texto, ler_conta_de_agua
from app.database import get_db
from app.notificar import avisar
from app.models import (
    TIPOS_COBRANCA_DO_MES, TIPOS_CONTA, TIPOS_FIXOS, AguaPendente, Apartamento, Cobranca, CobrancaOculta, Conta, Usuario,
    UsuarioApartamento,
)
from app.regras import (
    aluguel_vigente,
    chave_numero,
    dividir_conta_de_agua,
    ler_referencia,
    ler_tipo_conta,
    ler_valor_em_centavos,
    ler_vencimento,
    mes_seguinte,
    vencimento_do_mes,
)

# Rotas só da administração
router = APIRouter(
    prefix="/admin/contas",
    tags=["Contas"],
    dependencies=[Depends(administradora_da_api)],
)

# Rota do PDF: administração e moradoras (cada uma só as contas do seu apartamento)
router_pdf = APIRouter(prefix="/contas", tags=["Contas"])


def em_resposta(conta: Conta) -> dict:
    cobrancas = sorted(conta.cobrancas, key=lambda c: chave_numero(c.apartamento.numero))
    return {
        "id": conta.id,
        "tipo": conta.tipo,
        "tipo_nome": conta.tipo_nome,
        "referencia": conta.referencia,
        "vencimento": conta.vencimento,
        "valor_total": conta.valor_total,
        "taxa_servico": conta.taxa_servico,
        "tem_pdf": conta.tem_pdf,
        "apartamento_numero": conta.apartamento.numero if conta.apartamento else None,
        "nome_original": conta.nome_original,
        "criado_em": conta.criado_em,
        "situacao": conta.situacao_atual,
        "situacao_vencimento": conta.situacao_vencimento,
        "situacao_paga_em": conta.situacao_paga_em,
        "situacao_conferida_em": conta.situacao_conferida_em,
        "cobrancas": [
            {
                "id": c.id,
                "apartamento_id": c.apartamento_id,
                "apartamento_numero": c.apartamento.numero,
                "valor": c.valor,
                "taxa": c.taxa,
                "consumo": c.consumo,
                "qtd_moradores": c.qtd_moradores,
                "morador_nome": c.morador_nome,
                "paga": c.paga,
                "paga_em": c.paga_em,
            }
            for c in cobrancas
        ],
    }


def nome_dos_moradores(db: Session, apartamento_id: int, referencia: str | None = None) -> str | None:
    """Quem mora no apartamento no mês da cobrança (sem os Administradores), para guardar nela.

    O(a) responsável vem primeiro. Mais de uma pessoa: "Ana e Bia".
    - Quem chega depois do mês da cobrança NÃO entra (a cobrança de dezembro não leva o nome
      de quem chega em janeiro, e essa pessoa não vê o mês de dezembro no painel).
    - Quem saiu antes do mês da cobrança, ou já se mudou, não entra.
    Sem referência, vale o mês de hoje.
    """
    pessoas = (
        db.query(Usuario)
        .join(UsuarioApartamento, UsuarioApartamento.usuario_id == Usuario.id)
        .filter(
            UsuarioApartamento.apartamento_id == apartamento_id,
            Usuario.ativo.is_(True),
            Usuario.administrador.is_(False),
        )
        .all()
    )
    referencia = referencia or date.today().strftime("%Y-%m")
    ano, mes = (int(x) for x in referencia.split("-"))
    inicio_mes = date(ano, mes, 1)
    fim_mes = date(ano, mes, calendar.monthrange(ano, mes)[1])
    pessoas = [
        p for p in pessoas
        if not (p.data_chegada and p.data_chegada > fim_mes)  # ainda não chegou neste mês
        and not (p.data_saida and (p.data_saida < inicio_mes or p.data_saida <= date.today()))  # já saiu
    ]
    nomes = [p.nome for p in sorted(pessoas, key=lambda p: (not p.principal, p.nome))]
    return " e ".join(nomes)[:200] or None


def espaco_esgotado(tamanho: int) -> str | None:
    """Mensagem de erro se gravar mais este arquivo passar do espaço total permitido (vitrine)."""
    if not ESPACO_PDFS_MB:
        return None
    ocupado = sum(f.stat().st_size for pasta in (PASTA_CONTAS, PASTA_COMPROVANTES) if pasta.exists()
                  for f in pasta.iterdir() if f.is_file())
    if ocupado + tamanho > ESPACO_PDFS_MB * 1024 * 1024:
        return "Espaço de demonstração cheio. Os arquivos são apagados todos os dias de madrugada."
    return None


def _buscar(db: Session, conta_id: int) -> Conta:
    conta = db.get(Conta, conta_id)
    if conta is None:
        erro("Conta não encontrada.", 404)
    return conta


async def _salvar_pdf(arquivo: UploadFile) -> str:
    """Confere se é mesmo um PDF, grava com um nome aleatório e devolve esse nome."""
    conteudo = await arquivo.read(TAMANHO_MAXIMO_PDF + 1)
    if len(conteudo) > TAMANHO_MAXIMO_PDF:
        erro(f"O PDF é grande demais (máximo de {PDF_MAXIMO_MB:g} MB).")
    # Todo PDF começa com "%PDF-". Não confiamos só no nome do arquivo.
    if not conteudo.startswith(b"%PDF-"):
        erro("O arquivo precisa ser um PDF.")

    mensagem_espaco = espaco_esgotado(len(conteudo))
    if mensagem_espaco:
        erro(mensagem_espaco, 507)
    PASTA_CONTAS.mkdir(parents=True, exist_ok=True)
    nome = f"{uuid.uuid4().hex}.pdf"  # aleatório: ninguém adivinha o nome de outra conta
    (PASTA_CONTAS / nome).write_bytes(conteudo)
    return nome


@router.get("", response_model=list[esquemas.Conta])
def listar(db: Session = Depends(get_db)):
    contas = db.query(Conta).order_by(Conta.referencia.desc(), Conta.id.desc()).all()
    return [em_resposta(c) for c in contas]


@router.post("", response_model=esquemas.Conta, status_code=201)
async def lancar(
    tipo: str = Form(...),
    referencia: str = Form(...),
    valor: str = Form(""),
    vencimento: str = Form(""),
    taxa_servico: str = Form(""),
    apartamento_id: int | None = Form(None),
    arquivo: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Lança uma conta com o PDF.

    Luz: só o PDF, para o apartamento escolhido. Não vira cobrança (sem valor, sem "paga").
    Água: a taxa de serviço é dividida igualmente entre os apartamentos que dividem a taxa
    (ativos ou não), e o resto pelo número de moradores de cada apartamento.
    """
    tipo, mensagem = ler_tipo_conta(tipo)
    if mensagem:
        erro(mensagem)
    referencia, mensagem = ler_referencia(referencia)
    if mensagem:
        erro(mensagem)
    total = 0
    if tipo == "agua":
        total, mensagem = ler_valor_em_centavos(valor)
        if mensagem:
            erro(mensagem)
    data_vencimento, mensagem = ler_vencimento(vencimento)
    if mensagem:
        erro(mensagem)

    # Confere tudo antes de gravar o arquivo, para não sobrar PDF solto no servidor
    taxa = 0
    if tipo == "energia":
        apartamento = db.get(Apartamento, apartamento_id) if apartamento_id else None
        if apartamento is None:
            erro("Escolha o apartamento da conta de luz.")
        partes = []  # luz não gera cobrança: é só o PDF para a moradora
    else:
        apartamento_id = None
        # A conta de água sempre tem taxa de serviço
        if not taxa_servico.strip():
            erro("Informe a taxa de serviço da conta de água.")
        taxa, mensagem = ler_valor_em_centavos(taxa_servico)
        if mensagem:
            erro("Taxa de serviço inválida. Use, por exemplo, 45,00.")
        divisao, mensagem = dividir_conta_de_agua(total, taxa, db.query(Apartamento).all())
        if mensagem:
            erro(mensagem)
        partes = [
            (apto, parte_taxa + consumo, parte_taxa, apto.qtd_moradores)
            for apto, parte_taxa, consumo in divisao
        ]

    mesmo_apartamento = (
        Conta.apartamento_id == apartamento_id if apartamento_id else Conta.apartamento_id.is_(None)
    )
    duplicada = (
        db.query(Conta)
        .filter(Conta.tipo == tipo, Conta.referencia == referencia, mesmo_apartamento)
        .first()
    )
    if duplicada:
        erro("Essa conta já foi lançada. Se quiser trocar, exclua a anterior antes.", 409)

    nome_arquivo = await _salvar_pdf(arquivo)

    conta = Conta(
        tipo=tipo,
        referencia=referencia,
        vencimento=data_vencimento,
        valor_total_centavos=total,
        taxa_servico_centavos=taxa,
        arquivo=nome_arquivo,
        nome_original=(arquivo.filename or "")[:200] or None,
        apartamento_id=apartamento_id,
    )
    for apto, centavos, parte_taxa, qtd in partes:
        conta.cobrancas.append(
            Cobranca(apartamento_id=apto.id, valor_centavos=centavos, taxa_centavos=parte_taxa, qtd_moradores=qtd,
                     morador_nome=nome_dos_moradores(db, apto.id, referencia))
        )

    db.add(conta)
    db.commit()
    return em_resposta(conta)


def _reais(centavos: int | None) -> float | None:
    return None if centavos is None else centavos / 100


@router.post("/agua/ler", response_model=esquemas.LeituraAgua)
async def ler_agua(arquivo: UploadFile = File(...), db: Session = Depends(get_db)):
    """Lê o PDF da conta de água e mostra como ficaria a divisão. Não grava nada.

    A tela usa o resultado para preencher o formulário; o lançamento continua
    sendo feito pelo botão "Lançar", depois de você conferir.
    """
    conteudo = await _ler_pdf_enviado(arquivo)
    return _ler_agua_do_pdf(conteudo, db)


async def _ler_pdf_enviado(arquivo: UploadFile) -> bytes:
    """Lê o arquivo enviado e confere se é um PDF dentro do tamanho máximo."""
    conteudo = await arquivo.read(TAMANHO_MAXIMO_PDF + 1)
    if len(conteudo) > TAMANHO_MAXIMO_PDF:
        erro(f"O PDF é grande demais (máximo de {PDF_MAXIMO_MB:g} MB).")
    if not conteudo.startswith(b"%PDF-"):
        erro("O arquivo precisa ser um PDF.")
    return conteudo


def _ler_agua_do_pdf(conteudo: bytes, db: Session) -> dict:
    """Lê a conta de água e calcula a divisão com os moradores de hoje. Não grava nada."""
    texto, mensagem = extrair_texto(conteudo, layout=True)
    if mensagem:
        erro(f"Não deu para ler a conta: {mensagem}.")
    lido = ler_conta_de_agua(texto)

    avisos = []
    if lido["total"] is None:
        avisos.append("Não encontrei o total da conta. Preencha o valor total.")
    if lido["taxa"] is None:
        avisos.append("Não encontrei o serviço básico (taxa de serviço). Preencha a taxa.")
    if lido["vencimento"] is None:
        avisos.append("Não encontrei o vencimento.")
    partes_conhecidas = [lido[k] for k in ("agua", "esgoto", "taxa")]
    if lido["total"] is not None and None not in partes_conhecidas and sum(partes_conhecidas) != lido["total"]:
        avisos.append(
            "Água + esgoto + serviço básico não fecha com o total: a conta tem outros itens. "
            "Eles entram no consumo, dividido pelos moradores."
        )

    apartamentos = db.query(Apartamento).all()
    divisao, soma = [], 0
    if lido["total"] is not None and lido["taxa"] is not None:
        partes, mensagem = dividir_conta_de_agua(lido["total"], lido["taxa"], apartamentos)
        if mensagem:
            avisos.append(mensagem)
        for apto, taxa, consumo in partes:
            divisao.append({
                "apartamento_numero": apto.numero,
                "qtd_moradores": apto.qtd_moradores,
                "taxa": taxa / 100,
                "consumo": consumo / 100,
                "valor": (taxa + consumo) / 100,
            })
            soma += taxa + consumo

    vencimento = lido["vencimento"]
    return {
        "agua": _reais(lido["agua"]),
        "esgoto": _reais(lido["esgoto"]),
        "taxa": _reais(lido["taxa"]),
        "total": _reais(lido["total"]),
        "referencia_fatura": lido["referencia"],
        # A fatura da CORSAN de um mês (consumo de novembro) entra na cobrança do mês seguinte
        # (dezembro, que vence em 05/12)
        "referencia_sugerida": mes_seguinte(lido["referencia"]) if lido["referencia"] else None,
        "vencimento": vencimento,
        "apartamentos_taxa": sum(1 for a in apartamentos if a.divide_taxa_agua),
        "total_moradores": sum(a.qtd_moradores or 0 for a in apartamentos if (a.qtd_moradores or 0) > 0),
        "divisao": divisao,
        "soma": soma / 100,
        "avisos": avisos,
    }


# ---------- Água aguardando aprovação ----------
#
# A automação baixa a conta da CORSAN e manda para cá: ela fica "aguardando aprovação",
# com a divisão calculada. Só vira conta (e entra nas cobranças) quando a administração
# aprova na tela Contas do mês. Descartar apaga a conta pendente e o PDF.

NOMES_DOS_MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
                   "agosto", "setembro", "outubro", "novembro", "dezembro"]


def _mes_por_extenso(referencia: str) -> str:
    ano, mes = referencia.split("-")
    return f"{NOMES_DOS_MESES[int(mes) - 1]}/{ano}"


def _pendente_em_resposta(pendente: AguaPendente, db: Session) -> dict:
    caminho = PASTA_CONTAS / pendente.arquivo
    problema = "O PDF desta conta não foi encontrado no servidor."
    leitura = None
    if caminho.is_file():
        try:
            leitura = _ler_agua_do_pdf(caminho.read_bytes(), db)
        except HTTPException as falha:  # PDF danificado: a lista continua abrindo
            problema = str(falha.detail)
    if leitura is None:
        leitura = {"agua": None, "esgoto": None, "taxa": None, "total": None, "referencia_fatura": None,
                   "referencia_sugerida": None, "vencimento": None, "apartamentos_taxa": 0, "total_moradores": 0,
                   "divisao": [], "soma": 0, "avisos": [problema]}
    return {
        "id": pendente.id,
        "referencia": pendente.referencia,
        "referencia_fatura": pendente.referencia_fatura,
        "total": pendente.valor_total_centavos / 100,
        "taxa": pendente.taxa_servico_centavos / 100,
        "vencimento": pendente.vencimento,
        "nome_original": pendente.nome_original,
        "criado_em": pendente.criado_em,
        "leitura": leitura,
    }


def _agua_ja_lancada(db: Session, referencia: str) -> bool:
    return db.query(Conta).filter(Conta.tipo == "agua", Conta.referencia == referencia).first() is not None


@router.post("/agua/pendente", response_model=esquemas.AguaPendente, status_code=201)
async def agua_para_aprovar(
    tarefas: BackgroundTasks, arquivo: UploadFile = File(...), db: Session = Depends(get_db)
):
    """Recebe o PDF da conta de água (da automação) e deixa aguardando a aprovação."""
    conteudo = await _ler_pdf_enviado(arquivo)
    lido = _ler_agua_do_pdf(conteudo, db)
    if lido["total"] is None or lido["taxa"] is None:
        erro("Não consegui ler o total ou a taxa da conta de água. Lance esta conta pela tela Contas do mês.", 422)
    referencia = lido["referencia_sugerida"]
    if not referencia:
        erro("Não achei o mês da fatura no PDF. Lance esta conta pela tela Contas do mês.", 422)
    if _agua_ja_lancada(db, referencia):
        erro("A conta de água desta cobrança já foi lançada.", 409)
    if db.query(AguaPendente).filter(AguaPendente.referencia == referencia).first():
        erro("A conta de água desta cobrança já está aguardando a sua aprovação.", 409)

    mensagem_espaco = espaco_esgotado(len(conteudo))
    if mensagem_espaco:
        erro(mensagem_espaco, 507)
    PASTA_CONTAS.mkdir(parents=True, exist_ok=True)
    nome = f"{uuid.uuid4().hex}.pdf"
    (PASTA_CONTAS / nome).write_bytes(conteudo)
    pendente = AguaPendente(
        referencia=referencia,
        referencia_fatura=lido["referencia_fatura"],
        valor_total_centavos=round(lido["total"] * 100),
        taxa_servico_centavos=round(lido["taxa"] * 100),
        vencimento=lido["vencimento"],
        arquivo=nome,
        nome_original=(arquivo.filename or "")[:200] or None,
    )
    db.add(pendente)
    db.commit()
    # O aviso vai depois da resposta: um e-mail lento não segura a automação
    tarefas.add_task(avisar, f"ImovelConta: conta de água da cobrança de {_mes_por_extenso(referencia)} "
                             "aguardando a sua aprovação. Abra Contas do mês para conferir e aprovar.")
    return _pendente_em_resposta(pendente, db)


@router.get("/agua/pendentes", response_model=list[esquemas.AguaPendente])
def listar_agua_pendente(db: Session = Depends(get_db)):
    pendentes = db.query(AguaPendente).order_by(AguaPendente.referencia).all()
    return [_pendente_em_resposta(p, db) for p in pendentes]


def _buscar_pendente(db: Session, pendente_id: int) -> AguaPendente:
    pendente = db.get(AguaPendente, pendente_id)
    if pendente is None:
        erro("Esta conta de água não está mais aguardando aprovação.", 404)
    return pendente


@router.get("/agua/pendentes/{pendente_id}/pdf")
def pdf_agua_pendente(pendente_id: int, db: Session = Depends(get_db)):
    pendente = _buscar_pendente(db, pendente_id)
    caminho = PASTA_CONTAS / pendente.arquivo
    if not caminho.is_file():
        erro("O PDF desta conta não foi encontrado no servidor.", 404)
    return FileResponse(caminho, media_type="application/pdf",
                        filename=f"conta-agua-{pendente.referencia}.pdf", content_disposition_type="inline")


@router.post("/agua/pendentes/{pendente_id}/aprovar", response_model=esquemas.Conta, status_code=201)
def aprovar_agua(pendente_id: int, db: Session = Depends(get_db)):
    """Lança a conta de água com a divisão de hoje e a coloca nas cobranças do mês."""
    pendente = _buscar_pendente(db, pendente_id)
    if _agua_ja_lancada(db, pendente.referencia):
        erro("A conta de água desta cobrança já foi lançada. Descarte esta, se for repetida.", 409)
    divisao, mensagem = dividir_conta_de_agua(
        pendente.valor_total_centavos, pendente.taxa_servico_centavos, db.query(Apartamento).all()
    )
    if mensagem:
        erro(mensagem)
    conta = Conta(
        tipo="agua",
        referencia=pendente.referencia,
        vencimento=pendente.vencimento,
        valor_total_centavos=pendente.valor_total_centavos,
        taxa_servico_centavos=pendente.taxa_servico_centavos,
        arquivo=pendente.arquivo,  # o PDF passa a ser da conta
        nome_original=pendente.nome_original,
        # a situação na CORSAN, se a automação já conferiu antes da aprovação
        situacao=pendente.situacao,
        situacao_vencimento=pendente.situacao_vencimento,
        situacao_paga_em=pendente.situacao_paga_em,
        situacao_conferida_em=pendente.situacao_conferida_em,
    )
    for apto, parte_taxa, consumo in divisao:
        conta.cobrancas.append(
            Cobranca(apartamento_id=apto.id, valor_centavos=parte_taxa + consumo, taxa_centavos=parte_taxa,
                     qtd_moradores=apto.qtd_moradores, morador_nome=nome_dos_moradores(db, apto.id, pendente.referencia))
        )
    db.add(conta)
    db.delete(pendente)
    db.commit()
    return em_resposta(conta)


@router.delete("/agua/pendentes/{pendente_id}", response_model=esquemas.Ok)
def descartar_agua(pendente_id: int, db: Session = Depends(get_db)):
    """Apaga a conta de água pendente e o PDF dela. Nada entra nas cobranças."""
    pendente = _buscar_pendente(db, pendente_id)
    arquivo = pendente.arquivo
    db.delete(pendente)
    db.commit()
    (PASTA_CONTAS / arquivo).unlink(missing_ok=True)
    return esquemas.Ok()


@router.post("/agua/anexar-pdf", response_model=esquemas.Conta)
async def anexar_pdf_agua(
    referencia: str = Form(...),
    arquivo: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Anexa o PDF da CORSAN a uma conta de água que já foi lançada sem ele.

    Ex.: as contas importadas da planilha (têm os valores e as cobranças, mas não o PDF).
    Não mexe em valores nem em cobranças. "referencia" é o mês da cobrança (a fatura de
    novembro entra na cobrança de dezembro); o PDF precisa ser dessa fatura.
    """
    referencia, mensagem = ler_referencia(referencia)
    if mensagem:
        erro(mensagem)
    conta = (db.query(Conta)
             .filter(Conta.tipo == "agua", Conta.apartamento_id.is_(None), Conta.referencia == referencia)
             .first())
    if conta is None:
        erro(f"A conta de água da cobrança de {referencia[5:]}/{referencia[:4]} ainda não foi lançada.", 404)
    if conta.arquivo:
        erro(f"A conta de água da cobrança de {referencia[5:]}/{referencia[:4]} já tem o PDF.", 409)

    conteudo = await arquivo.read(TAMANHO_MAXIMO_PDF + 1)
    if len(conteudo) > TAMANHO_MAXIMO_PDF:
        erro(f"O PDF é grande demais (máximo de {PDF_MAXIMO_MB:g} MB).")
    if not conteudo.startswith(b"%PDF-"):
        erro("O arquivo precisa ser um PDF.")
    texto, mensagem = extrair_texto(conteudo, layout=True)
    if mensagem:
        erro(f"Não deu para ler a conta: {mensagem}.")
    lido = ler_conta_de_agua(texto)
    if lido["referencia"] and mes_seguinte(lido["referencia"]) != referencia:
        fatura = lido["referencia"]
        erro(f"O PDF é da fatura de {fatura[5:]}/{fatura[:4]}, que entra na cobrança de "
             f"{mes_seguinte(fatura)[5:]}/{mes_seguinte(fatura)[:4]}, e não na de {referencia[5:]}/{referencia[:4]}.")

    mensagem_espaco = espaco_esgotado(len(conteudo))
    if mensagem_espaco:
        erro(mensagem_espaco, 507)
    PASTA_CONTAS.mkdir(parents=True, exist_ok=True)
    nome = f"{uuid.uuid4().hex}.pdf"
    (PASTA_CONTAS / nome).write_bytes(conteudo)
    conta.arquivo = nome
    conta.nome_original = (arquivo.filename or "")[:200] or None
    if conta.vencimento is None and lido["vencimento"]:
        conta.vencimento = lido["vencimento"]
    db.commit()
    return em_resposta(conta)


@router.post("/luz-automatica", response_model=esquemas.LuzAutomatica, status_code=201)
async def luz_automatica(
    referencia: str = Form(...),
    vencimento: str = Form(""),
    arquivo: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Recebe uma conta de luz e descobre sozinha de qual apartamento ela é.

    O apartamento é encontrado pelo número da instalação cadastrado nele.
    O vencimento é lido do PDF; se não der, usa o vencimento informado no formulário.
    A tela manda um arquivo por vez, para mostrar o resultado de cada um.
    """
    referencia, mensagem = ler_referencia(referencia)
    if mensagem:
        erro(mensagem)
    vencimento_padrao, mensagem = ler_vencimento(vencimento)
    if mensagem:
        erro(mensagem)

    conteudo = await arquivo.read(TAMANHO_MAXIMO_PDF + 1)
    if len(conteudo) > TAMANHO_MAXIMO_PDF:
        erro(f"o PDF é grande demais (máximo de {PDF_MAXIMO_MB:g} MB)")
    if not conteudo.startswith(b"%PDF-"):
        erro("o arquivo não é um PDF")

    texto, mensagem = extrair_texto(conteudo)
    if mensagem:
        erro(mensagem)

    # Procura em todos os apartamentos, ativos ou não: apartamento vazio também recebe conta de luz
    candidatos = encontrar_apartamentos(texto, db.query(Apartamento).all())
    if not candidatos:
        erro("não encontrei o número da instalação de nenhum apartamento nesta conta")
    if len(candidatos) > 1:
        numeros = ", ".join(a.numero for a in candidatos)
        erro(f"a conta tem a instalação de mais de um apartamento ({numeros})")
    apartamento = candidatos[0]

    duplicada = (
        db.query(Conta)
        .filter(Conta.tipo == "energia", Conta.referencia == referencia, Conta.apartamento_id == apartamento.id)
        .first()
    )
    if duplicada:
        erro(f"o apartamento {apartamento.numero} já tem conta de luz neste mês", 409)

    vencimento_lido = encontrar_vencimento(texto)

    mensagem_espaco = espaco_esgotado(len(conteudo))
    if mensagem_espaco:
        erro(mensagem_espaco, 507)
    PASTA_CONTAS.mkdir(parents=True, exist_ok=True)
    nome = f"{uuid.uuid4().hex}.pdf"
    (PASTA_CONTAS / nome).write_bytes(conteudo)

    conta = Conta(
        tipo="energia",
        referencia=referencia,
        vencimento=vencimento_lido or vencimento_padrao,
        valor_total_centavos=0,
        arquivo=nome,
        nome_original=(arquivo.filename or "")[:200] or None,
        apartamento_id=apartamento.id,
    )
    db.add(conta)
    db.commit()
    return {
        "conta": em_resposta(conta),
        "apartamento_numero": apartamento.numero if apartamento.ativo else f"{apartamento.numero} (inativo)",
        "vencimento_lido": vencimento_lido is not None,
    }


SITUACOES = ("paga", "aberto", "atraso", "minima")  # minima = "Conta Mínima" no site: não é pendência


def _so_digitos(texto: str | None) -> str:
    return "".join(c for c in (texto or "") if c.isdigit())


@router.post("/{conta_id}/situacao", response_model=esquemas.SituacaoResultado)
def marcar_situacao(conta_id: int, dados: esquemas.SituacaoManual, db: Session = Depends(get_db)):
    """A administração marca à mão a situação de uma conta de luz ou de água na concessionária.

    Serve quando a automação não conseguiu conferir. Vazio volta para "Não conferida".
    """
    conta = db.get(Conta, conta_id)
    if conta is None or conta.tipo not in ("agua", "energia"):
        erro("Conta de luz ou de água não encontrada.", 404)
    situacao = (dados.situacao or "").strip().lower()
    if situacao and situacao not in ("paga", "aberto", "atraso"):
        erro("Situação inválida. Use paga, aberto ou atraso.")
    conta.situacao = situacao or None
    conta.situacao_paga_em = None
    conta.situacao_conferida_em = datetime.now() if situacao else None
    db.commit()
    return {"apartamento_numero": conta.apartamento.numero if conta.apartamento else None,
            "situacao": situacao}


@router.post("/situacao", response_model=esquemas.SituacaoResultado)
def registrar_situacao(dados: esquemas.SituacaoConta, db: Session = Depends(get_db)):
    """Guarda a situação de uma conta de luz ou de água na concessionária.

    Quem chama são os scripts de automação, que leem o site da CPFL/RGE ou da CORSAN.
    A referência é o mês da fatura na concessionária (o consumo). A conta precisa já estar
    lançada no sistema.
    Luz: o apartamento é achado pelo número da instalação (UC) cadastrado nele, atual ou anterior.
    Água: a fatura de um mês (consumo de novembro) está na cobrança do mês seguinte (dezembro).
    """
    referencia, mensagem = ler_referencia(dados.referencia)
    if mensagem:
        erro(mensagem)
    situacao = (dados.situacao or "").strip().lower()
    if situacao not in SITUACOES:
        erro("Situação inválida. Use paga, aberto, atraso ou minima.")

    apartamento = None
    if dados.tipo == "energia":
        uc = _so_digitos(dados.instalacao)
        if len(uc) < 6:
            erro("Informe o número da instalação (UC) da conta de luz.")
        for apto in db.query(Apartamento).all():
            if any(len(numero) >= 6 and (numero in uc or uc in numero) for numero in ucs_do_apartamento(apto)):
                apartamento = apto
                break
        if apartamento is None:
            erro("nenhum apartamento tem essa instalação cadastrada", 404)
        conta = (
            db.query(Conta)
            .filter(Conta.tipo == "energia", Conta.referencia == referencia, Conta.apartamento_id == apartamento.id)
            .first()
        )
    elif dados.tipo == "agua":
        conta = db.query(Conta).filter(Conta.tipo == "agua", Conta.referencia == mes_seguinte(referencia)).first()
        if conta is None:
            # Ainda aguardando a aprovação: a situação fica guardada e passa para a conta ao aprovar
            pendente = db.query(AguaPendente).filter(AguaPendente.referencia == mes_seguinte(referencia)).first()
            if pendente is not None:
                pendente.situacao = situacao
                if dados.vencimento is not None:
                    pendente.situacao_vencimento = dados.vencimento
                pendente.situacao_paga_em = dados.paga_em if situacao == "paga" else None
                pendente.situacao_conferida_em = datetime.now()
                db.commit()
                return {"apartamento_numero": None, "situacao": situacao}
    else:
        erro("Tipo inválido. Use energia ou agua.")
    if conta is None:
        erro("a conta deste mês ainda não foi lançada no sistema", 404)

    if dados.tipo == "energia" and dados.valor not in (None, ""):
        centavos, _ = ler_valor_em_centavos(dados.valor)
        if centavos:  # valor escondido no site ("*****") não muda nada
            conta.valor_total_centavos = centavos
    conta.situacao = situacao
    if dados.vencimento is not None:  # conta paga: o site pode não mostrar; fica o que já se sabia
        conta.situacao_vencimento = dados.vencimento
    conta.situacao_paga_em = dados.paga_em if situacao == "paga" else None
    conta.situacao_conferida_em = datetime.now()
    db.commit()
    return {
        "apartamento_numero": apartamento.numero if apartamento else None,
        "situacao": conta.situacao_atual,
    }


@router.post("/gerar-mes", response_model=esquemas.GerarMesResultado, status_code=201)
def gerar_cobrancas_do_mes(dados: esquemas.GerarMes, db: Session = Depends(get_db)):
    """Cria as cobranças de aluguel, condomínio, IPTU e internet do mês.

    Usa os valores cadastrados em cada apartamento ativo. Um tipo que já foi
    gerado neste mês é pulado, então dá para clicar de novo sem duplicar.
    """
    referencia, mensagem = ler_referencia(dados.referencia)
    if mensagem:
        erro(mensagem)
    data_vencimento, mensagem = ler_vencimento(dados.vencimento)
    if mensagem:
        erro(mensagem)
    if data_vencimento is None:
        data_vencimento = vencimento_do_mes(referencia)  # dia 5 do próprio mês

    apartamentos = sorted(
        db.query(Apartamento).filter(Apartamento.ativo == True).all(),  # noqa: E712
        key=lambda a: chave_numero(a.numero),
    )

    criadas, ja_existiam = [], []
    for tipo, coluna in TIPOS_FIXOS.items():
        if tipo == "aluguel":
            # O aluguel que vale no mês da cobrança (pode ter reajuste registrado)
            vigentes = [(a, aluguel_vigente(a.alugueis, referencia)) for a in apartamentos]
            com_valor = [(a, linha.valor_centavos) for a, linha in vigentes if linha and linha.valor_centavos]
        else:
            com_valor = [(a, getattr(a, coluna)) for a in apartamentos if getattr(a, coluna)]
        if not com_valor:
            continue  # nenhum apartamento cobra este item

        existe = (
            db.query(Conta)
            .filter(Conta.tipo == tipo, Conta.referencia == referencia, Conta.apartamento_id.is_(None))
            .first()
        )
        if existe:
            ja_existiam.append(TIPOS_CONTA[tipo])
            continue

        conta = Conta(
            tipo=tipo,
            referencia=referencia,
            vencimento=data_vencimento,
            valor_total_centavos=sum(valor for _, valor in com_valor),
            arquivo="",  # sem PDF
            apartamento_id=None,
        )
        for apartamento, valor in com_valor:
            conta.cobrancas.append(Cobranca(apartamento_id=apartamento.id, valor_centavos=valor,
                                            morador_nome=nome_dos_moradores(db, apartamento.id, referencia)))
        db.add(conta)
        criadas.append(conta)

    if not criadas and not ja_existiam:
        erro(
            "Nenhum apartamento ativo tem aluguel, condomínio, IPTU ou internet cadastrado. "
            "Preencha os valores em Apartamentos."
        )

    db.commit()

    partes = []
    do_mes = [c.tipo_nome for c in criadas if c.tipo in TIPOS_COBRANCA_DO_MES]
    separadas = [c.tipo_nome for c in criadas if c.tipo not in TIPOS_COBRANCA_DO_MES]
    if do_mes:
        partes.append(
            "Cobrança do mês gerada com: " + ", ".join(do_mes).lower().replace("iptu", "IPTU")
            + ". A água entra nela quando for lançada."
        )
    if separadas:
        partes.append(", ".join(separadas) + " gerada separada.")
    if ja_existiam:
        partes.append("Já existiam neste mês: " + ", ".join(ja_existiam) + ".")
    return {"contas": [em_resposta(c) for c in criadas], "mensagem": " ".join(partes)}


@router.post("/gerar-mes/refazer", response_model=esquemas.GerarMesResultado)
def refazer_cobrancas_do_mes(dados: esquemas.GerarMes, db: Session = Depends(get_db)):
    """Gera de novo as cobranças do mês que já existem, com os valores e nomes de hoje.

    Para aluguel, condomínio, IPTU e internet do mês: confere cada apartamento ativo de novo
    (aluguel do histórico daquele mês, valores cadastrados e quem mora no mês) e
    - atualiza o valor e o nome da cobrança que já existe (o "Paga" continua como estava);
    - cria a que falta;
    - tira a de quem não cobra mais aquele item (só se ainda não foi paga).
    A água não muda de valor (vem da conta da CORSAN); só o nome de quem mora é conferido.
    O vencimento muda só se for informado.
    Só vale para o mês passado, o atual e os próximos: um mês antigo (do histórico importado)
    seria refeito com o cadastro de hoje e perderia os valores e nomes daquela época.
    """
    referencia, mensagem = ler_referencia(dados.referencia)
    if mensagem:
        erro(mensagem)
    data_vencimento, mensagem = ler_vencimento(dados.vencimento)
    if mensagem:
        erro(mensagem)
    hoje = date.today()
    mes_passado = f"{hoje.year - 1}-12" if hoje.month == 1 else f"{hoje.year}-{hoje.month - 1:02d}"
    if referencia < mes_passado:
        erro("Só dá para gerar de novo o mês passado, o atual e os próximos. "
             "Um mês antigo seria refeito com o cadastro de hoje e perderia o histórico daquela época.")

    apartamentos = db.query(Apartamento).filter(Apartamento.ativo == True).all()  # noqa: E712
    atualizadas = criadas = removidas = pagas_mantidas = 0
    contas_mexidas = []
    for tipo, coluna in TIPOS_FIXOS.items():
        if tipo == "aluguel":
            vigentes = [(a, aluguel_vigente(a.alugueis, referencia)) for a in apartamentos]
            com_valor = {a.id: linha.valor_centavos for a, linha in vigentes if linha and linha.valor_centavos}
        else:
            com_valor = {a.id: getattr(a, coluna) for a in apartamentos if getattr(a, coluna)}
        conta = (db.query(Conta)
                 .filter(Conta.tipo == tipo, Conta.referencia == referencia, Conta.apartamento_id.is_(None))
                 .first())
        if conta is None:
            if not com_valor:
                continue
            conta = Conta(tipo=tipo, referencia=referencia, vencimento=data_vencimento or vencimento_do_mes(referencia),
                          valor_total_centavos=0, arquivo="", apartamento_id=None)
            db.add(conta)
        elif data_vencimento:
            conta.vencimento = data_vencimento

        existentes = {c.apartamento_id: c for c in conta.cobrancas}
        for apto_id, valor in com_valor.items():
            nome = nome_dos_moradores(db, apto_id, referencia)
            cobranca = existentes.get(apto_id)
            if cobranca is None:
                conta.cobrancas.append(Cobranca(apartamento_id=apto_id, valor_centavos=valor, morador_nome=nome))
                criadas += 1
            elif (cobranca.valor_centavos, cobranca.morador_nome) != (valor, nome):
                cobranca.valor_centavos, cobranca.morador_nome = valor, nome
                atualizadas += 1
        for apto_id, cobranca in existentes.items():
            if apto_id in com_valor:
                continue
            if cobranca.paga:
                pagas_mantidas += 1  # já foi paga: não some sozinha
            else:
                conta.cobrancas.remove(cobranca)
                db.delete(cobranca)
                removidas += 1
        conta.valor_total_centavos = sum(c.valor_centavos for c in conta.cobrancas)
        if not conta.cobrancas:
            db.delete(conta)
        else:
            contas_mexidas.append(conta)

    # Água do mês: confere só o nome de quem mora em cada apartamento
    agua = db.query(Conta).filter(Conta.tipo == "agua", Conta.referencia == referencia).first()
    if agua is not None:
        for cobranca in agua.cobrancas:
            nome = nome_dos_moradores(db, cobranca.apartamento_id, referencia)
            if cobranca.morador_nome != nome:
                cobranca.morador_nome = nome
                atualizadas += 1
        contas_mexidas.append(agua)

    db.commit()
    if not (atualizadas or criadas or removidas):
        texto = "Conferi tudo de novo: as cobranças do mês já estavam certas. Nada mudou."
    else:
        partes = []
        if atualizadas:
            partes.append(f"{atualizadas} atualizada(s)")
        if criadas:
            partes.append(f"{criadas} criada(s)")
        if removidas:
            partes.append(f"{removidas} retirada(s)")
        texto = "Cobranças do mês geradas de novo: " + ", ".join(partes) + "."
    if pagas_mantidas:
        texto += f" {pagas_mantidas} cobrança(s) já paga(s) de quem não cobra mais aquele item ficaram como estavam."
    return {"contas": [em_resposta(c) for c in contas_mexidas], "mensagem": texto}


@router.post("/gerar-mes/refazer-apto", response_model=esquemas.GerarMesResultado)
def refazer_um_apartamento(dados: esquemas.RefazerApto, db: Session = Depends(get_db)):
    """Gera de novo, com o cadastro de hoje, só as cobranças de UM apartamento num mês.

    Aluguel, condomínio, IPTU e internet daquele apartamento: valor e nome de quem mora no mês
    voltam a ser os do cadastro (um ajuste feito à mão nesse apartamento é desfeito); cria o que
    falta e tira o que ele não cobra mais. Água: só o nome. Os outros apartamentos não mudam.
    Apartamento VAZIO no mês (ninguém mora lá naquele mês, pelo cadastro): sai tudo e fica só
    a taxa da água (o serviço básico), que fica fora da soma, como nos apartamentos vazios.
    Se alguma cobrança já paga for mudar, devolve 409 pedindo confirmação (confirmar=True);
    confirmada, ela continua marcada como paga.
    """
    referencia, mensagem = ler_referencia(dados.referencia)
    if mensagem:
        erro(mensagem)
    apto = db.get(Apartamento, dados.apartamento_id)
    if apto is None:
        erro("Apartamento não encontrado.", 404)
    hoje = date.today()
    mes_passado = f"{hoje.year - 1}-12" if hoje.month == 1 else f"{hoje.year}-{hoje.month - 1:02d}"
    if referencia < mes_passado:
        erro("Só dá para gerar de novo o mês passado, o atual e os próximos. "
             "Um mês antigo seria refeito com o cadastro de hoje e perderia o histórico daquela época.")

    nome = nome_dos_moradores(db, apto.id, referencia)
    vazio = nome is None  # ninguém mora lá naquele mês
    planos = []  # (tipo, conta ou None, cobrança ou None, valor novo ou None)
    for tipo, coluna in TIPOS_FIXOS.items():
        if not apto.ativo or vazio:
            valor = None
        elif tipo == "aluguel":
            linha = aluguel_vigente(apto.alugueis, referencia)
            valor = linha.valor_centavos if linha and linha.valor_centavos else None
        else:
            valor = getattr(apto, coluna) or None
        conta = (db.query(Conta)
                 .filter(Conta.tipo == tipo, Conta.referencia == referencia, Conta.apartamento_id.is_(None))
                 .first())
        cobranca = next((c for c in conta.cobrancas if c.apartamento_id == apto.id), None) if conta else None
        planos.append((tipo, conta, cobranca, valor))

    nomes_tipo = {"aluguel": "aluguel", "condominio": "condomínio", "iptu": "IPTU", "internet": "internet"}
    pagas = [nomes_tipo[t] for t, _, c, v in planos
             if c is not None and c.paga and (v is None or (c.valor_centavos, c.morador_nome) != (v, nome))]
    agua = db.query(Conta).filter(Conta.tipo == "agua", Conta.referencia == referencia).first()
    agua_do_apto = next((c for c in agua.cobrancas if c.apartamento_id == apto.id), None) if agua else None
    so_taxa = None  # vazio: a água fica só com a taxa
    if vazio and agua_do_apto is not None and agua_do_apto.taxa_centavos is not None \
            and agua_do_apto.valor_centavos != agua_do_apto.taxa_centavos:
        so_taxa = agua_do_apto.taxa_centavos
        if agua_do_apto.paga:
            pagas.append("água")
    if pagas and not dados.confirmar:
        erro(f"Apto {apto.numero}: {', '.join(pagas)} de {referencia[5:]}/{referencia[:4]} já está(ão) paga(s) "
             "e vai(ão) mudar. Confirme para gerar de novo (continua(m) marcada(s) como paga(s)).", 409)

    mexidas, partes = [], []
    for tipo, conta, cobranca, valor in planos:
        if valor is None:
            if cobranca is not None:
                conta.cobrancas.remove(cobranca)
                db.delete(cobranca)
                partes.append(f"{nomes_tipo[tipo]} retirado")
        else:
            if conta is None:
                conta = Conta(tipo=tipo, referencia=referencia, vencimento=vencimento_do_mes(referencia),
                              valor_total_centavos=0, arquivo="", apartamento_id=None)
                db.add(conta)
            if cobranca is None:
                conta.cobrancas.append(Cobranca(apartamento_id=apto.id, valor_centavos=valor, morador_nome=nome))
                partes.append(f"{nomes_tipo[tipo]} criado")
            elif (cobranca.valor_centavos, cobranca.morador_nome) != (valor, nome):
                cobranca.valor_centavos, cobranca.morador_nome = valor, nome
                partes.append(f"{nomes_tipo[tipo]} atualizado")
        if conta is not None:
            conta.valor_total_centavos = sum(c.valor_centavos for c in conta.cobrancas)
            if conta.cobrancas:
                mexidas.append(conta)
            elif conta.id is not None:
                db.delete(conta)

    if agua_do_apto is not None:
        if agua_do_apto.morador_nome != nome:
            agua_do_apto.morador_nome = nome
            partes.append("nome na água atualizado")
        if so_taxa is not None:
            agua_do_apto.valor_centavos = so_taxa
            partes.append("água só com a taxa")
        mexidas.append(agua)

    db.commit()
    vazio_txt = " Ninguém mora lá nesse mês: ficou só a taxa da água." if vazio else ""
    texto = (f"Apto {apto.numero}: gerado de novo ({', '.join(partes)}).{vazio_txt}" if partes
             else f"Apto {apto.numero}: já estava igual ao cadastro. Nada mudou.{vazio_txt}")
    return {"contas": [em_resposta(c) for c in mexidas], "mensagem": texto}


@router.post("/gerar-mes/apagar-apto", response_model=esquemas.GerarMesResultado)
def apagar_um_apartamento(dados: esquemas.RefazerApto, db: Session = Depends(get_db)):
    """Apaga aluguel, condomínio, IPTU e internet de UM apartamento num mês (a água fica).

    Os outros apartamentos não mudam. Se alguma já estiver paga, devolve 409 pedindo confirmação.
    """
    referencia, mensagem = ler_referencia(dados.referencia)
    if mensagem:
        erro(mensagem)
    apto = db.get(Apartamento, dados.apartamento_id)
    if apto is None:
        erro("Apartamento não encontrado.", 404)
    nomes_tipo = {"aluguel": "aluguel", "condominio": "condomínio", "iptu": "IPTU", "internet": "internet"}
    achadas = []
    for tipo in TIPOS_FIXOS:
        conta = (db.query(Conta)
                 .filter(Conta.tipo == tipo, Conta.referencia == referencia, Conta.apartamento_id.is_(None))
                 .first())
        for c in (conta.cobrancas if conta else []):
            if c.apartamento_id == apto.id:
                achadas.append((tipo, conta, c))
    if not achadas:
        return {"contas": [], "mensagem": f"Apto {apto.numero}: não havia cobrança para apagar nesse mês."}
    pagas = [nomes_tipo[t] for t, _, c in achadas if c.paga]
    if pagas and not dados.confirmar:
        erro(f"Apto {apto.numero}: {', '.join(pagas)} de {referencia[5:]}/{referencia[:4]} já está(ão) paga(s). "
             "Confirme para apagar assim mesmo.", 409)
    mexidas = []
    for tipo, conta, c in achadas:
        conta.cobrancas.remove(c)
        db.delete(c)
        conta.valor_total_centavos = sum(x.valor_centavos for x in conta.cobrancas)
        if conta.cobrancas:
            mexidas.append(conta)
        else:
            db.delete(conta)
    db.commit()
    itens = ", ".join(dict.fromkeys(nomes_tipo[t] for t, _, _ in achadas))
    return {"contas": [em_resposta(c) for c in mexidas],
            "mensagem": f"Apto {apto.numero}: apagado(s) {itens} de {referencia[5:]}/{referencia[:4]}. A água ficou."}


@router.post("/cobrancas/{cobranca_id}/paga", response_model=esquemas.Conta)
def marcar_paga(cobranca_id: int, dados: esquemas.MarcarPaga, db: Session = Depends(get_db)):
    cobranca = db.get(Cobranca, cobranca_id)
    if cobranca is None:
        erro("Cobrança não encontrada.", 404)

    cobranca.paga = dados.paga
    cobranca.paga_em = dados.paga_em if dados.paga else None
    db.commit()
    return em_resposta(cobranca.conta)


@router.get("/ocultas", response_model=list[int])
def listar_ocultas(referencia: str, db: Session = Depends(get_db)):
    """Os apartamentos com a cobrança do mês escondida da moradora ("Mostrar cobrança" desmarcada)."""
    return [o.apartamento_id for o in db.query(CobrancaOculta).filter(CobrancaOculta.referencia == referencia)]


@router.post("/ocultas", response_model=list[int])
def mostrar_cobranca(dados: esquemas.MostrarCobranca, db: Session = Depends(get_db)):
    """Marca/desmarca "Mostrar cobrança" de um apartamento num mês. Devolve a lista do mês."""
    referencia, mensagem = ler_referencia(dados.referencia)
    if mensagem:
        erro(mensagem)
    dados.referencia = referencia
    if db.get(Apartamento, dados.apartamento_id) is None:
        erro("Apartamento não encontrado.", 404)
    existentes = db.query(CobrancaOculta).filter(CobrancaOculta.apartamento_id == dados.apartamento_id,
                                                  CobrancaOculta.referencia == dados.referencia)
    if dados.mostrar:
        existentes.delete()
    elif existentes.first() is None:
        db.add(CobrancaOculta(apartamento_id=dados.apartamento_id, referencia=dados.referencia))
    db.commit()
    return listar_ocultas(dados.referencia, db)


@router.post("/cobrancas/{cobranca_id}/valor", response_model=esquemas.Conta)
def alterar_valor(cobranca_id: int, dados: esquemas.AlterarValor, db: Session = Depends(get_db)):
    """Ajuste à mão do valor de um apartamento (aluguel, água, condomínio, IPTU ou internet).

    Só muda a parte daquele apartamento: as dos outros continuam iguais. Na água, o total da
    fatura da CORSAN continua o da conta; nas outras contas, o total passa a ser a soma das partes.
    """
    cobranca = db.get(Cobranca, cobranca_id)
    if cobranca is None:
        erro("Cobrança não encontrada.", 404)
    texto = str(dados.valor or "").strip().replace("R$", "").replace(" ", "")
    if texto and set(texto.replace(",", "").replace(".", "")) == {"0"}:
        centavos = 0
    else:
        centavos, mensagem = ler_valor_em_centavos(texto)
        if mensagem:
            erro(mensagem)
    cobranca.valor_centavos = centavos
    if cobranca.taxa_centavos and cobranca.taxa_centavos > centavos:
        cobranca.taxa_centavos = centavos  # a taxa nunca passa do valor
    conta = cobranca.conta
    if conta.tipo != "agua":
        conta.valor_total_centavos = sum(c.valor_centavos for c in conta.cobrancas)
    db.commit()
    return em_resposta(conta)


@router.post("/mes/paga", response_model=list[esquemas.Conta])
def marcar_mes_pago(dados: esquemas.MarcarMesPago, db: Session = Depends(get_db)):
    """Cobrança única do mês: aluguel, água, condomínio e IPTU são pagos juntos.

    Marca todos de uma vez para o apartamento. A internet tem o próprio "Marcar paga".
    """
    referencia, mensagem = ler_referencia(dados.referencia)
    if mensagem:
        erro(mensagem)
    cobrancas = (
        db.query(Cobranca)
        .join(Conta, Conta.id == Cobranca.conta_id)
        .filter(
            Cobranca.apartamento_id == dados.apartamento_id,
            Conta.referencia == referencia,
            Conta.tipo.in_(TIPOS_COBRANCA_DO_MES),
        )
        .all()
    )
    if not cobrancas:
        erro("Este apartamento não tem cobrança neste mês.", 404)

    for cobranca in cobrancas:
        if cobranca.paga != dados.paga:
            cobranca.paga = dados.paga
            cobranca.paga_em = dados.paga_em if dados.paga else None
    db.commit()
    return [em_resposta(c.conta) for c in {c.conta_id: c for c in cobrancas}.values()]


@router.delete("/{conta_id}", response_model=esquemas.Ok)
def excluir(conta_id: int, db: Session = Depends(get_db)):
    conta = _buscar(db, conta_id)
    arquivo = conta.arquivo

    db.delete(conta)  # apaga junto as cobranças (cascade)
    db.commit()
    if arquivo:  # cobranças de aluguel etc. não têm PDF
        (PASTA_CONTAS / arquivo).unlink(missing_ok=True)
    return esquemas.Ok()


@router_pdf.get("/{conta_id}/pdf")
def baixar_pdf(
    conta_id: int,
    baixar: bool = False,  # ?baixar=true: salva o arquivo em vez de abrir no navegador
    usuario: Usuario = Depends(usuario_da_api),
    db: Session = Depends(get_db),
):
    conta = _buscar(db, conta_id)

    if not usuario.administrador:
        # A moradora só baixa a conta de luz de um apartamento dela.
        # O PDF da água (a conta do prédio inteiro) é só da administração.
        dela = {
            linha.apartamento_id
            for linha in db.query(UsuarioApartamento).filter(UsuarioApartamento.usuario_id == usuario.id)
        }
        permitido = conta.tipo == "energia" and conta.apartamento_id in dela
        if not permitido:
            erro("Conta não encontrada.", 404)  # 404, e não 403: não revela que a conta existe

    if not conta.arquivo:
        erro("Esta cobrança não tem PDF.", 404)
    caminho = PASTA_CONTAS / conta.arquivo
    if not caminho.is_file():
        erro("O PDF desta conta não foi encontrado no servidor.", 404)

    if conta.tipo == "energia" and conta.apartamento:
        nome = f"conta-luz-RGE-apto-{conta.apartamento.numero}-{conta.referencia}.pdf"
    else:
        nome = f"conta-{conta.tipo}-{conta.referencia}.pdf"
    return FileResponse(
        caminho,
        media_type="application/pdf",
        filename=nome,
        content_disposition_type="attachment" if baixar else "inline",
    )
