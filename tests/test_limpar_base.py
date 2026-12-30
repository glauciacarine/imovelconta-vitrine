"""Limpeza da base: sai o movimento e os moradores antigos; ficam pessoas atuais e apartamentos."""

from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.limpar_base as limpeza
from app.database import Base
from app.models import (
    AcertoSaida, AguaPendente, AluguelHistorico, Apartamento, Aviso, Cobranca, Conta, PedidoSenha, Usuario,
    UsuarioApartamento, avisos_apartamentos,
)

HOJE = date(2026, 12, 22)


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(limpeza, "PASTA_CONTAS", tmp_path)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    s = sessionmaker(bind=engine)()
    apto = Apartamento(numero="101", ativo=True, valor_condominio_centavos=15000)
    apto.alugueis = [AluguelHistorico(valor_centavos=80000, desde=date(2024, 1, 1)),
                     AluguelHistorico(valor_centavos=90000, desde=date(2026, 3, 1)),   # o de hoje
                     AluguelHistorico(valor_centavos=95000, desde=date(2027, 3, 1))]   # reajuste futuro
    s.add(apto)
    s.flush()
    atual = Usuario(nome="Atual", senha_hash="x", ativo=True, administrador=False)
    futura = Usuario(nome="Sai depois", senha_hash="x", ativo=True, administrador=False, data_saida=date(2027, 1, 10))
    antiga = Usuario(nome="Antiga", senha_hash="x", ativo=False, administrador=False, data_saida=date(2026, 10, 31))
    adm = Usuario(nome="Adm", senha_hash="x", ativo=True, administrador=True, data_saida=date(2025, 1, 1))
    s.add_all([atual, futura, antiga, adm])
    s.flush()
    s.add_all([UsuarioApartamento(usuario_id=atual.id, apartamento_id=apto.id),
               UsuarioApartamento(usuario_id=antiga.id, apartamento_id=apto.id),
               PedidoSenha(usuario_id=antiga.id), PedidoSenha(usuario_id=atual.id),
               AcertoSaida(usuario_id=antiga.id, apartamento_id=apto.id),
               Aviso(titulo="Aviso", texto="Texto", apartamento_id=apto.id, apartamentos=[apto])])
    (tmp_path / "conta.pdf").write_bytes(b"%PDF-")
    (tmp_path / "pendente.pdf").write_bytes(b"%PDF-")
    conta = Conta(tipo="agua", referencia="2026-12", valor_total_centavos=1000, arquivo="conta.pdf")
    conta.cobrancas.append(Cobranca(apartamento_id=apto.id, valor_centavos=1000))
    s.add_all([conta, AguaPendente(referencia="2027-01", valor_total_centavos=1, taxa_servico_centavos=0,
                                   arquivo="pendente.pdf")])
    s.commit()
    return s


def test_so_mostrar_nao_apaga_nada(db):
    resumo = limpeza.limpar(db, HOJE)
    assert resumo["contas"] == 1 and resumo["moradores_antigos"] == 1 and resumo["alugueis_antigos"] == 1
    assert db.query(Conta).count() == 1 and db.query(Usuario).count() == 4


def test_apaga_o_movimento_e_mantem_pessoas_atuais(db, tmp_path):
    limpeza.limpar(db, HOJE, apagar=True)
    assert db.query(Conta).count() == 0 and db.query(Cobranca).count() == 0
    assert db.query(AguaPendente).count() == 0 and db.query(AcertoSaida).count() == 0
    assert db.query(Aviso).count() == 0 and db.query(avisos_apartamentos).count() == 0
    assert not (tmp_path / "conta.pdf").exists() and not (tmp_path / "pendente.pdf").exists()
    nomes = {u.nome for u in db.query(Usuario)}
    assert nomes == {"Atual", "Sai depois", "Adm"}  # a antiga sai; administrador nunca sai
    assert db.query(UsuarioApartamento).count() == 1  # a atual continua no apartamento
    assert db.query(PedidoSenha).count() == 1


def test_aluguel_de_hoje_e_reajuste_futuro_ficam(db):
    limpeza.limpar(db, HOJE, apagar=True)
    apto = db.query(Apartamento).one()
    assert sorted(l.valor_centavos for l in apto.alugueis) == [90000, 95000]
    assert apto.valor_aluguel_centavos == 90000  # a cobrança de janeiro sai com o aluguel de hoje
    assert apto.valor_condominio_centavos == 15000


def test_manter_um_morador_antigo_com_o_acerto(db):
    resumo = limpeza.limpar(db, HOJE, manter=[("101", "antiga")])
    assert resumo["moradores_antigos"] == 0 and resumo["acertos"] == 0 and resumo["acertos_mantidos"] == 1
    assert resumo["mantidos"] == ["apto 101: A."]
    limpeza.limpar(db, HOJE, apagar=True, manter=[("101", "ANTIGA")])  # maiúsculas não importam
    antiga = db.query(Usuario).filter_by(nome="Antiga").one()
    assert db.query(AcertoSaida).filter_by(usuario_id=antiga.id).count() == 1
    assert db.query(UsuarioApartamento).filter_by(usuario_id=antiga.id).count() == 1  # continua ligada ao apto
    assert db.query(Conta).count() == 0  # as contas saem mesmo assim


def test_nome_ou_apartamento_errado_nao_apaga_nada(db):
    with pytest.raises(ValueError, match="achei 0"):
        limpeza.limpar(db, HOJE, apagar=True, manter=[("102", "Antiga")])
    with pytest.raises(ValueError, match="achei 0"):
        limpeza.limpar(db, HOJE, apagar=True, manter=[("101", "Atual")])  # quem ainda mora não é antiga
    assert db.query(Conta).count() == 1 and db.query(Usuario).count() == 4
