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


def mes_de(iso: str) -> str:
    """"2026-12-15" -> "2026-12"."""
    return iso[:7]


def mes_atual() -> str:
    return date.today().isoformat()[:7]


def somar_meses(mes: str, n: int) -> str:
    a, m = int(mes[:4]), int(mes[5:7])
    total = a * 12 + (m - 1) + n
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def data_no_mes(mes: str, dia: int) -> str:
    """Dia do mês, ajustado para o último dia se o mês for mais curto (31 -> 30, 28...)."""
    import calendar
    a, m = int(mes[:4]), int(mes[5:7])
    return date(a, m, min(dia, calendar.monthrange(a, m)[1])).isoformat()


def ultimo_dia(mes: str) -> str:
    return data_no_mes(mes, 31)


def mes_extenso(mes: str) -> str:
    return f"{MESES[int(mes[5:7]) - 1].capitalize()} {mes[:4]}"


def dia_curto(iso: str) -> str:
    d = datetime.strptime(iso[:10], "%Y-%m-%d").date()
    return f"{DIAS[d.weekday()][:3]}, {d.day:02d}/{d.month:02d}"
