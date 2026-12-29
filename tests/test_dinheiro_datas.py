from datetime import date

import pytest

from lastro.datas import br, com_barras, para_iso, para_mes, ultimo_mes_ate
from lastro.dinheiro import brl, para_centavos, para_texto_campo


@pytest.mark.parametrize("texto,esperado", [
    ("1.234,56", 123456), ("1234,56", 123456), ("1234.56", 123456), ("R$ 50", 5000),
    ("-30,5", -3050), ("0,01", 1), ("1.000", 100000), ("1.000.000,00", 100000000), (",5", 50),
])
def test_para_centavos(texto, esperado):
    assert para_centavos(texto) == esperado


@pytest.mark.parametrize("texto", ["", "abc", "1,234", "12,3,4"])
def test_para_centavos_invalido(texto):
    with pytest.raises(ValueError):
        para_centavos(texto)


def test_brl():
    assert brl(123456) == "R$ 1.234,56"
    assert brl(-5) == "− R$ 0,05"
    assert brl(5000, sinal=True) == "+ R$ 50,00"
    assert brl(0, sinal=True) == "R$ 0,00"
    assert para_texto_campo(123456) == "1234,56"


def test_datas():
    assert para_iso("15/12/2026") == "2026-12-15"
    assert para_iso("15/12/26") == "2026-12-15"
    assert para_iso("15122026") == "2026-12-15"
    assert para_iso("01/02") == f"{date.today().year}-02-01"
    assert br("2026-12-15") == "15/12/2026"
    with pytest.raises(ValueError):
        para_iso("31/02/2026")


def digitar(teclas, so_mes=False, campo=""):
    for t in teclas:
        campo = com_barras(campo[:-1] if t == "<" else campo + t, campo, so_mes)
    return campo


@pytest.mark.parametrize("teclas,esperado", [
    ("20012027", "20/01/2027"), ("20/01/2027", "20/01/2027"), ("5/1/2027", "05/01/2027"),
    ("200127", "20/01/27"), ("2001", "20/01/"), ("2001<<<", "20/"), ("2001<<<<<5012027", "25/01/2027"),
    ("200120279", "20/01/2027"),
])
def test_barras_na_data(teclas, esperado):
    assert digitar(teclas) == esperado


@pytest.mark.parametrize("teclas,esperado", [
    ("032027", "03/2027"), ("3/2027", "03/2027"), ("20032027", "20/03/2027"), ("01032027", "01/03/2027"),
])
def test_barras_no_mes(teclas, esperado):
    assert digitar(teclas, so_mes=True) == esperado


def test_barras_nao_atrapalham_correcao():
    assert com_barras("2/01/2027", "20/01/2027") == "2/01/2027"  # apagou um número no meio
    assert com_barras("25/01/2027", "2/01/2027") == "25/01/2027"
    assert com_barras("2", "20/01/2027") == "2"                  # selecionou tudo e recomeçou
    assert com_barras("20012027", "") == "20/01/2027"            # colou


def test_para_mes_e_repetir_ate():
    for texto in ("03/2027", "3/27", "032027", "20/03/2027", "20032027"):
        assert para_mes(texto) == "2027-03"
    for texto in ("", "13/2027", "03/", "abc", "31/02/2027"):
        with pytest.raises(ValueError):
            para_mes(texto)
    assert ultimo_mes_ate("20/03/2027", 20) == "2027-03"
    assert ultimo_mes_ate("10/03/2027", 20) == "2027-02"
    assert ultimo_mes_ate("28/02/2027", 31) == "2027-02"
    assert ultimo_mes_ate("03/2027", 20) == "2027-03"
