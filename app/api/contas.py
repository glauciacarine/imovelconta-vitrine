"""Contas e cobranças.

Luz: só o PDF, enviado para o apartamento (a moradora paga direto à companhia).
Água: PDF e divisão entre os apartamentos. Aluguel, condomínio, IPTU e internet: geradas todo mês.
"""
import uuid
from datetime import date, datetime

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api import esquemas
from app.api.dependencias import administradora_da_api, erro, usuario_da_api
from app.config import ESPACO_PDFS_MB, PASTA_CONTAS, PDF_MAXIMO_MB, TAMANHO_MAXIMO_PDF
from app.leitura_pdf import encontrar_apartamentos, ucs_do_apartamento, encontrar_vencimento, extrair_texto, ler_conta_de_agua
from app.database import get_db
from app.models import TIPOS_COBRANCA_DO_MES, TIPOS_CONTA, TIPOS_FIXOS, Apartamento, Cobranca, Conta, Usuario, UsuarioApartamento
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


def nome_dos_moradores(db: Session, apartamento_id: int) -> str | None:
    """Quem mora no apartamento agora (sem os Administradores), para guardar na cobrança.

    O(a) responsável vem primeiro. Mais de uma pessoa: "Ana e Bia". Quem já se mudou não entra.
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
    # quem já se mudou (data de saída passada) não entra
    pessoas = [p for p in pessoas if not (p.data_saida and p.data_saida <= date.today())]
    nomes = [p.nome for p in sorted(pessoas, key=lambda p: (not p.principal, p.nome))]
    return " e ".join(nomes)[:200] or None


def _buscar(db: Session, conta_id: int) -> Conta:
    conta = db.get(Conta, conta_id)
    if conta is None:
        erro("Conta não encontrada.", 404)
    return conta


def espaco_esgotado(tamanho: int) -> str | None:
    """Mensagem de erro se gravar mais este PDF passar do espaço total permitido."""
    if not ESPACO_PDFS_MB:
        return None
    ocupado = sum(f.stat().st_size for f in PASTA_CONTAS.glob("*.pdf")) if PASTA_CONTAS.exists() else 0
    if ocupado + tamanho > ESPACO_PDFS_MB * 1024 * 1024:
        return "Espaço de demonstração cheio. Os arquivos são apagados todos os dias de madrugada."
    return None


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
                     morador_nome=nome_dos_moradores(db, apto.id))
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
    conteudo = await arquivo.read(TAMANHO_MAXIMO_PDF + 1)
    if len(conteudo) > TAMANHO_MAXIMO_PDF:
        erro(f"O PDF é grande demais (máximo de {PDF_MAXIMO_MB:g} MB).")
    if not conteudo.startswith(b"%PDF-"):
        erro("O arquivo precisa ser um PDF.")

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
                                            morador_nome=nome_dos_moradores(db, apartamento.id)))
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


@router.post("/cobrancas/{cobranca_id}/paga", response_model=esquemas.Conta)
def marcar_paga(cobranca_id: int, dados: esquemas.MarcarPaga, db: Session = Depends(get_db)):
    cobranca = db.get(Cobranca, cobranca_id)
    if cobranca is None:
        erro("Cobrança não encontrada.", 404)

    cobranca.paga = dados.paga
    cobranca.paga_em = date.today() if dados.paga else None
    db.commit()
    return em_resposta(cobranca.conta)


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

    hoje = date.today()
    for cobranca in cobrancas:
        if cobranca.paga != dados.paga:
            cobranca.paga = dados.paga
            cobranca.paga_em = hoje if dados.paga else None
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
