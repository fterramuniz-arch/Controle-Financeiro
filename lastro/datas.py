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


# ---------------------------------------------------------------- dias úteis (bancos)

def _pascoa(ano: int) -> date:
    a, b, c = ano % 19, ano // 100, ano % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mes = (h + l - 7 * m + 114) // 31
    dia = (h + l - 7 * m + 114) % 31 + 1
    return date(ano, mes, dia)


def feriados_bancarios(ano: int) -> set[date]:
    """Dias sem expediente bancário no país: feriados nacionais, Carnaval, Sexta-feira Santa,
    Corpus Christi e 31/12 (bancos não abrem ao público)."""
    from datetime import timedelta
    p = _pascoa(ano)
    fixos = [(1, 1), (4, 21), (5, 1), (9, 7), (10, 12), (11, 2), (11, 15), (11, 20), (12, 25), (12, 31)]
    moveis = [p - timedelta(days=48), p - timedelta(days=47), p - timedelta(days=2), p + timedelta(days=60)]
    return {date(ano, m, d) for m, d in fixos} | set(moveis)


def dia_util(iso: str) -> bool:
    d = date.fromisoformat(iso[:10])
    return d.weekday() < 5 and d not in feriados_bancarios(d.year)


def ultimo_dia_util(mes: str) -> str:
    """Último dia do mês em que o banco abre (ex.: dez/2026 -> 30/12, porque 31/12 não tem expediente)."""
    from datetime import timedelta
    d = date.fromisoformat(ultimo_dia(mes))
    while not dia_util(d.isoformat()):
        d -= timedelta(days=1)
    return d.isoformat()
