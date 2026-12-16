"""Mudança do(a) Morador(a): datas e leituras do relógio de luz (só a administração vê)."""

from datetime import date

import pytest
from fastapi import HTTPException

from app.api import esquemas
from app.api.moradores import _gravar_mudanca
from app.models import Usuario
from app.regras import ler_leitura_luz


def entrada(**campos):
    return esquemas.MoradorEntrada(nome="Fulana", **campos)


def test_leitura_do_relogio():
    assert ler_leitura_luz("12.345") == (12345.0, None)
    assert ler_leitura_luz("12345,5") == (12345.5, None)
    assert ler_leitura_luz("") == (None, None)
    assert ler_leitura_luz("abc")[1] is not None


def test_grava_e_mantem_o_que_nao_veio():
    usuario = Usuario(nome="Fulana", senha_hash="x")
    _gravar_mudanca(usuario, entrada(data_chegada="2026-02-15", leitura_luz_chegada="12.345"))
    assert usuario.data_chegada == date(2026, 2, 15) and usuario.leitura_luz_chegada == 12345
    _gravar_mudanca(usuario, entrada())  # nada enviado: mantém
    assert usuario.data_chegada == date(2026, 2, 15)
    _gravar_mudanca(usuario, entrada(data_chegada=""))  # vazio: apaga
    assert usuario.data_chegada is None


def test_saida_antes_da_chegada():
    usuario = Usuario(nome="Fulana", senha_hash="x")
    with pytest.raises(HTTPException):
        _gravar_mudanca(usuario, entrada(data_chegada="2026-02-15", data_saida="2026-01-10"))
