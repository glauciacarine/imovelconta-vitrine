from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.dependencias import administradora_da_api, erro, usuario_da_api
from app.api.acerto import montar_acerto
from app.api.pix import chaves_do_painel
from app.api.esquemas import ApartamentoDoMorador, Painel
from app.database import get_db
from app.models import (Apartamento, Aviso, Cobranca, CobrancaOculta, Conta, MoradiaAnterior, PagamentoInformado, Predio, Usuario,
                        UsuarioApartamento)
from app.regras import aluguel_vigente, chave_numero, mesmo_morador

router = APIRouter(tags=["Painel do(a) morador(a)"])


@router.get("/painel", response_model=Painel)
def painel(usuario: Usuario = Depends(usuario_da_api), db: Session = Depends(get_db)):
    return montar_painel(db, usuario)


@router.get(
    "/admin/moradores/{usuario_id}/painel",
    response_model=Painel,
    dependencies=[Depends(administradora_da_api)],
)
def painel_de_outra_pessoa(usuario_id: int, db: Session = Depends(get_db)):
    """A administração vê o painel exatamente como a moradora vê.

    Não troca o login: quem continua logado é o administrador, e o painel é só para olhar.
    """
    usuario = db.get(Usuario, usuario_id)
    if usuario is None:
        erro("Morador(a) não encontrado(a).", 404)
    return montar_painel(db, usuario)


def montar_painel(db: Session, usuario: Usuario) -> dict:
    if usuario.administrador:
        # O administrador não precisa morar no prédio. O painel dele mostra as
        # pendências (calculadas na tela, a partir das contas) e todos os avisos.
        apartamentos = []
    else:
        apartamentos = sorted(
            db.query(Apartamento)
            .join(UsuarioApartamento, UsuarioApartamento.apartamento_id == Apartamento.id)
            .filter(UsuarioApartamento.usuario_id == usuario.id)
            .all(),
            key=lambda a: chave_numero(a.numero),
        )

    # Avisos visíveis: os gerais e os do(s) apartamento(s) da pessoa (o administrador vê todos)
    ids = [a.id for a in apartamentos]
    avisos = db.query(Aviso).filter(Aviso.visivel == True)  # noqa: E712
    if not usuario.administrador:
        avisos = avisos.filter(or_(
            Aviso.apartamento_id.is_(None),
            Aviso.apartamentos.any(Apartamento.id.in_(ids)),
        ))
    avisos = (
        avisos
        .order_by(Aviso.posicao, Aviso.id.desc())
        .all()
    )

    predio = db.get(Predio, 1)
    endereco = predio if predio is not None and predio.preenchido else None

    # Contas: só a parte de cada apartamento da pessoa, das mais recentes para as mais antigas.
    # Só as cobranças com o nome dela: os meses em que o apartamento estava vazio (sem nome)
    # ou era de outra pessoa não aparecem. E nunca um mês antes da chegada dela.
    chegada = usuario.data_chegada.strftime("%Y-%m") if usuario.data_chegada else None
    # Apartamentos onde a pessoa já morou no prédio (troca de apartamento): o histórico de contas
    # de lá continua aparecendo, só no período em que ela morava lá
    anteriores = [] if usuario.administrador else (
        db.query(MoradiaAnterior).filter(MoradiaAnterior.usuario_id == usuario.id).all()
    )
    periodos: dict[int, list[tuple[str | None, str | None]]] = {i: [(chegada, None)] for i in ids}
    for m in anteriores:
        periodos.setdefault(m.apartamento_id, []).append(
            (m.data_chegada.strftime("%Y-%m") if m.data_chegada else None, m.data_saida.strftime("%Y-%m")))

    def no_periodo(apartamento_id: int, referencia: str, so_anteriores: bool = False) -> bool:
        lista = periodos.get(apartamento_id, [])
        if so_anteriores:
            lista = lista[1:] if apartamento_id in ids else lista
        return any((inicio is None or referencia >= inicio) and (fim is None or referencia <= fim)
                   for inicio, fim in lista)

    dos_apartamentos = (
        db.query(Cobranca)
        .join(Conta, Conta.id == Cobranca.conta_id)
        .filter(Cobranca.apartamento_id.in_(list(periodos)), Conta.tipo != "energia")
        .order_by(Conta.referencia.desc(), Conta.tipo, Cobranca.id)
        .all()
    )
    cobrancas = [
        c
        for c in dos_apartamentos
        if mesmo_morador(usuario.nome, c.morador_nome) and no_periodo(c.apartamento_id, c.conta.referencia)
    ]
    # Um mês só aparece para a moradora depois que o aluguel dele foi lançado: antes disso o mês
    # ainda está sendo montado (ex.: a água chegou primeiro) e fica só com a administração.
    todas_as_cobrancas = cobrancas  # para saber desde quando ela mora lá (luz)
    com_aluguel = {(c.apartamento_id, c.conta.referencia) for c in cobrancas if c.conta.tipo == "aluguel"}
    cobrancas = [c for c in cobrancas if (c.apartamento_id, c.conta.referencia) in com_aluguel]
    # "Mostrar cobrança" desmarcada no Resumo do mês: aquele mês daquele apartamento fica escondido
    ocultas = {(o.apartamento_id, o.referencia) for o in db.query(CobrancaOculta)}
    cobrancas = [c for c in cobrancas
                 if c.conta.tipo == "energia" or (c.apartamento_id, c.conta.referencia) not in ocultas]
    # Pagamento que a própria pessoa avisou e a administração confirmou: sempre aparece como Pago,
    # mesmo com o "Mostrar cobrança" desmarcado
    visiveis = {c.id for c in cobrancas} | _confirmadas(db, usuario, dos_apartamentos)
    cobrancas = [c for c in dos_apartamentos if c.id in visiveis]
    contas = [
        {
            "id": c.id,
            "conta_id": c.conta_id,
            "tipo": c.conta.tipo,
            "tipo_nome": c.conta.tipo_nome,
            "referencia": c.conta.referencia,
            "vencimento": c.conta.vencimento,
            "apartamento_numero": c.apartamento.numero,
            "valor": c.valor,
            # A moradora vê só a parte dela: a água num valor só (consumo + taxa juntos),
            # sem o total do prédio e sem o PDF da conta de água.
            "taxa": 0,
            "consumo": 0,
            "valor_total": c.valor,
            "tem_pdf": False,
            "paga": c.paga,
        }
        for c in cobrancas
    ]

    # Luz: só os PDFs do(s) apartamento(s) da pessoa, para ver e baixar. Só a partir de
    # quando ela mora lá (o mês da data de chegada ou a primeira cobrança com o nome dela,
    # o que vier antes): as contas de luz de quem morava antes não aparecem.
    inicio = inicio_da_moradia(usuario, [c for c in todas_as_cobrancas if c.apartamento_id in ids])
    luz = (
        db.query(Conta)
        .filter(Conta.tipo == "energia", Conta.apartamento_id.in_(list(periodos)))
        .order_by(Conta.referencia.desc(), Conta.id.desc())
        .all()
    )
    luz = [
        c for c in luz
        if (c.apartamento_id in ids and inicio is not None and c.referencia >= inicio)
        or no_periodo(c.apartamento_id, c.referencia, so_anteriores=True)
    ]
    contas_de_luz = [
        {
            "conta_id": c.id,
            "referencia": c.referencia,
            # o vencimento que o site mostrou na conferência; se não houver, o do PDF
            "vencimento": c.situacao_vencimento or c.vencimento,
            "valor": c.valor_total_centavos / 100 if c.valor_total_centavos else None,
            "apartamento_numero": c.apartamento.numero,
            "situacao": c.situacao_atual,
            "situacao_paga_em": c.situacao_paga_em,
            "situacao_conferida_em": c.situacao_conferida_em,
        }
        for c in luz
    ]

    if usuario.administrador:
        contas, contas_de_luz = [], []  # as cobranças de todos ficam em Contas e Histórico

    return {
        "usuario": usuario,
        "apartamentos": [_apartamento_do_morador(a, usuario) for a in apartamentos],
        "endereco": endereco,
        "avisos": avisos,
        "contas": contas,
        "contas_de_luz": contas_de_luz,
        "acerto": montar_acerto(db, usuario, somente_salvo=True),
        "pix": chaves_do_painel(db),
        # Pagamentos que a pessoa avisou e ainda esperam a confirmação da administração
        "pagamentos_informados": [] if usuario.administrador else [
            {"apartamento_id": p.apartamento_id, "referencia": p.referencia, "tipo": p.tipo}
            for p in db.query(PagamentoInformado).filter(
                PagamentoInformado.situacao == "pendente",
                PagamentoInformado.apartamento_id.in_([a.id for a in apartamentos]),
            )
        ],
    }


def _confirmadas(db: Session, usuario: Usuario, cobrancas: list[Cobranca]) -> set[int]:
    """As cobranças (ids) que a pessoa avisou que pagou e a administração confirmou.

    Cada item vale separado: a cobrança do mês e a internet. Só entra se o item estiver todo
    pago, e nunca com o nome de outra pessoa na cobrança.
    """
    confirmados = {
        (p.apartamento_id, p.referencia, p.tipo)
        for p in db.query(PagamentoInformado).filter(
            PagamentoInformado.usuario_id == usuario.id, PagamentoInformado.situacao == "confirmado")
    }
    itens: dict[tuple[int, str, str], list[Cobranca]] = {}
    for c in cobrancas:
        tipo = "internet" if c.conta.tipo == "internet" else "mes"
        chave = (c.apartamento_id, c.conta.referencia, tipo)
        if chave in confirmados:
            itens.setdefault(chave, []).append(c)
    return {
        c.id
        for item in itens.values()
        if all(c.paga and (not c.morador_nome or mesmo_morador(usuario.nome, c.morador_nome)) for c in item)
        for c in item
    }


def _apartamento_do_morador(apartamento: Apartamento, usuario: Usuario) -> ApartamentoDoMorador:
    """O apartamento como a pessoa vê. O aluguel mensal é o que vale para ela: o do mês de hoje
    ou, para quem ainda vai chegar, o do mês da chegada (nunca o de um mês antes de ela morar lá)."""
    dados = ApartamentoDoMorador.model_validate(apartamento)
    if usuario.administrador:
        return dados
    mes = date.today().strftime("%Y-%m")
    if usuario.data_chegada is not None:
        mes = max(mes, usuario.data_chegada.strftime("%Y-%m"))
    linha = aluguel_vigente(apartamento.alugueis, mes)
    valor = linha.valor_centavos / 100 if linha is not None and linha.valor_centavos else None
    return dados.model_copy(update={"valor_aluguel": valor})


def inicio_da_moradia(usuario: Usuario, cobrancas: list[Cobranca]) -> str | None:
    """Mês ("AAAA-MM") em que a pessoa começou a morar: o da data de chegada; sem ela, o da
    primeira cobrança com o nome dela. None = não dá para saber."""
    if usuario.data_chegada is not None:
        return usuario.data_chegada.strftime("%Y-%m")
    meses = [c.conta.referencia for c in cobrancas]
    return min(meses) if meses else None
