"""Gerar de novo as cobranças do mês e o histórico em Word."""

import io
import zipfile
from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import contas, esquemas
from app.api.contas import gerar_cobrancas_do_mes, refazer_cobrancas_do_mes
from app.database import Base
from app.historico_word import gerar_docx, linhas_do_historico, valor_br
from app.models import AluguelHistorico, Apartamento, Cobranca, Conta, Usuario, UsuarioApartamento


class DiaFixo(date):
    """Para os testes, hoje é sempre 15/12/2026: o resultado não muda com o passar do tempo."""

    @classmethod
    def today(cls):
        return cls(2026, 12, 15)


@pytest.fixture
def db(monkeypatch):
    monkeypatch.setattr(contas, "date", DiaFixo)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    s = sessionmaker(bind=engine)()
    apto = Apartamento(numero="102", ativo=True, valor_iptu_centavos=3000, valor_internet_centavos=3500)
    apto.alugueis = [AluguelHistorico(valor_centavos=90000, desde=date(2026, 1, 1))]
    s.add(apto)
    s.flush()
    ana = Usuario(nome="Ana Souza", senha_hash="x", ativo=True, administrador=False, principal=True,
                  data_chegada=date(2026, 1, 1))
    s.add(ana)
    s.flush()
    s.add(UsuarioApartamento(usuario_id=ana.id, apartamento_id=apto.id))
    s.commit()
    return s


def test_gerar_de_novo_atualiza_o_mesmo_mes_sem_duplicar(db):
    gerar_cobrancas_do_mes(esquemas.GerarMes(referencia="2027-01"), db)
    iptu = db.query(Conta).filter_by(tipo="iptu").one()
    iptu.cobrancas[0].paga = True
    apto = db.query(Apartamento).one()
    apto.valor_iptu_centavos = 4250  # corrigiu o IPTU depois de gerar
    db.commit()

    resultado = refazer_cobrancas_do_mes(esquemas.GerarMes(referencia="2027-01"), db)
    assert "1 atualizada" in resultado["mensagem"]
    iptu = db.query(Conta).filter_by(tipo="iptu").one()
    assert iptu.cobrancas[0].valor_centavos == 4250 and iptu.valor_total_centavos == 4250
    assert iptu.cobrancas[0].paga  # o "Paga" continua
    assert db.query(Conta).filter_by(referencia="2027-01").count() == 3  # aluguel, IPTU, internet: sem duplicar

    assert "Nada mudou" in refazer_cobrancas_do_mes(esquemas.GerarMes(referencia="2027-01"), db)["mensagem"]


def test_gerar_de_novo_tira_o_que_nao_cobra_mais(db):
    gerar_cobrancas_do_mes(esquemas.GerarMes(referencia="2027-01"), db)
    db.query(Apartamento).one().valor_internet_centavos = None
    db.commit()
    refazer_cobrancas_do_mes(esquemas.GerarMes(referencia="2027-01"), db)
    assert db.query(Conta).filter_by(tipo="internet").count() == 0


def test_word_no_formato_da_tabela(db):
    gerar_cobrancas_do_mes(esquemas.GerarMes(referencia="2027-01"), db)
    agua = Conta(tipo="agua", referencia="2027-01", valor_total_centavos=8074, arquivo="x.pdf")
    agua.cobrancas.append(Cobranca(apartamento_id=db.query(Apartamento).one().id, valor_centavos=8074,
                                   morador_nome="Ana Souza"))
    db.add(agua)
    db.commit()
    linhas = linhas_do_historico(db.query(Cobranca).all())
    assert linhas == [["01/01/2027", "Janeiro", "900,00", "80,74", "0,00", "30,00", "35,00", "1045,74"]]
    arquivo = gerar_docx("Histórico de Ana Souza – Apto 102", linhas)
    with zipfile.ZipFile(io.BytesIO(arquivo)) as z:
        xml = z.read("word/document.xml").decode()
    assert "1045,74" in xml and "Referência" in xml and "Janeiro" in xml


def test_valor_br():
    assert valor_br(19286) == "192,86" and valor_br(101574) == "1015,74" and valor_br(0) == "0,00"


def test_nao_refaz_mes_antigo(db):
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as falha:
        refazer_cobrancas_do_mes(esquemas.GerarMes(referencia="2025-03"), db)
    assert "mês passado, o atual e os próximos" in falha.value.detail


def test_marcar_paga_com_data_opcional(db):
    from datetime import date as _d
    from app.api.contas import marcar_paga
    from app.models import Cobranca
    gerar_cobrancas_do_mes(esquemas.GerarMes(referencia="2027-01"), db)
    cobranca = db.query(Cobranca).first()
    assert cobranca is not None
    marcar_paga(cobranca.id, esquemas.MarcarPaga(paga=True), db)
    assert cobranca.paga and cobranca.paga_em is None          # sem data: só "paga"
    marcar_paga(cobranca.id, esquemas.MarcarPaga(paga=True, paga_em=_d(2026, 12, 10)), db)
    assert cobranca.paga_em == _d(2026, 12, 10)                # com a data escolhida
    marcar_paga(cobranca.id, esquemas.MarcarPaga(paga=False, paga_em=_d(2026, 12, 10)), db)
    assert not cobranca.paga and cobranca.paga_em is None      # desfazer limpa a data


def test_painel_mostra_comodos_sem_os_m2_de_cada_um(db):
    from app.api.painel import _apartamento_do_morador
    from app.models import Comodo
    apto = db.query(Apartamento).first()
    apto.area_total_m2 = 38.4
    apto.comodos = [Comodo(nome="Quarto 1", area_m2=9.5, posicao=0), Comodo(nome="Banheiro", area_m2=3.1, posicao=1)]
    db.commit()
    ana = db.query(Usuario).first()
    dados = _apartamento_do_morador(apto, ana).model_dump()
    assert dados["area_total_m2"] == 38.4
    assert dados["comodos"] == [{"nome": "Quarto 1"}, {"nome": "Banheiro"}]  # sem area_m2
