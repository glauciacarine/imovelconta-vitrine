"""Histórico de contas na visão da administração: todas as contas, como a moradora vê as dela.

Linhas: a cobrança do mês (aluguel + água + condomínio + IPTU, exata), a internet,
a conta de luz da RGE de cada apartamento e a conta de água da Corsan do prédio (com valor,
vencimento, situação na concessionária e o PDF).
Filtros (todos opcionais e combináveis): mês, apartamento, morador(a) e tipo de conta.

Fora da soma (não é pendência): a cobrança sem aluguel e sem nome de Morador(a) — o apartamento
vazio, o da família e o condomínio. "vazio" quando tem 0 moradores.
"""
from datetime import date, datetime

from urllib.parse import quote

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.dependencias import administradora_da_api, erro
from app.api.painel import inicio_da_moradia
from app.database import get_db
from app.historico_word import gerar_docx, linhas_do_historico
from app.models import Apartamento, Cobranca, Conta, PagamentoInformado, Usuario, UsuarioApartamento
from app.regras import chave_numero, ler_referencia, mesmo_morador, vencimento_do_mes

router = APIRouter(prefix="/admin/historico-contas", tags=["Histórico de contas"],
                   dependencies=[Depends(administradora_da_api)])

TIPOS_DO_MES = ("aluguel", "agua", "condominio", "iptu")
ORDEM_ITENS = ("aluguel", "agua", "iptu", "condominio")


class ItemDaCobranca(BaseModel):
    nome: str
    valor: float


class LinhaHistorico(BaseModel):
    chave: str
    tipo: str  # "mes" (cobrança do mês), "internet", "luz" ou "agua" (conta da Corsan do prédio)
    referencia: str
    apartamento_id: int | None  # None na conta de água (é do prédio)
    apartamento_numero: str
    morador_nome: str | None
    valor: float | None
    vencimento: date | None
    paga: bool
    aberto: float  # quanto falta pagar (a luz é paga direto à RGE: sempre 0)
    itens: list[ItemDaCobranca] = []
    fora_da_soma: str | None = None  # "vazio" ou "sem-morador": não é cobrança de ninguém
    # Só na luz e na água
    conta_id: int | None = None
    situacao: str | None = None
    situacao_paga_em: date | None = None
    situacao_conferida_em: datetime | None = None
    # Comprovante que o(a) morador(a) mandou ao avisar que pagou (cobrança do mês e internet)
    comprovante_id: int | None = None


class OpcaoApartamento(BaseModel):
    id: int
    numero: str


class OpcaoMorador(BaseModel):
    id: int
    nome: str
    saiu: bool


class HistoricoDeContas(BaseModel):
    linhas: list[LinhaHistorico]
    apartamentos: list[OpcaoApartamento]
    moradores: list[OpcaoMorador]


@router.get("", response_model=HistoricoDeContas)
def historico_de_contas(
    mes: str | None = Query(None, description="AAAA-MM"),
    apartamento_id: int | None = None,
    usuario_id: int | None = None,
    tipo: str | None = Query(None, description="mes, internet, luz ou agua"),
    db: Session = Depends(get_db),
):
    hoje = date.today()
    referencia = None
    if mes:
        referencia, mensagem = ler_referencia(mes)
        if mensagem:
            erro(mensagem)

    pessoa = None
    aptos_da_pessoa: set[int] = set()
    if usuario_id is not None:
        pessoa = db.get(Usuario, usuario_id)
        if pessoa is None or pessoa.administrador:
            erro("Morador(a) não encontrado(a).", 404)
        aptos_da_pessoa = {
            v.apartamento_id
            for v in db.query(UsuarioApartamento).filter(UsuarioApartamento.usuario_id == pessoa.id).all()
        }

    # ---------- Cobranças (cobrança do mês e internet) ----------
    consulta = (
        db.query(Cobranca)
        .join(Conta, Conta.id == Cobranca.conta_id)
        .filter(Conta.tipo != "energia")
    )
    if referencia:
        consulta = consulta.filter(Conta.referencia == referencia)
    if apartamento_id is not None:
        consulta = consulta.filter(Cobranca.apartamento_id == apartamento_id)
    cobrancas = consulta.all()
    if pessoa is not None:
        cobrancas = [c for c in cobrancas if mesmo_morador(pessoa.nome, c.morador_nome)]

    # Quem morava em cada apartamento em cada mês (para pôr o nome na conta de luz)
    nomes: dict[tuple[int, str], str] = {}
    consulta_nomes = (
        db.query(Cobranca.apartamento_id, Conta.referencia, Cobranca.morador_nome, Conta.tipo)
        .join(Conta, Conta.id == Cobranca.conta_id)
        .filter(Cobranca.morador_nome.isnot(None), Conta.tipo != "energia")
    )
    for apto_id, ref, nome, tipo_da_conta in consulta_nomes.all():
        if nome and ((apto_id, ref) not in nomes or tipo_da_conta == "aluguel"):
            nomes[(apto_id, ref)] = nome

    linhas: list[dict] = []
    grupos: dict[tuple[int, str, str], list[Cobranca]] = {}
    for c in cobrancas:
        if c.conta.tipo in TIPOS_DO_MES:
            grupos.setdefault((c.apartamento_id, c.conta.referencia, c.morador_nome or ""), []).append(c)
        elif c.conta.tipo == "internet":
            fora = None if c.morador_nome else "sem-morador"
            linhas.append({
                "chave": f"internet-{c.id}", "tipo": "internet", "referencia": c.conta.referencia,
                "apartamento_id": c.apartamento_id, "apartamento_numero": c.apartamento.numero,
                "morador_nome": c.morador_nome, "valor": c.valor, "vencimento": c.conta.vencimento,
                "paga": c.paga, "aberto": 0 if (c.paga or fora) else c.valor, "fora_da_soma": fora,
            })
    for (apto_id, ref, nome), itens in grupos.items():
        itens.sort(key=lambda c: ORDEM_ITENS.index(c.conta.tipo))
        # A cobrança do mês é exata, com os centavos
        total = sum(c.valor_centavos for c in itens)
        pago = sum(c.valor_centavos for c in itens if c.paga)
        aberto = max(0, total - pago)
        fora = None
        if not nome and not any(c.conta.tipo == "aluguel" for c in itens):
            agua = next((c for c in itens if c.conta.tipo == "agua"), None)
            pessoas = agua.qtd_moradores if agua and agua.qtd_moradores is not None else itens[0].apartamento.qtd_moradores
            fora = "sem-morador" if pessoas else "vazio"
            aberto = 0
        vencimento = next((c.conta.vencimento for c in itens if c.conta.tipo != "agua" and c.conta.vencimento), None)
        linhas.append({
            "chave": f"mes-{apto_id}-{ref}-{nome}", "tipo": "mes", "referencia": ref,
            "apartamento_id": apto_id, "apartamento_numero": itens[0].apartamento.numero,
            "morador_nome": nome or None, "valor": total / 100,
            "vencimento": vencimento or vencimento_do_mes(ref),
            "paga": aberto == 0 and not fora, "aberto": aberto / 100, "fora_da_soma": fora,
            "itens": [{"nome": c.conta.tipo_nome, "valor": c.valor} for c in itens],
        })

    # ---------- Contas de luz ----------
    consulta = db.query(Conta).filter(Conta.tipo == "energia", Conta.apartamento_id.isnot(None))
    if referencia:
        consulta = consulta.filter(Conta.referencia == referencia)
    if apartamento_id is not None:
        consulta = consulta.filter(Conta.apartamento_id == apartamento_id)
    luz = consulta.all()
    if pessoa is not None:
        # As contas de luz de cada apartamento em que ela morou, só do tempo em que morou lá.
        # Apartamento de hoje: da chegada (ou da 1ª cobrança) até a saída. Apartamento antigo
        # (trocou de apartamento): da 1ª à última cobrança com o nome dela lá.
        cobrancas_dela = [
            c for c in db.query(Cobranca).join(Conta, Conta.id == Cobranca.conta_id)
            .filter(Conta.tipo != "energia").all()
            if mesmo_morador(pessoa.nome, c.morador_nome)
        ]
        periodos: dict[int, tuple[str | None, str | None]] = {}
        for apto_id in {c.apartamento_id for c in cobrancas_dela} | aptos_da_pessoa:
            do_apto = [c for c in cobrancas_dela if c.apartamento_id == apto_id]
            if apto_id in aptos_da_pessoa:
                inicio = inicio_da_moradia(pessoa, do_apto)
                fim = pessoa.data_saida.strftime("%Y-%m") if pessoa.data_saida else None
            else:
                meses = [c.conta.referencia for c in do_apto]
                inicio, fim = min(meses), max(meses)
            periodos[apto_id] = (inicio, fim)

        def do_tempo_dela(conta: Conta) -> bool:
            inicio, fim = periodos.get(conta.apartamento_id, (None, None))
            return inicio is not None and conta.referencia >= inicio and (fim is None or conta.referencia <= fim)

        luz = [c for c in luz if do_tempo_dela(c)]
    for c in luz:
        linhas.append({
            "chave": f"luz-{c.id}", "tipo": "luz", "referencia": c.referencia,
            "apartamento_id": c.apartamento_id, "apartamento_numero": c.apartamento.numero,
            "morador_nome": pessoa.nome if pessoa is not None else nomes.get((c.apartamento_id, c.referencia)),
            "valor": c.valor_total_centavos / 100 if c.valor_total_centavos else None,
            "vencimento": c.situacao_vencimento or c.vencimento,
            "paga": c.situacao == "paga", "aberto": 0,
            "conta_id": c.id, "situacao": c.situacao_atual,
            "situacao_paga_em": c.situacao_paga_em, "situacao_conferida_em": c.situacao_conferida_em,
        })

    # ---------- Conta de água da Corsan (do prédio) ----------
    if apartamento_id is None and pessoa is None:
        consulta = db.query(Conta).filter(Conta.tipo == "agua", Conta.apartamento_id.is_(None))
        if referencia:
            consulta = consulta.filter(Conta.referencia == referencia)
        for c in consulta.all():
            if not c.arquivo and not c.situacao:
                continue  # conta montada só para guardar as cobranças importadas (sem a fatura)
            linhas.append({
                "chave": f"agua-{c.id}", "tipo": "agua", "referencia": c.referencia,
                "apartamento_id": None, "apartamento_numero": "Prédio", "morador_nome": None,
                "valor": c.valor_total_centavos / 100 if c.valor_total_centavos else None,
                "vencimento": c.situacao_vencimento or c.vencimento,
                "paga": c.situacao == "paga", "aberto": 0,
                "conta_id": c.id if c.arquivo else None, "situacao": c.situacao_atual,
                "situacao_paga_em": c.situacao_paga_em, "situacao_conferida_em": c.situacao_conferida_em,
            })

    if tipo:
        linhas = [l for l in linhas if l["tipo"] == tipo]

    # Comprovantes dos pagamentos informados (o mais recente de cada cobrança; os recusados não)
    comprovantes = {}
    for p in (db.query(PagamentoInformado)
              .filter(PagamentoInformado.arquivo.is_not(None), PagamentoInformado.situacao != "recusado")
              .order_by(PagamentoInformado.id)):
        comprovantes[(p.apartamento_id, p.referencia, p.tipo)] = p.id
    for linha in linhas:
        if linha["tipo"] in ("mes", "internet"):
            linha["comprovante_id"] = comprovantes.get((linha["apartamento_id"], linha["referencia"], linha["tipo"]))

    ordem_tipo = {"mes": 0, "internet": 1, "luz": 2, "agua": 3}
    # Mês mais recente primeiro; no mês, por apartamento: cobrança do mês, internet, luz
    linhas.sort(key=lambda l: (chave_numero(l["apartamento_numero"]), ordem_tipo[l["tipo"]]))
    linhas.sort(key=lambda l: l["referencia"], reverse=True)

    apartamentos = sorted(db.query(Apartamento).all(), key=lambda a: chave_numero(a.numero))
    moradores = sorted(
        db.query(Usuario).filter(Usuario.administrador.is_(False)).all(),
        key=lambda u: (u.data_saida is not None and u.data_saida < hoje, (u.nome or "").casefold()),
    )
    return {
        "linhas": linhas,
        "apartamentos": [{"id": a.id, "numero": a.numero} for a in apartamentos],
        "moradores": [{"id": u.id, "nome": u.nome, "saiu": u.data_saida is not None and u.data_saida < hoje}
                      for u in moradores],
    }


@router.get("/morador/{usuario_id}/word")
def historico_em_word(usuario_id: int, db: Session = Depends(get_db)):
    """Baixa o histórico do(a) morador(a) em Word, na tabela Data | Referência | ... | Total.

    Montado na hora a partir das cobranças com o nome da pessoa (de todos os apartamentos
    em que ela morou): cobrança gerada de novo ou excluída já sai atualizada no arquivo.
    """
    pessoa = db.get(Usuario, usuario_id)
    if pessoa is None or pessoa.administrador:
        erro("Morador(a) não encontrado(a).", 404)
    cobrancas = [c for c in db.query(Cobranca).join(Conta, Conta.id == Cobranca.conta_id).all()
                 if mesmo_morador(pessoa.nome, c.morador_nome)]
    aptos = sorted({c.apartamento.numero for c in cobrancas if c.apartamento}, key=chave_numero)
    titulo = f"Histórico de {pessoa.nome}" + (f" – Apto {' / '.join(aptos)}" if aptos else "")
    conteudo = gerar_docx(titulo, linhas_do_historico(cobrancas))
    nome = f"Historico - {pessoa.nome}.docx"
    return Response(
        conteudo,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f"attachment; filename=\"historico.docx\"; filename*=UTF-8''{quote(nome)}"},
    )
