"""Importação do histórico das moradoras a partir do arquivo Word (dados fictícios)."""

import zipfile
from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.importar_moradora import arquivo_curto, importar_ficha, ler_ficha, mudancas_de_aluguel
from app.models import AcertoSaida, AluguelHistorico, Apartamento, Cobranca, Conta, Usuario, UsuarioApartamento

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def _p(texto):
    return f"<w:p><w:r><w:t xml:space='preserve'>{texto}</w:t></w:r></w:p>"


def _tabela(linhas):
    trs = "".join("<w:tr>" + "".join(f"<w:tc>{_p(c)}</w:tc>" for c in linha) + "</w:tr>" for linha in linhas)
    return f"<w:tbl>{trs}</w:tbl>"


def _docx(pasta, nome, apto, pessoa, contrato, linhas, mudanca=""):
    corpo = "".join([
        _p(f"Apartamento: {apto}"), _p("RGE: 900000000000"), _p(f"{pessoa} – {contrato}"),
        _p("Aluguel: R$ 650,00"), _p("Moradores: 01"), _p("Registro de Luz: 0000"),
        _p(f"Data da mudança: {mudanca}"), _p(f"Data do contrato: {contrato}"), _p("Histórico:"),
        _tabela([["Data", "Referência", "Aluguel", "Água", "Cond", "IPTU", "Internet", "Total"], *linhas]),
    ])
    caminho = pasta / nome
    with zipfile.ZipFile(caminho, "w") as z:
        z.writestr("word/document.xml", f"<w:document {W}><w:body>{corpo}</w:body></w:document>")
    return caminho


def _linha(dia, aluguel, agua="0,00", iptu="30,00", internet="30,00"):
    a, b, c, d = (float(x.replace(",", ".")) for x in (aluguel, agua, iptu, internet))
    return [dia, "Mês", aluguel, agua, "0,00", iptu, internet, f"{a + b + c + d:.2f}".replace(".", ",")]


LINHAS = [
    _linha("01/01/2025", "545,00", iptu="0,00", internet="0,00"),  # chegada no meio do mês
    _linha("01/02/2025", "650,00", "51,00"),
    _linha("01/03/2025", "650,00", "48,23"),
    _linha("01/12/2025", "650,00", "60,00"),
    _linha("01/01/2026", "700,00", "62,00"),
    _linha("01/02/2026", "700,00", "64,00"),
]


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    sessao = sessionmaker(bind=engine)()
    for numero in ("104", "105"):
        apto = Apartamento(numero=numero, ativo=True, qtd_moradores=1)
        apto.alugueis = [AluguelHistorico(valor_centavos=70000, desde=None)]
        sessao.add(apto)
    sessao.commit()
    return sessao


def test_le_o_word(tmp_path):
    ficha = ler_ficha(_docx(tmp_path, "a.docx", "104", "LUCIA MARIA DE SOUZA", "05/01/2025", LINHAS))
    assert (ficha.apartamento, ficha.nome, ficha.contrato) == ("104", "Lucia Maria de Souza", date(2025, 1, 5))
    assert ficha.leitura is None and ficha.pessoas == 1 and ficha.avisos == []
    assert [m["referencia"] for m in ficha.meses][:2] == ["2025-01", "2025-02"]
    assert ficha.meses[1]["agua"] == 5100


def test_mudancas_de_aluguel_ignora_mes_incompleto():
    meses = [{"referencia": r, "aluguel": v} for r, v in
             [("2025-01", 54500), ("2025-02", 65000), ("2025-03", 65000), ("2026-02", 70000), ("2026-03", 70000),
              ("2026-04", 23000)]]
    assert mudancas_de_aluguel(meses, saiu=True) == [(date(2025, 2, 1), 65000), (date(2026, 2, 1), 70000)]


def test_moradora_atual_cobrancas_ate_2025_e_aluguel(tmp_path, db):
    pessoa = Usuario(nome="Lucia Souza", senha_hash="x", ativo=True, administrador=False, principal=True)
    db.add(pessoa)
    db.flush()
    db.add(UsuarioApartamento(usuario_id=pessoa.id, apartamento_id=1))
    db.commit()
    ficha = ler_ficha(_docx(tmp_path, "a.docx", "104", "LUCIA MARIA DE SOUZA", "05/01/2025", LINHAS))

    importar_ficha(db, ficha, "2025-12", hoje=date(2026, 2, 10))
    db.commit()

    referencias = {c.referencia for c in db.query(Conta).all()}
    assert referencias == {"2025-01", "2025-02", "2025-03", "2025-12"}  # 2026 fica de fora
    assert db.query(Cobranca).filter_by(morador_nome="Lucia Maria de Souza", paga=True).count() == 13  # jan: só aluguel; fev, mar, dez: 4 tipos
    assert pessoa.data_chegada == date(2025, 1, 5)
    apto = db.get(Apartamento, 1)
    assert sorted((l.desde, l.valor_centavos) for l in apto.alugueis) == [
        (date(2025, 2, 1), 65000), (date(2026, 1, 1), 70000)]  # o valor sem data virou o datado
    assert apto.valor_aluguel_centavos == 70000

    importar_ficha(db, ficha, "2025-12", hoje=date(2026, 2, 10))  # de novo: nada duplica
    db.commit()
    assert db.query(Cobranca).count() == 13 and len(apto.alugueis) == 2


def test_moradora_antiga_vira_moradores_antigos_e_divide_o_mes(tmp_path, db):
    antiga = [_linha("01/02/2025", "600,00", "40,00"), _linha("01/03/2025", "600,00", "41,00")]
    importar_ficha(db, ler_ficha(_docx(tmp_path, "b.docx", "105", "PAULA RIBEIRO", "01/02/2025", antiga)),
                   "2025-12", hoje=date(2026, 2, 10))
    importar_ficha(db, ler_ficha(_docx(tmp_path, "a.docx", "104", "LUCIA SOUZA", "05/01/2025", LINHAS)),
                   "2025-12", hoje=date(2026, 2, 10))
    db.commit()

    paula = db.query(Usuario).filter_by(nome="Paula Ribeiro").one()
    assert not paula.ativo and paula.data_saida == date(2025, 3, 31) and paula.login is None
    agua_fev = db.query(Conta).filter_by(tipo="agua", referencia="2025-02").one()
    assert len(agua_fev.cobrancas) == 2 and agua_fev.valor_total_centavos == 4000 + 5100


def _docx_corpo(pasta, nome, partes):
    caminho = pasta / nome
    with zipfile.ZipFile(caminho, "w") as z:
        z.writestr("word/document.xml", f"<w:document {W}><w:body>{''.join(partes)}</w:body></w:document>")
    return caminho


def test_nome_sozinho_mudanca_e_linha_de_saida_viram_chegada_saida_e_acerto(tmp_path, db):
    linhas = [_linha("01/07/2023", "700,00"), _linha("01/08/2023", "700,00", "50,00"),
              ["Saída", "26/08/2023", "Luz 139,00", "Pintura", "400,00", "Limpeza", "100,00", "639,00"]]
    caminho = _docx_corpo(tmp_path, "Apto 105 - 04 - Bruna Teste.docx", [
        _p("Apartamento: 105"), _p("RGE: 1234567-8 / 3081234567"), _p("BRUNA TESTE LIMA"),
        _p("Aluguel: R$ 700,00 + água"), _p("Moradores: 01"), _p("Data da mudança: 01 de julho de 2023."),
        _p("Histórico:"), _tabela([["Data", "Referência", "Aluguel", "Água", "Cond", "IPTU", "Internet", "Total"],
                                   *linhas]),
    ])
    ficha = ler_ficha(caminho)
    assert ficha.nome == "Bruna Teste Lima" and ficha.saida == date(2023, 8, 26)
    assert ficha.itens_saida == [("Luz", 13900), ("Pintura", 40000), ("Limpeza", 10000)]

    importar_ficha(db, ficha, "2025-12", hoje=date(2026, 2, 10))
    db.commit()
    bruna = db.query(Usuario).filter_by(nome="Bruna Teste Lima").one()
    assert bruna.data_chegada == date(2023, 7, 1) and bruna.data_saida == date(2023, 8, 26)
    acerto = db.query(AcertoSaida).filter_by(usuario_id=bruna.id).one()
    assert [(i.descricao, i.valor_centavos) for i in acerto.itens] == [("Luz", 13900), ("Pintura", 40000),
                                                                        ("Limpeza", 10000)]
    apto = db.get(Apartamento, 2)
    assert apto.valor_aluguel_centavos == 70000  # o aluguel de hoje não muda
    assert [(l.desde, l.valor_centavos) for l in apto.alugueis] == [(date(2023, 7, 1), 70000)]  # sem data → datado


def test_formato_antigo_em_texto(tmp_path, db):
    caminho = _docx_corpo(tmp_path, "Apto 104 - 05 - Fulana.docx", [
        _p("Apartamento: 104"), _p("CONTRATO DE: FULANA DE TAL"), _p("Roberta – (54) 90000-0000"),
        _p("Aluguel: R$ 1150,00"), _p("Moradores: 03"), _p("Histórico:"),
        _p("01 de janeiro de 2015 1000,00 (aluguel DE DEZEMBRO) + R$ 30,00 (IPTU) + R$ 47,20 "
           "(CONDOMÍNIO TOTAL) = R$ 1077,20."),
        _p("01/02/2015 1000,00 (aluguel DE JAN) + R$ 30,00 (IPTU) + R$ 18,40 (Taxa de água) + R$ 11,15 (água) "
           "+ 30,00 (Cond) = R$ 1089,55."),
        _p("01/03/2015 1100,37 (aluguel DE FEV) + R$ 30,00 (IPTU) = R$ 1130,37."),
    ])
    ficha = ler_ficha(caminho)
    assert ficha.nome == "Fulana de Tal" and ficha.pessoas == 3 and ficha.avisos == []
    assert [(m["referencia"], m["aluguel"], m["agua"], m["condominio"]) for m in ficha.meses] == [
        ("2014-12", 100000, 4720, 0), ("2015-01", 100000, 2955, 3000), ("2015-02", 110037, 0, 0)]
    # centavos de diferença não viram um novo valor de aluguel
    assert mudancas_de_aluguel(ficha.meses + [{"referencia": "2015-03", "aluguel": 110000}], saiu=False) == [
        (date(2014, 12, 1), 100000), (date(2015, 2, 1), 110037)]


def test_nome_do_arquivo_so_com_iniciais():
    assert arquivo_curto("Apto 101 - 05 -Marina Teste.docx") == "Apto 101 - 05 -M. T."
    assert arquivo_curto("Apto_105_-_Aline_da_Silva.docx") == "Apto 105 - A. S."


def test_aluguel_so_com_o_mes_taxa_sem_nome_e_nome_pelo_arquivo(tmp_path):
    caminho = _docx_corpo(tmp_path, "Apto 104 - 05 - Carla Teste.docx", [
        _p("Apartamento: 104"), _p("1234 5678 Wifi"), _p("Tatiane"), _p("Carla"), _p("Aluguel: R$ 1100,00"),
        _p("Moradores: 03"), _p("Data da mudança: 27 de novembro de 2014."), _p("Histórico:"),
        _p("01/07/2015  1100,00 (JUN) + R$ 30,00 (IPTU) + R$ 19,35 + R$ 30,75 (água) + 30,00 (Cond) = R$ 1210,10."),
        _p("01/02/2016 850,00 (FEV) + R$ 22,00 (IPTU) + R$ 20,83 (Taxa) + R$ 0,00 (consumo) + 30,00 (Cond) = R$ 922,83."),
        _p("Aluguel referente a 01 DE JUNHO DE 2019 A 30 DE JUNHO DE 2019."),
    ])
    ficha = ler_ficha(caminho)
    assert ficha.nome == "Carla Teste" and ficha.avisos == []
    assert [(m["referencia"], m["aluguel"], m["agua"], m["condominio"]) for m in ficha.meses] == [
        ("2015-06", 110000, 5010, 3000), ("2016-02", 85000, 2083, 3000)]


def test_apartamento_sem_aluguel_fica_sem_aluguel_depois_de_quem_saiu(tmp_path, db):
    apto = db.get(Apartamento, 2)  # 105
    apto.alugueis.clear()
    db.commit()
    antiga = [_linha("01/02/2025", "600,00", "40,00"), _linha("01/03/2025", "600,00", "41,00")]
    importar_ficha(db, ler_ficha(_docx(tmp_path, "b.docx", "105", "PAULA RIBEIRO", "01/02/2025", antiga)),
                   "2025-12", hoje=date(2026, 2, 10))
    db.commit()
    assert sorted((l.desde, l.valor_centavos) for l in apto.alugueis) == [
        (date(2025, 2, 1), 60000), (date(2025, 4, 1), 0)]
    assert apto.valor_aluguel_centavos is None  # "sem aluguel" hoje


def test_corsan_e_agua():
    from app.importar_moradora import ler_linha_antiga
    mes = ler_linha_antiga("01/06/2021 890,00 (MAI) + R$ 56,00 (Corsan) + 40,00 (Cond) = R$ 986,00.", [])
    assert (mes["referencia"], mes["agua"], mes["condominio"]) == ("2021-05", 5600, 4000)


def test_quem_trocou_de_apartamento_nao_ganha_saida(tmp_path, db):
    lucia = Usuario(nome="Lucia Souza", senha_hash="x", ativo=True, administrador=False, principal=True)
    db.add(lucia)
    db.flush()
    db.add(UsuarioApartamento(usuario_id=lucia.id, apartamento_id=2))  # hoje mora no 105
    db.commit()
    antiga = [_linha("01/02/2025", "600,00", "40,00"), _linha("01/03/2025", "600,00", "41,00")]
    resumo = importar_ficha(db, ler_ficha(_docx(tmp_path, "a.docx", "104", "LUCIA SOUZA", "01/02/2025", antiga)),
                            "2025-12", hoje=date(2026, 2, 10))
    db.commit()
    assert lucia.data_saida is None and lucia.ativo and lucia.data_chegada is None
    assert "hoje mora no apartamento 105" in resumo[1]
    assert db.query(Cobranca).filter_by(morador_nome="Lucia Souza", apartamento_id=1).count() == 8  # 2 meses × 4 tipos


def test_ano_com_dois_digitos_e_seta_depois_da_data():
    from app.importar_moradora import ler_linha_antiga
    mes = ler_linha_antiga("01/10/21 🡪 R$ 650,00 (OUT) + R$ 54,00 (Corsan) + R$ 30,00 (Internet) = R$ 734,00.", [])
    assert (mes["referencia"], mes["aluguel"], mes["agua"], mes["internet"]) == ("2021-10", 65000, 5400, 3000)
    mes = ler_linha_antiga("01/09/21 - 425,00 (SET) = R$ 425,00.", [])
    assert (mes["referencia"], mes["aluguel"]) == ("2021-09", 42500)


def test_faxina_vai_para_o_acerto_de_saida(tmp_path):
    caminho = _docx_corpo(tmp_path, "Apto 103 - 03 - Tânia Teste.docx", [
        _p("Apartamento: 103"), _p("Aluguel: R$ 650,00"), _p("Histórico:"),
        _p("01/01/23 🡪 R$ 650,00 (JAN) + R$ 53,00 (Corsan) + R$ 30,00 (Internet) = R$ 733,00."),
        _p("01/02/23 🡪 R$ 325,00 (FEV) + R$ 46,00 (Corsan) + R$ 30,00 (Internet) + 180,00 Faxina = R$ 581,00."),
    ])
    ficha = ler_ficha(caminho)
    assert ficha.itens_saida == [("Faxina", 18000)] and ficha.avisos == []
    assert ficha.meses[-1]["aluguel"] == 32500
