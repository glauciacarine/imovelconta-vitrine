"""Histórico de contas na visão da administração (dados fictícios)."""

from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.historico_contas import HistoricoDeContas, historico_de_contas
from app.database import Base
from app.models import Apartamento, Cobranca, Conta, Usuario, UsuarioApartamento


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    s = sessionmaker(bind=engine)()
    a1, a2 = Apartamento(numero="101", ativo=True), Apartamento(numero="102", ativo=True)
    s.add_all([a1, a2])
    s.flush()
    ana = Usuario(nome="Ana Lima", senha_hash="x", ativo=False, administrador=False, principal=True,
                  data_chegada=date(2025, 1, 1), data_saida=date(2025, 2, 28))
    bia = Usuario(nome="Bia Souza", senha_hash="x", ativo=True, administrador=False, principal=True,
                  data_chegada=date(2025, 3, 1))
    s.add_all([ana, bia])
    s.flush()
    s.add_all([UsuarioApartamento(usuario_id=ana.id, apartamento_id=a1.id),
               UsuarioApartamento(usuario_id=bia.id, apartamento_id=a1.id)])
    for ref, nome, pago in (("2025-01", "Ana Lima", True), ("2025-02", "Ana Lima", True), ("2025-03", "Bia Souza", False)):
        for tipo, centavos in (("aluguel", 70000), ("agua", 5074), ("internet", 3000)):
            conta = Conta(tipo=tipo, referencia=ref, valor_total_centavos=centavos, arquivo="")
            conta.cobrancas.append(Cobranca(apartamento_id=a1.id, valor_centavos=centavos, morador_nome=nome,
                                            paga=pago or tipo == "agua"))
            s.add(conta)
        s.add(Conta(tipo="energia", referencia=ref, valor_total_centavos=9482, arquivo="x.pdf", apartamento_id=a1.id,
                    situacao="paga", situacao_vencimento=date(2025, 4, 4)))
    s.add(Conta(tipo="energia", referencia="2025-03", valor_total_centavos=0, arquivo="y.pdf", apartamento_id=a2.id))
    s.commit()
    return s


def consultar(db, **filtros):
    return HistoricoDeContas(**historico_de_contas(**{"mes": None, "apartamento_id": None, "usuario_id": None, "tipo": None,
                                                      **filtros}, db=db))


def test_por_mes_tem_cobranca_internet_e_luz_com_nome(db):
    h = consultar(db, mes="2025-03")
    assert [(l.tipo, l.apartamento_numero) for l in h.linhas] == [
        ("mes", "101"), ("internet", "101"), ("luz", "101"), ("luz", "102")]
    mes = h.linhas[0]
    assert mes.valor == 750.74 and mes.aberto == 700.0 and not mes.paga  # exato, com os centavos; água paga
    assert [i.nome for i in mes.itens] == ["Aluguel", "Água"]
    luz = h.linhas[2]
    assert luz.morador_nome == "Bia Souza" and luz.valor == 94.82 and luz.vencimento == date(2025, 4, 4)
    assert h.linhas[3].valor is None and h.linhas[3].morador_nome is None  # apartamento vazio


def test_por_morador_so_o_tempo_dela(db):
    ana = db.query(Usuario).filter_by(nome="Ana Lima").one()
    h = consultar(db, usuario_id=ana.id)
    assert {l.referencia for l in h.linhas} == {"2025-01", "2025-02"}  # a luz de março é da Bia
    assert {l.tipo for l in h.linhas} == {"mes", "internet", "luz"}
    assert [m.nome for m in h.moradores] == ["Bia Souza", "Ana Lima"]  # quem saiu vai para o fim
    assert h.moradores[1].saiu


def test_por_apartamento(db):
    h = consultar(db, apartamento_id=2)
    assert [(l.tipo, l.referencia) for l in h.linhas] == [("luz", "2025-03")]


def test_por_morador_inclui_o_apartamento_antigo(db):
    # A Bia morava no 102 em 2024 e trocou para o 101 (cadastro ligado só ao 101)
    bia = db.query(Usuario).filter_by(nome="Bia Souza").one()
    conta = Conta(tipo="aluguel", referencia="2024-12", valor_total_centavos=60000, arquivo="")
    conta.cobrancas.append(Cobranca(apartamento_id=2, valor_centavos=60000, morador_nome="Bia Souza", paga=True))
    db.add(conta)
    db.add(Conta(tipo="energia", referencia="2024-12", valor_total_centavos=5000, arquivo="z.pdf", apartamento_id=2))
    db.commit()
    h = consultar(db, usuario_id=bia.id)
    assert {(l.tipo, l.apartamento_numero, l.referencia) for l in h.linhas} >= {
        ("mes", "102", "2024-12"), ("luz", "102", "2024-12"), ("mes", "101", "2025-03")}


def test_fora_da_soma_e_conta_de_agua_da_corsan(db):
    # Cobrança do condomínio (sem aluguel e sem Morador): não é pendência
    conta = Conta(tipo="agua", referencia="2025-03", valor_total_centavos=20000, arquivo="corsan.pdf",
                  situacao="aberto", situacao_vencimento=date(2099, 1, 10))
    conta.cobrancas.append(Cobranca(apartamento_id=2, valor_centavos=5037, morador_nome=None, paga=False,
                                    qtd_moradores=0))
    db.add(conta)
    db.commit()
    h = consultar(db, mes="2025-03")
    fora = next(l for l in h.linhas if l.tipo == "mes" and l.apartamento_numero == "102")
    assert fora.fora_da_soma == "vazio" and fora.aberto == 0 and not fora.paga
    agua = next(l for l in h.linhas if l.tipo == "agua")
    assert (agua.apartamento_numero, agua.valor, agua.situacao, agua.conta_id) == ("Prédio", 200.0, "aberto", conta.id)
    assert [l.tipo for l in consultar(db, mes="2025-03", tipo="agua").linhas] == ["agua"]
    assert all(l.tipo == "luz" for l in consultar(db, tipo="luz").linhas)
