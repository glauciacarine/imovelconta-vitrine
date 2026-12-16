"""Acerto de saída do(a) morador(a) responsável.

A administração abre o acerto (já vem com os valores do cadastro do apartamento e a
última conta de água), completa a última conta de luz e os itens (pintura, mão de obra,
limpeza, danos, descontos) e salva. Depois de salvo, a pessoa vê o acerto no painel dela.
O cálculo está em app/regras.py (calcular_acerto).
"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api import esquemas
from app.api.dependencias import administradora_da_api, erro
from app.database import get_db
from app.models import AcertoItem, AcertoSaida, Apartamento, Cobranca, Conta, Usuario
from app.regras import (agua_remanescente, aluguel_vigente, apartamento_da_pessoa, calcular_acerto, ler_leitura_luz,
                        ler_valor_em_centavos)

router = APIRouter(prefix="/admin/moradores", tags=["Acerto de saída"], dependencies=[Depends(administradora_da_api)])


def ultima_agua_do_apartamento(db: Session, apartamento_id: int | None, ate: str | None = None) -> int:
    """Parte do apartamento na última conta de água lançada (centavos), até o mês "ate" (AAAA-MM)."""
    if apartamento_id is None:
        return 0
    consulta = (
        db.query(Cobranca)
        .join(Conta, Conta.id == Cobranca.conta_id)
        .filter(Conta.tipo == "agua", Cobranca.apartamento_id == apartamento_id)
    )
    if ate:
        consulta = consulta.filter(Conta.referencia <= ate)
    cobranca = consulta.order_by(Conta.referencia.desc(), Conta.id.desc()).first()
    return cobranca.valor_centavos if cobranca else 0


def montar_acerto(db: Session, usuario: Usuario, somente_salvo: bool = False) -> dict | None:
    """O acerto da pessoa: o salvo ou, se não houver, a sugestão com os valores do cadastro.

    somente_salvo (painel do(a) morador(a)): só o acerto salvo E marcado para mostrar à pessoa.
    """
    acerto = db.query(AcertoSaida).filter(AcertoSaida.usuario_id == usuario.id).first()
    if somente_salvo and (acerto is None or not acerto.visivel_morador):
        return None

    if acerto is not None:
        apartamento = db.get(Apartamento, acerto.apartamento_id) if acerto.apartamento_id else None
        entrada = {
            "aluguel": acerto.aluguel_centavos, "iptu": acerto.iptu_centavos,
            "internet": acerto.internet_centavos, "condominio": acerto.condominio_centavos,
            "agua": acerto.agua_centavos,
        }
        luz = (acerto.leitura_ultima_conta, acerto.kwh_ultima_conta, acerto.valor_ultima_conta_centavos)
        itens = [(i.descricao, i.valor_centavos, i.devolver) for i in acerto.itens]
        observacao, atualizado_em = acerto.observacao, acerto.atualizado_em
    else:
        apartamento_id = apartamento_da_pessoa(db, usuario.id)
        apartamento = db.get(Apartamento, apartamento_id) if apartamento_id else None
        a = apartamento
        vigente = None
        if a is not None and usuario.data_saida is not None:
            vigente = aluguel_vigente(a.alugueis, usuario.data_saida.strftime("%Y-%m"))
        entrada = {
            "aluguel": vigente.valor_centavos if vigente else ((a and a.valor_aluguel_centavos) or 0), "iptu": (a and a.valor_iptu_centavos) or 0,
            "internet": (a and a.valor_internet_centavos) or 0,
            "condominio": (a and a.valor_condominio_centavos) or 0,
            "agua": 0,  # preenchida abaixo: a sugestão pela última conta de água
        }
        luz = (None, None, None)
        itens = []
        observacao, atualizado_em = None, None

    # Água remanescente: a parte do apto na última conta ÷ 30 × dias morados (sugestão; editável)
    mes_saida = usuario.data_saida.strftime("%Y-%m") if usuario.data_saida else None
    agua_ultima = ultima_agua_do_apartamento(db, apartamento.id if apartamento else None, mes_saida)
    agua_sugerida = agua_remanescente(agua_ultima, usuario.data_saida) if usuario.data_saida else 0
    if acerto is None:
        entrada["agua"] = agua_sugerida

    resposta = {
        "salvo": acerto is not None,
        "usuario_id": usuario.id,
        "morador_nome": usuario.nome,
        "apartamento_numero": apartamento.numero if apartamento else None,
        "data_saida": usuario.data_saida,
        "leitura_saida": usuario.leitura_luz_saida,
        **{k: v / 100 for k, v in entrada.items()},
        "agua_ultima_conta": agua_ultima / 100,
        "agua_sugerida": agua_sugerida / 100,
        "leitura_ultima_conta": luz[0],
        "kwh_ultima_conta": luz[1],
        "valor_ultima_conta": None if luz[2] is None else luz[2] / 100,
        "observacao": observacao,
        "visivel_morador": bool(acerto and acerto.visivel_morador),
        "itens": [{"descricao": d, "valor": v / 100, "devolver": dev} for d, v, dev in itens],
        "atualizado_em": atualizado_em,
    }

    if usuario.data_saida is None:
        resposta["avisos"] = ["Preencha a data de saída no cadastro do(a) morador(a) (seção Mudança)."]
        return resposta

    r = calcular_acerto(
        usuario.data_saida, **entrada,
        agua_ultima_conta=agua_ultima,
        leitura_saida=usuario.leitura_luz_saida,
        leitura_ultima_conta=luz[0], kwh_ultima_conta=luz[1], valor_ultima_conta=luz[2],
        itens=itens,
    )

    def em_reais(linhas):
        return [{"descricao": l["descricao"], "conta": l["conta"], "valor": l["valor_centavos"] / 100} for l in linhas]

    resposta.update({
        "dias_mes": r["dias_mes"], "dias_morados": r["dias_morados"], "dias_nao_morados": r["dias_nao_morados"],
        "informativo": em_reais(r["informativo"]),
        "cobrar": em_reais(r["cobrar"]), "devolver": em_reais(r["devolver"]),
        "total_cobrar": r["total_cobrar_centavos"] / 100, "total_devolver": r["total_devolver_centavos"] / 100,
        "diferenca": r["diferenca_centavos"] / 100, "saldo": r["saldo_centavos"] / 100,
        "avisos": r["avisos"],
    })
    return resposta


def _buscar_pessoa(db: Session, usuario_id: int) -> Usuario:
    usuario = db.get(Usuario, usuario_id)
    if usuario is None or usuario.administrador:
        erro("Morador(a) não encontrado(a).", 404)
    return usuario


def _valor(texto, nome: str) -> int:
    """Valor em reais ("900,00") → centavos. Vazio ou zero → 0."""
    if texto is None or not str(texto).strip() or str(texto).strip().strip("R$ ").replace(",", "").replace(".", "").strip("0") == "":
        return 0
    centavos, mensagem = ler_valor_em_centavos(texto)
    if mensagem:
        erro(f"{nome}: {mensagem}")
    return centavos


@router.get("/{usuario_id}/acerto", response_model=esquemas.Acerto)
def ver_acerto(usuario_id: int, db: Session = Depends(get_db)):
    return montar_acerto(db, _buscar_pessoa(db, usuario_id))


@router.post("/{usuario_id}/acerto/simular", response_model=esquemas.Acerto)
def simular_acerto(usuario_id: int, dados: esquemas.AcertoEntrada, db: Session = Depends(get_db)):
    """Calcula com os dados do formulário sem salvar (a pessoa não vê nada ainda)."""
    ja_salvo = db.query(AcertoSaida).filter(AcertoSaida.usuario_id == usuario_id).first() is not None
    resposta = salvar_acerto(usuario_id, dados, db, gravar=False)
    resposta["salvo"] = ja_salvo
    return resposta


@router.put("/{usuario_id}/acerto", response_model=esquemas.Acerto)
def salvar_acerto(usuario_id: int, dados: esquemas.AcertoEntrada, db: Session = Depends(get_db), gravar: bool = True):
    usuario = _buscar_pessoa(db, usuario_id)
    if usuario.data_saida is None:
        erro("Preencha a data de saída no cadastro do(a) morador(a) antes de fazer o acerto.")

    acerto = db.query(AcertoSaida).filter(AcertoSaida.usuario_id == usuario.id).first()
    if acerto is None:
        acerto = AcertoSaida(usuario_id=usuario.id, apartamento_id=apartamento_da_pessoa(db, usuario.id))
        db.add(acerto)

    acerto.aluguel_centavos = _valor(dados.aluguel, "Aluguel")
    acerto.iptu_centavos = _valor(dados.iptu, "IPTU")
    acerto.internet_centavos = _valor(dados.internet, "Internet")
    acerto.condominio_centavos = _valor(dados.condominio, "Condomínio")
    acerto.agua_centavos = _valor(dados.agua, "Água")

    if dados.leitura_saida is not None:
        leitura_saida, mensagem = ler_leitura_luz(dados.leitura_saida)
        if mensagem:
            erro(mensagem)
        usuario.leitura_luz_saida = leitura_saida  # a leitura na saída fica no cadastro da pessoa

    leitura, mensagem = ler_leitura_luz(dados.leitura_ultima_conta)
    if mensagem:
        erro(mensagem)
    kwh, mensagem = ler_leitura_luz(dados.kwh_ultima_conta)
    if mensagem:
        erro("kWh da última conta inválido. Use só números, por exemplo 150.")
    if kwh == 0:
        erro("O kWh da última conta não pode ser zero.")
    valor_luz = _valor(dados.valor_ultima_conta, "Valor da última conta de luz") or None
    acerto.leitura_ultima_conta, acerto.kwh_ultima_conta, acerto.valor_ultima_conta_centavos = leitura, kwh, valor_luz

    acerto.observacao = (dados.observacao or "").strip()[:1000] or None
    acerto.visivel_morador = dados.visivel_morador

    acerto.itens.clear()
    for posicao, item in enumerate(dados.itens):
        descricao = item.descricao.strip()
        valor = _valor(item.valor, descricao or "Item")
        if not descricao and not valor:
            continue  # linha em branco
        if not descricao:
            erro("Informe a descrição de cada item.")
        if not valor:
            erro(f"Informe o valor de \"{descricao}\".")
        acerto.itens.append(AcertoItem(descricao=descricao[:150], valor_centavos=valor, devolver=item.devolver, posicao=posicao))

    if not gravar:
        db.flush()
        resposta = montar_acerto(db, usuario)
        db.rollback()
        return resposta
    db.commit()
    db.refresh(usuario)
    return montar_acerto(db, usuario)


@router.delete("/{usuario_id}/acerto", response_model=esquemas.Ok)
def excluir_acerto(usuario_id: int, db: Session = Depends(get_db)):
    acerto = db.query(AcertoSaida).filter(AcertoSaida.usuario_id == usuario_id).first()
    if acerto is not None:
        db.delete(acerto)
        db.commit()
    return esquemas.Ok()
