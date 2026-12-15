"""Datas no formato brasileiro (dd/mm/aaaa) e ISO no banco."""

from datetime import date, datetime

MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
         "agosto", "setembro", "outubro", "novembro", "dezembro"]
DIAS = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]


def para_iso(texto: str) -> str:
    """Aceita "15/12/2026", "15/12/26", "15122026", "15/12" (ano atual)."""
    t = (texto or "").strip()
    hoje = date.today()
    digitos = t.replace("/", "").replace("-", "").replace(".", "")
    try:
        if "/" in t or "-" in t or "." in t:
            partes = [p for p in t.replace("-", "/").replace(".", "/").split("/") if p]
            if len(partes) == 2:
                d, m, a = int(partes[0]), int(partes[1]), hoje.year
            else:
                d, m, a = int(partes[0]), int(partes[1]), int(partes[2])
        elif len(digitos) == 8:
            d, m, a = int(digitos[:2]), int(digitos[2:4]), int(digitos[4:])
        elif len(digitos) == 6:
            d, m, a = int(digitos[:2]), int(digitos[2:4]), int(digitos[4:])
        elif len(digitos) == 4:
            d, m, a = int(digitos[:2]), int(digitos[2:]), hoje.year
        else:
            raise ValueError
        if a < 100:
            a += 2000
        return date(a, m, d).isoformat()
    except (ValueError, IndexError):
        raise ValueError(f"data inválida: {texto}")


def br(iso: str) -> str:
    if not iso:
        return ""
    return datetime.strptime(iso[:10], "%Y-%m-%d").strftime("%d/%m/%Y")


def hoje_iso() -> str:
    return date.today().isoformat()


def hoje_extenso(d: date | None = None) -> str:
    d = d or date.today()
    return f"{DIAS[d.weekday()]}, {d.day} de {MESES[d.month - 1]} de {d.year}"


def saudacao(hora: int | None = None) -> str:
    h = datetime.now().hour if hora is None else hora
    if h < 12:
        return "Bom dia"
    if h < 18:
        return "Boa tarde"
    return "Boa noite"
