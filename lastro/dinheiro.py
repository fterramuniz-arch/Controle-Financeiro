"""Dinheiro sempre em centavos inteiros (nunca float)."""

import re


def para_centavos(texto: str) -> int:
    """Converte o que a pessoa digita em centavos.

    Aceita "1.234,56", "1234,56", "1234.56", "R$ 50", "-30,5".
    """
    if texto is None:
        raise ValueError("valor vazio")
    t = str(texto).strip().replace("R$", "").replace(" ", "")
    if not t:
        raise ValueError("valor vazio")
    negativo = t.startswith("-") or t.startswith("−")
    t = t.lstrip("-−+")
    if not re.fullmatch(r"[\d.,]+", t):
        raise ValueError(f"valor inválido: {texto}")
    if "," in t:
        inteiro, _, frac = t.rpartition(",")
        inteiro = inteiro.replace(".", "")
    elif t.count(".") == 1 and len(t.split(".")[1]) <= 2:
        inteiro, frac = t.split(".")
    else:
        inteiro, frac = t.replace(".", ""), ""
    if not inteiro:
        inteiro = "0"
    if len(frac) > 2 or not inteiro.isdigit() or (frac and not frac.isdigit()):
        raise ValueError(f"valor inválido: {texto}")
    centavos = int(inteiro) * 100 + int((frac + "00")[:2])
    return -centavos if negativo else centavos


def brl(centavos: int, sinal: bool = False) -> str:
    """Formata centavos como "R$ 1.234,56". Com sinal=True mostra + ou −."""
    c = int(centavos)
    reais, cent = divmod(abs(c), 100)
    corpo = f"R$ {reais:,}".replace(",", ".") + f",{cent:02d}"
    if c < 0:
        return "− " + corpo
    if sinal and c > 0:
        return "+ " + corpo
    return corpo


def para_texto_campo(centavos: int) -> str:
    """Formato para preencher um campo de edição: "1234,56"."""
    reais, cent = divmod(abs(int(centavos)), 100)
    return ("-" if centavos < 0 else "") + f"{reais},{cent:02d}"
