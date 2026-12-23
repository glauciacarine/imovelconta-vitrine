from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api import esquemas
from app.api.dependencias import administradora_da_api, erro
from app.database import get_db
from app.models import AluguelHistorico, Apartamento, Comodo, ItemEmprestado, TIPOS_ITEM, Usuario, UsuarioApartamento
from app.regras import (
    chave_numero,
    conferir_apartamento,
    conferir_uc_anterior,
    ler_area,
    ler_data,
    ler_quantidade_item,
    ler_valor_opcional,
    ler_vencimento,
    aviso_de_reajuste,
    motivo_para_nao_excluir_apartamento,
    sincronizar_aluguel_atual,
    situacao_do_aluguel,
)

VALORES_MENSAIS = {
    "valor_condominio": ("valor_condominio_centavos", "condomínio"),
    "valor_iptu": ("valor_iptu_centavos", "IPTU"),
    "valor_internet": ("valor_internet_centavos", "internet"),
}


def _gravar_valores_mensais(apartamento: Apartamento, dados: esquemas.ApartamentoEntrada) -> None:
    """Grava só os valores que vieram. Assim, telas que não mostram esses campos não os apagam."""
    if dados.divide_taxa_agua is not None:
        apartamento.divide_taxa_agua = dados.divide_taxa_agua
    if dados.proximo_reajuste is not None:
        data = None
        if dados.proximo_reajuste.strip():
            data, mensagem = ler_vencimento(dados.proximo_reajuste)  # mesma leitura de data
            if mensagem:
                erro("Data do próximo reajuste inválida.")
        if data != apartamento.proximo_reajuste:
            apartamento.proximo_reajuste = data
            apartamento.reajuste_resolvido = False  # data nova: o aviso volta a valer
    for campo, (coluna, nome) in VALORES_MENSAIS.items():
        texto = getattr(dados, campo)
        if texto is None:
            continue
        centavos, mensagem = ler_valor_opcional(texto)
        if mensagem:
            erro(f"Valor de {nome} inválido. Use, por exemplo, 1.200,00 (ou deixe vazio).")
        setattr(apartamento, coluna, centavos)

    # Medidas (m²)
    if dados.area_total_m2 is not None:
        area, mensagem = ler_area(dados.area_total_m2)
        if mensagem:
            erro(f"Área total: {mensagem}")
        apartamento.area_total_m2 = area
    if dados.comodos is not None:
        novos = []
        for posicao, comodo in enumerate(dados.comodos):
            nome = (comodo.nome or "").strip()[:50]
            if not nome:
                continue
            area, mensagem = ler_area(comodo.area_m2)
            if mensagem:
                erro(f"{nome}: {mensagem}")
            novos.append(Comodo(nome=nome, area_m2=area, posicao=posicao))
        apartamento.comodos = novos


# Todas as rotas daqui exigem administradora logada
router = APIRouter(
    prefix="/admin/apartamentos",
    tags=["Apartamentos"],
    dependencies=[Depends(administradora_da_api)],
)


def _buscar(db: Session, apartamento_id: int) -> Apartamento:
    apartamento = db.get(Apartamento, apartamento_id)
    if apartamento is None:
        erro("Apartamento não encontrado.", 404)
    return apartamento


@router.get("", response_model=list[esquemas.Apartamento])
def listar(db: Session = Depends(get_db)):
    """A ordenação das colunas é feita no Angular; aqui vai em ordem de número."""
    apartamentos = db.query(Apartamento).all()
    if any([sincronizar_aluguel_atual(a) for a in apartamentos]):
        db.commit()  # um valor futuro passou a valer
    # "Mora junto": o que está no cadastro de quem mora hoje no apartamento
    hoje = date.today()
    atuais = (
        db.query(Usuario, UsuarioApartamento.apartamento_id)
        .join(UsuarioApartamento, UsuarioApartamento.usuario_id == Usuario.id)
        .filter(Usuario.administrador.is_(False), Usuario.principal.is_(True), Usuario.moradores_junto.is_not(None))
        .all()
    )
    junto: dict[int, list[str]] = {}
    for pessoa, apartamento_id in atuais:
        if pessoa.data_saida is None or pessoa.data_saida > hoje:
            junto.setdefault(apartamento_id, []).append(pessoa.moradores_junto)
    for apartamento in apartamentos:
        apartamento.moradores_junto = "\n".join(junto.get(apartamento.id, [])) or None
    return sorted(apartamentos, key=lambda a: chave_numero(a.numero))


@router.get("/reajustes", response_model=list[esquemas.AvisoReajuste])
def reajustes_pendentes(db: Session = Depends(get_db)):
    """Avisos de reajuste do aluguel para as Pendências."""
    avisos = []
    for apartamento in db.query(Apartamento).all():
        data = aviso_de_reajuste(apartamento)
        if data is not None:
            sincronizar_aluguel_atual(apartamento)
            avisos.append({
                "apartamento_id": apartamento.id, "numero": apartamento.numero, "data": data,
                "valor_atual": apartamento.valor_aluguel,
            })
    return sorted(avisos, key=lambda a: (a["data"], chave_numero(a["numero"])))


def _detalhe(db: Session, apartamento: Apartamento) -> dict:
    if sincronizar_aluguel_atual(apartamento):
        db.commit()
    dados = esquemas.Apartamento.model_validate(apartamento).model_dump()
    dados["itens"] = [esquemas.Item.model_validate(i).model_dump() for i in apartamento.itens]
    linhas = sorted(apartamento.alugueis, key=lambda l: (l.desde is not None, l.desde, l.id), reverse=True)
    dados["alugueis"] = [
        {"id": l.id, "valor": l.valor_centavos / 100, "desde": l.desde, "situacao": situacao_do_aluguel(l, apartamento)}
        for l in linhas
    ]
    return dados


@router.post("/{apartamento_id}/alugueis", response_model=esquemas.ApartamentoDetalhe)
def registrar_aluguel(apartamento_id: int, dados: esquemas.AluguelEntrada, db: Session = Depends(get_db)):
    """Novo valor do aluguel a partir de um mês (fica no histórico)."""
    apartamento = _buscar(db, apartamento_id)
    centavos, mensagem = ler_valor_opcional(dados.valor)
    if mensagem or not centavos:
        erro("Valor do aluguel inválido. Use, por exemplo, 1.200,00.")
    texto = (dados.desde or "").strip()
    if len(texto) == 7:
        texto += "-01"  # "AAAA-MM": vale a partir do dia 1º
    desde, mensagem = ler_vencimento(texto)
    if mensagem or desde is None:
        erro("Informe a partir de quando o valor vale.")
    if any(l.desde == desde for l in apartamento.alugueis):
        erro("Já existe um valor a partir dessa data. Exclua o antigo antes, se quiser trocar.")
    apartamento.alugueis.append(AluguelHistorico(valor_centavos=centavos, desde=desde))
    sincronizar_aluguel_atual(apartamento)
    db.commit()
    db.refresh(apartamento)
    return _detalhe(db, apartamento)


@router.delete("/{apartamento_id}/alugueis/{linha_id}", response_model=esquemas.ApartamentoDetalhe)
def excluir_aluguel(apartamento_id: int, linha_id: int, db: Session = Depends(get_db)):
    apartamento = _buscar(db, apartamento_id)
    linha = next((l for l in apartamento.alugueis if l.id == linha_id), None)
    if linha is None:
        erro("Valor não encontrado no histórico.", 404)
    apartamento.alugueis.remove(linha)
    sincronizar_aluguel_atual(apartamento)
    db.commit()
    db.refresh(apartamento)
    return _detalhe(db, apartamento)


@router.post("/{apartamento_id}/reajuste/resolvido", response_model=esquemas.Ok)
def reajuste_resolvido(apartamento_id: int, db: Session = Depends(get_db)):
    """Botão "Já resolvi" das Pendências: o aviso some (até mudar a data do reajuste)."""
    apartamento = _buscar(db, apartamento_id)
    apartamento.reajuste_resolvido = True
    db.commit()
    return esquemas.Ok()


@router.post("", response_model=esquemas.Apartamento, status_code=201)
def criar(dados: esquemas.ApartamentoEntrada, db: Session = Depends(get_db)):
    numero, instalacao, quantidade, mensagem = conferir_apartamento(
        db, dados.numero, dados.instalacao_rge, dados.qtd_moradores
    )
    if mensagem:
        erro(mensagem)
    anterior, mensagem = conferir_uc_anterior(db, dados.instalacao_rge_anterior, instalacao)
    if mensagem:
        erro(mensagem)

    apartamento = Apartamento(
        numero=numero,
        descricao=(dados.descricao or "").strip() or None,
        instalacao_rge=instalacao,
        instalacao_rge_anterior=anterior,
        qtd_moradores=quantidade,
        ativo=dados.ativo,
    )
    _gravar_valores_mensais(apartamento, dados)
    # Aluguel do apartamento novo: vira a primeira linha do histórico
    centavos, mensagem = ler_valor_opcional(dados.valor_aluguel)
    if mensagem:
        erro("Valor de aluguel inválido. Use, por exemplo, 1.200,00 (ou deixe vazio).")
    if centavos:
        desde = None
        if (dados.aluguel_desde or "").strip():
            desde, mensagem = ler_vencimento(dados.aluguel_desde)
            if mensagem:
                erro("Data do aluguel inválida.")
        apartamento.alugueis.append(AluguelHistorico(valor_centavos=centavos, desde=desde))
    sincronizar_aluguel_atual(apartamento)
    db.add(apartamento)
    db.commit()
    return apartamento


@router.get("/tipos-item", response_model=list[esquemas.TipoItem])
def tipos_de_item():
    return [{"codigo": codigo, "nome": nome} for codigo, nome in TIPOS_ITEM.items()]


@router.get("/{apartamento_id}", response_model=esquemas.ApartamentoDetalhe)
def detalhar(apartamento_id: int, db: Session = Depends(get_db)):
    return _detalhe(db, _buscar(db, apartamento_id))


@router.put("/{apartamento_id}", response_model=esquemas.Apartamento)
def atualizar(apartamento_id: int, dados: esquemas.ApartamentoEntrada, db: Session = Depends(get_db)):
    apartamento = _buscar(db, apartamento_id)

    numero, instalacao, quantidade, mensagem = conferir_apartamento(
        db, dados.numero, dados.instalacao_rge, dados.qtd_moradores, ignorar_id=apartamento.id
    )
    if mensagem:
        erro(mensagem)
    texto_anterior = apartamento.instalacao_rge_anterior if dados.instalacao_rge_anterior is None else dados.instalacao_rge_anterior
    anterior, mensagem = conferir_uc_anterior(db, texto_anterior, instalacao, ignorar_id=apartamento.id)
    if mensagem:
        erro(mensagem)

    apartamento.numero = numero
    apartamento.descricao = (dados.descricao or "").strip() or None
    apartamento.instalacao_rge = instalacao
    apartamento.instalacao_rge_anterior = anterior
    apartamento.qtd_moradores = quantidade
    apartamento.ativo = dados.ativo
    _gravar_valores_mensais(apartamento, dados)
    db.commit()
    return apartamento


@router.delete("/{apartamento_id}", response_model=esquemas.Ok)
def excluir(apartamento_id: int, db: Session = Depends(get_db)):
    apartamento = _buscar(db, apartamento_id)

    motivo = motivo_para_nao_excluir_apartamento(db, apartamento)
    if motivo:
        erro(motivo, 409)  # 409 = conflito: existem dados ligados ao apartamento

    db.delete(apartamento)
    db.commit()
    return esquemas.Ok()


# ---------- Itens emprestados ----------

def _preencher_item(item: ItemEmprestado, dados: esquemas.ItemEntrada) -> None:
    """Confere os dados do formulário e grava no item (novo ou já existente)."""
    nome = dados.nome.strip()
    if not nome:
        erro("Informe o nome do item.")

    quantidade, mensagem = ler_quantidade_item(dados.quantidade)
    if mensagem:
        erro(mensagem)

    entrega, mensagem = ler_data(dados.data_entrega)
    if mensagem:
        erro(mensagem)

    item.nome = nome
    item.tipo = dados.tipo if dados.tipo in TIPOS_ITEM else "outro"
    item.descricao = (dados.descricao or "").strip() or None
    item.numero_serie = (dados.numero_serie or "").strip() or None
    item.data_entrega = entrega
    item.quantidade = quantidade


@router.post("/{apartamento_id}/itens", response_model=esquemas.Item, status_code=201)
def adicionar_item(apartamento_id: int, dados: esquemas.ItemEntrada, db: Session = Depends(get_db)):
    apartamento = _buscar(db, apartamento_id)
    item = ItemEmprestado(apartamento_id=apartamento.id)
    _preencher_item(item, dados)
    db.add(item)
    db.commit()
    return item


@router.put("/{apartamento_id}/itens/{item_id}", response_model=esquemas.Item)
def editar_item(apartamento_id: int, item_id: int, dados: esquemas.ItemEntrada, db: Session = Depends(get_db)):
    item = db.get(ItemEmprestado, item_id)
    if item is None or item.apartamento_id != apartamento_id:
        erro("Item não encontrado.", 404)

    _preencher_item(item, dados)
    db.commit()
    return item


@router.delete("/{apartamento_id}/itens/{item_id}", response_model=esquemas.Ok)
def excluir_item(apartamento_id: int, item_id: int, db: Session = Depends(get_db)):
    item = db.get(ItemEmprestado, item_id)
    if item is None or item.apartamento_id != apartamento_id:
        erro("Item não encontrado.", 404)

    db.delete(item)
    db.commit()
    return esquemas.Ok()
