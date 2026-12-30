"""O pagamento avisado pela moradora e confirmado pela administração sempre aparece como Pago."""

from app.api.contas import mostrar_cobranca
from app.api.esquemas import MostrarCobranca
from app.api.pagamentos import Confirmar, confirmar, recusar
from app.api.painel import montar_painel
from app.models import Apartamento, Cobranca, Conta, PagamentoInformado, Usuario
from tests.test_mes_so_com_aluguel import db, lancar  # noqa: F401

MES = "2027-01"


def avisar(db, tipo="mes"):
    aviso = PagamentoInformado(usuario_id=db.query(Usuario).one().id, apartamento_id=db.query(Apartamento).one().id,
                               referencia=MES, tipo=tipo)
    db.add(aviso)
    db.commit()
    return aviso.id


def esconder(db):
    mostrar_cobranca(MostrarCobranca(apartamento_id=db.query(Apartamento).one().id, referencia=MES, mostrar=False), db)


def ve(db):
    return sorted((c["tipo"], c["paga"]) for c in montar_painel(db, db.query(Usuario).one())["contas"])


def preparar(db):
    for tipo, valor in (("aluguel", 150000), ("agua", 8074), ("internet", 3500)):
        lancar(db, tipo, MES, valor)


def test_confirmado_aparece_pago_mesmo_com_mostrar_desmarcado(db):  # noqa: F811
    preparar(db)
    aviso = avisar(db)
    esconder(db)
    assert ve(db) == []  # avisado, mas ainda não conferido: continua escondido
    confirmar(aviso, Confirmar(), db)
    assert ve(db) == [("agua", True), ("aluguel", True)]  # a internet tem a confirmação dela


def test_internet_confirmada_aparece_separada(db):  # noqa: F811
    preparar(db)
    aviso = avisar(db, "internet")
    esconder(db)
    confirmar(aviso, Confirmar(), db)
    assert ve(db) == [("internet", True)]


def test_confirmado_com_a_cobranca_visivel_nao_repete(db):  # noqa: F811
    preparar(db)
    confirmar(avisar(db), Confirmar(), db)
    assert ve(db) == [("agua", True), ("aluguel", True), ("internet", False)]


def test_recusado_ou_desfeito_continua_escondido(db):  # noqa: F811
    preparar(db)
    esconder(db)
    recusar(avisar(db), db)
    assert ve(db) == []
    confirmar(avisar(db), Confirmar(), db)
    aluguel = db.query(Cobranca).join(Conta).filter(Conta.tipo == "aluguel").one()
    aluguel.paga = False  # "Desfazer" no Resumo do mês
    db.commit()
    assert ve(db) == []


def test_cobranca_com_o_nome_de_outra_pessoa_nao_aparece(db):  # noqa: F811
    preparar(db)
    confirmar(avisar(db), Confirmar(), db)
    for cobranca in db.query(Cobranca):
        cobranca.morador_nome = "Bia Lima"
    db.commit()
    assert ve(db) == []
