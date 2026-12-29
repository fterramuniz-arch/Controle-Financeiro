"""Datas no formato brasileiro (dd/mm/aaaa) e ISO no banco."""

import re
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


def para_mes(texto: str) -> str:
    """'01/2027', '1/27', '012027' ou a data completa '20/01/2027' -> '2027-01'."""
    s = (texto or "").strip().replace("-", "/").replace(".", "/")
    partes = [x for x in s.split("/") if x]
    try:
        if len(partes) == 3 or (len(partes) == 1 and len(s) == 8):
            return para_iso(s)[:7]
        if len(partes) == 1 and len(s) in (4, 6):
            partes = [s[:2], s[2:]]
        m, a = (int(x) for x in partes)
        if a < 100:
            a += 2000
        return date(a, m, 1).isoformat()[:7]
    except ValueError:
        raise ValueError(f"Mês inválido: {texto}. Use mês/ano, por exemplo 03/2027.") from None


def ultimo_mes_ate(texto: str, dia: int) -> str:
    """Último mês de uma repetição no dia `dia` que vai "até" o texto (mês/ano ou data completa).

    Repetição no dia 20 "até 10/03/2027" para em fevereiro, porque 20/03 já passou do limite."""
    mes = para_mes(texto)
    try:
        limite = para_iso(texto)
    except ValueError:
        return mes
    partes = [x for x in re.split(r"\D+", texto) if x]
    completa = len(partes) == 3 or (len(partes) == 1 and len(partes[0]) == 8)
    return somar_meses(mes, -1) if completa and data_no_mes(mes, dia) > limite else mes


def com_barras(texto: str, antes: str = "", so_mes: bool = False) -> str:
    """Coloca as barras da data enquanto a pessoa digita: "2001" -> "20/01/".

    `antes` é o que estava no campo: ao apagar ou corrigir no meio, o texto fica como está.
    Com `so_mes`, o formato é mm/aaaa, mas uma data completa também vale."""
    if antes.startswith(texto):
        return texto  # apagando
    if not texto.isdigit() and not texto.startswith(antes):
        return texto  # corrigindo no meio
    partes = re.split(r"\D+", texto)
    if len(partes[0]) > 2 and len(partes) > 1:
        return texto  # outro formato (2027-01-20)
    digitos = "".join(x.zfill(2) if x and k < len(partes) - 1 else x for k, x in enumerate(partes))[:8]
    if so_mes and len(digitos) <= 6 and digitos[:2] <= "12":
        cortes = [digitos[:2], digitos[2:]]
    else:
        cortes = [digitos[:2], digitos[2:4], digitos[4:]]
    # a barra aparece assim que o pedaço fica completo
    return "/".join(x for k, x in enumerate(cortes) if k == 0 or len(cortes[k - 1]) == 2)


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
