"""Sugestões de apartamentos anteriores, a partir das cobranças já lançadas.

Cada cobrança guarda o apartamento e o nome de quem morava no mês. Quando o nome da pessoa
aparece num apartamento diferente do atual (ou antes da chegada no atual), e o período ainda
não está no histórico dela (MoradiaAnterior), vira uma sugestão. Nada é gravado aqui: a
administração confere e registra.
"""
from collections import Counter, defaultdict
from datetime import timedelta

from sqlalchemy.orm import Session

from app.models import TIPOS_COBRANCA_DO_MES, Apartamento, Cobranca, Conta, MoradiaAnterior, SugestaoIgnorada, Usuario
from app.regras import apartamento_da_pessoa, mesmo_morador


def _numero(ref: str) -> int:
    ano, mes = ref.split("-")
    return int(ano) * 12 + int(mes) - 1


def _ref(numero: int) -> str:
    return f"{numero // 12:04d}-{numero % 12 + 1:02d}"


def sugestoes_por_pessoa(db: Session, usuarios: list[Usuario]) -> dict[int, list[dict]]:
    """{usuario_id: [{apartamento_id, apartamento_numero, de, ate, meses, pessoas}]}. Só moradores(as)."""
    pessoas = [u for u in usuarios if not u.administrador and u.nome]
    if not pessoas:
        return {}
    linhas = (
        db.query(Cobranca.apartamento_id, Cobranca.morador_nome, Cobranca.qtd_moradores, Conta.referencia, Conta.tipo)
        .join(Conta, Conta.id == Cobranca.conta_id)
        .filter(Conta.tipo.in_(TIPOS_COBRANCA_DO_MES + ("internet",)), Cobranca.morador_nome.is_not(None))
        .all()
    )
    por_nome: dict[str, list] = defaultdict(list)
    for linha in linhas:
        por_nome[linha.morador_nome].append(linha)
    numeros = {a.id: a.numero for a in db.query(Apartamento).all()}
    # Períodos já no histórico. Vão até o mês do dia seguinte à saída: na troca no dia 1º,
    # a cobrança daquele mês no apartamento antigo ainda pode ter saído no nome dela.
    anteriores = defaultdict(list)
    for m in db.query(MoradiaAnterior).all():
        anteriores[m.usuario_id].append((
            m.apartamento_id, m.data_chegada.strftime("%Y-%m") if m.data_chegada else None,
            (m.data_saida + timedelta(days=1)).strftime("%Y-%m")))
    ignoradas = defaultdict(list)
    for i in db.query(SugestaoIgnorada).all():
        ignoradas[i.usuario_id].append((i.apartamento_id, i.de, i.ate))

    resultado: dict[int, list[dict]] = {}
    for pessoa in pessoas:
        atual = apartamento_da_pessoa(db, pessoa.id)
        chegada = pessoa.data_chegada.strftime("%Y-%m") if pessoa.data_chegada else None
        meses: dict[int, set[str]] = defaultdict(set)
        pessoas_agua: dict[tuple[int, str], float] = {}
        dela = [linha for nome, lista in por_nome.items() if mesmo_morador(pessoa.nome, nome) for linha in lista]
        for apto, _nome, qtd, referencia, tipo in dela:
            if apto == atual and (chegada is None or referencia >= chegada):
                continue  # é a moradia de hoje
            if any(a == apto and (de is None or referencia >= de) and referencia <= ate
                   for a, de, ate in anteriores[pessoa.id] + ignoradas[pessoa.id]):
                continue  # já está no histórico (ou foi ignorado)
            meses[apto].add(referencia)
            if tipo == "agua" and qtd is not None:
                pessoas_agua[(apto, referencia)] = qtd

        sugestoes = []
        for apto, refs in meses.items():
            ordenados = sorted(_numero(r) for r in refs)
            # períodos seguidos; mais de um mês faltando no meio separa em duas sugestões
            blocos, inicio, anterior = [], ordenados[0], ordenados[0]
            for n in ordenados[1:]:
                if n - anterior > 2:
                    blocos.append((inicio, anterior))
                    inicio = n
                anterior = n
            blocos.append((inicio, anterior))
            for de, ate in blocos:
                no_bloco = [r for r in refs if de <= _numero(r) <= ate]
                contagem = Counter(pessoas_agua[(apto, r)] for r in no_bloco if (apto, r) in pessoas_agua)
                sugestoes.append({
                    "apartamento_id": apto, "apartamento_numero": numeros[apto],
                    "de": _ref(de), "ate": _ref(ate), "meses": len(no_bloco),
                    "pessoas": contagem.most_common(1)[0][0] if contagem else None,
                })
        if sugestoes:
            resultado[pessoa.id] = sorted(sugestoes, key=lambda s: s["de"], reverse=True)
    return resultado
