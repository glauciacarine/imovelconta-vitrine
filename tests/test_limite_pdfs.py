"""Limites de espaço dos PDFs na vitrine (demonstração pública)."""
from app.api import contas
from app.config import PDF_MAXIMO_MB, TAMANHO_MAXIMO_PDF


def test_limite_por_arquivo_padrao_da_vitrine_e_1_mb():
    assert PDF_MAXIMO_MB == 1
    assert TAMANHO_MAXIMO_PDF == 1024 * 1024


def test_recusa_quando_o_espaco_total_acaba(tmp_path, monkeypatch):
    monkeypatch.setattr(contas, "PASTA_CONTAS", tmp_path)
    monkeypatch.setattr(contas, "ESPACO_PDFS_MB", 1)  # 1 MB no total
    (tmp_path / "a.pdf").write_bytes(b"%PDF-" + b"x" * (700 * 1024))

    assert contas.espaco_esgotado(200 * 1024) is None  # 900 KB: cabe
    assert "Espaço de demonstração cheio" in contas.espaco_esgotado(400 * 1024)  # 1,1 MB: não cabe


def test_sem_limite_quando_espaco_e_zero(tmp_path, monkeypatch):
    monkeypatch.setattr(contas, "PASTA_CONTAS", tmp_path)
    monkeypatch.setattr(contas, "ESPACO_PDFS_MB", 0)
    assert contas.espaco_esgotado(10**9) is None


def test_comprovantes_de_pagamento_contam_no_mesmo_espaco(tmp_path, monkeypatch):
    (tmp_path / "contas").mkdir()
    (tmp_path / "comprovantes").mkdir()
    monkeypatch.setattr(contas, "PASTA_CONTAS", tmp_path / "contas")
    monkeypatch.setattr(contas, "PASTA_COMPROVANTES", tmp_path / "comprovantes")
    monkeypatch.setattr(contas, "ESPACO_PDFS_MB", 1)
    (tmp_path / "comprovantes" / "foto.jpg").write_bytes(b"\xff\xd8\xff" + b"x" * (900 * 1024))
    assert "Espaço de demonstração cheio" in contas.espaco_esgotado(200 * 1024)
