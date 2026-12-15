from datetime import date

import pytest

from lastro.datas import br, para_iso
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
