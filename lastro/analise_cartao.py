"""Análise do cartão: o mês comparado com o mês passado, por contas simples (sem IA externa, funciona offline).

Regras combinadas com o Felipe:
- "Mês" = a fatura que vence (é paga) naquele mês, em todos os cartões.
- Só a parte dele: compras de outras pessoas ficam de fora.
- Saldo devedor = só os cartões: a fatura do mês, antes de pagar, mais todas as parcelas futuras.
- Com a fatura ainda aberta, as compras do dia a dia são comparadas até o mesmo ponto da fatura passada
  (faltando o mesmo número de dias para fechar).
- Onde faltar dado, avisa em vez de inventar: um cartão só entra na comparação se o app já tinha
  a fatura do mês passado dele.

Cada item da fatura cai em um grupo só, e a soma dos grupos é a parte dele na fatura:
  parceladas | dia a dia (compras de uma vez só, já sem os estornos delas) | assinaturas | ajustes (o resto).
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field, replace
from datetime import date, timedelta

from lastro import cartoes as ct
from lastro.datas import hoje_iso, mes_atual, mes_extenso, somar_meses
from lastro.dinheiro import brl
from lastro.importar_inicial import OBS_SEM_DATA

SEM_FIM = "9999-12"


@dataclass
class Par:
    """Um valor no mês passado e neste mês (anterior None = sem dado para comparar)."""
    anterior: int | None
    atual: int

    @property
    def diferenca(self) -> int:
        return 0 if self.anterior is None else self.atual - self.anterior


@dataclass
class ItemParcelado:
    compra_id: int
    descricao: str
    parcelas: int
    por_mes: int
    total: int


@dataclass
class ItemAssinatura:
    descricao: str
    situacao: str                 # nova | parou | mais cara | mais barata
    anterior: int
    atual: int


@dataclass
class Alivio:
    mes: str                      # mês da última parcela
    quantas: int
    por_mes: int                  # quanto deixa de sair a partir do mês seguinte


@dataclass
class Frase:
    texto: str
    tipo: str = "info"            # info | bom | ruim
    icone: str = "INFO_ROUNDED"


@dataclass
class AnaliseCartao:
    mes: str
    tem_dados: bool = False
    comparavel: bool = False
    sem_base: list[tuple[str, str]] = field(default_factory=list)   # (cartão, primeira fatura no app)
    aberta: bool = False          # alguma fatura do mês ainda recebe compras
    passado_inteiro: bool = False  # fatura aberta, mas o mês passado não tem as datas das compras

    falta_parceladas: Par = field(default_factory=lambda: Par(None, 0))
    parcela_mes: Par = field(default_factory=lambda: Par(None, 0))
    dia_a_dia: Par = field(default_factory=lambda: Par(None, 0))
    assinaturas: Par = field(default_factory=lambda: Par(None, 0))
    ajustes: Par = field(default_factory=lambda: Par(None, 0))
    saldo: Par = field(default_factory=lambda: Par(None, 0))
    ja_pago: int = 0

    novas: list[ItemParcelado] = field(default_factory=list)
    terminaram: list[ItemParcelado] = field(default_factory=list)
    canceladas: int = 0           # parcelas futuras que deixaram de existir (estorno total)
    antecipado: int = 0           # parcelas de meses futuros puxadas para esta fatura
    qtd_compras: Par = field(default_factory=lambda: Par(None, 0))
    lugares: list[tuple[str, Par]] = field(default_factory=list)
    categorias: list[tuple[str, Par]] = field(default_factory=list)
    mudancas_assinaturas: list[ItemAssinatura] = field(default_factory=list)
    alivios: list[Alivio] = field(default_factory=list)
    frases: list[Frase] = field(default_factory=list)

    @property
    def total_novas(self) -> int:
        return sum(i.total for i in self.novas)

    @property
    def novas_por_mes(self) -> int:
        return sum(i.por_mes for i in self.novas)

    @property
    def valor_medio(self) -> Par:
        def media(valor, qtd):
            return round(valor / qtd) if qtd else 0
        ant = None if self.dia_a_dia.anterior is None else media(self.dia_a_dia.anterior, self.qtd_compras.anterior)
        return Par(ant, media(self.dia_a_dia.atual, self.qtd_compras.atual))


# ---------------------------------------------------------------- peças

def _como_era(c: ct.Compra, mes: str) -> ct.Compra:
    """A compra como ela estava na fatura desse mês: com todas as parcelas (mesmo as anteriores ao app)
    e sem um cancelamento que só veio depois."""
    cancelada = c.cancelada_mes if c.cancelada_mes and c.cancelada_mes <= mes else None
    return replace(c, parcela_inicial=1, cancelada_mes=cancelada)


def _minhas(con, compras: list[ct.Compra], ini: str, fim: str, como_em: str) -> list[ct.Parcela]:
    vistas = [_como_era(c, como_em) for c in compras]
    return [p for p in ct.parcelas(con, ini, fim, compras=vistas, fixo_ate=min(fim, como_em))
            if p.pessoa_id is None and ini <= p.mes <= fim]


def _grupo(c: ct.Compra, por_id: dict[int, ct.Compra]) -> str:
    if c.tipo == "compra":
        return "assinaturas" if c.fixo else ("parceladas" if c.parcelas > 1 else "dia_a_dia")
    if c.tipo == "estorno":
        origem = por_id.get(c.origem_id)
        if origem and origem.parcelas == 1:
            return "dia_a_dia"
    return "ajustes"


def _primeira_fatura(compras: list[ct.Compra]) -> str | None:
    """Primeira fatura do cartão que o app conhece."""
    meses = [somar_meses(c.mes_primeira, c.parcela_inicial - 1) for c in compras]
    return min(meses) if meses else None


def _soma(itens) -> int:
    return sum(p.valor for p in itens)


def _comparar_por(chave, atuais, anteriores) -> list[tuple[str, Par]]:
    """Agrupa por nome (sem diferenciar maiúsculas) e ordena pelo que mais mudou."""
    nomes: dict[str, str] = {}
    valores: dict[str, list[int]] = {}
    for coluna, itens in ((0, anteriores), (1, atuais)):
        for p in itens:
            nome = chave(p)
            k = nome.casefold()
            nomes.setdefault(k, nome)
            valores.setdefault(k, [0, 0])[coluna] += p.valor
    lista = [(nomes[k], Par(a, b)) for k, (a, b) in valores.items()]
    lista.sort(key=lambda x: (-abs(x[1].diferenca), -x[1].atual, x[0]))
    return lista


# ---------------------------------------------------------------- análise

def analisar(con: sqlite3.Connection, mes: str | None = None, cartao_id: int | None = None,
             hoje: str | None = None) -> AnaliseCartao:
    mes = mes or mes_atual()
    hoje = hoje or hoje_iso()
    ant = somar_meses(mes, -1)
    a = AnaliseCartao(mes)

    por_cartao = []
    for cartao in ct.listar_cartoes(con, incluir_inativos=True):
        if cartao_id and cartao.id != cartao_id:
            continue
        compras = ct.listar_compras(con, cartao.id)
        primeira = _primeira_fatura(compras)
        if primeira and primeira <= mes:
            por_cartao.append((cartao, compras, primeira))
    a.tem_dados = bool(por_cartao)
    if not a.tem_dados:
        return a
    com_base = [x for x in por_cartao if x[2] <= ant]
    a.sem_base = [(c.nome, primeira) for c, _, primeira in por_cartao if primeira > ant]
    a.comparavel = bool(com_base)
    # a comparação só é justa com os mesmos cartões nos dois meses
    usados = com_base or por_cartao

    compras = [c for _, lista, _ in usados for c in lista]
    por_id = {c.id: c for c in compras}
    grupos = {n: [c for c in compras if _grupo(c, por_id) == n]
              for n in ("parceladas", "dia_a_dia", "assinaturas", "ajustes")}

    def par(anterior: int, atual: int) -> Par:
        return Par(anterior if a.comparavel else None, atual)

    # parceladas: o que falta pagar em cada mês (incluindo a parcela do próprio mês)
    feitas = [c for c in grupos["parceladas"] if c.mes_primeira <= mes]
    antigas = [c for c in feitas if c.mes_primeira <= ant]
    abertas = _minhas(con, feitas, mes, SEM_FIM, mes)
    abertas_ant = _minhas(con, antigas, ant, SEM_FIM, ant)
    a.falta_parceladas = par(_soma(abertas_ant), _soma(abertas))
    do_mes = [p for p in abertas if p.mes == mes]
    do_mes_ant = [p for p in abertas_ant if p.mes == ant]
    a.parcela_mes = par(_soma(do_mes_ant), _soma(do_mes))
    a.antecipado = sum(p.valor for p in do_mes if somar_meses(por_id[p.compra_id].mes_primeira, p.numero - 1) > mes)

    def item(compra_id: int, parcelas: list[ct.Parcela]) -> ItemParcelado:
        c = por_id[compra_id]
        ultima = max(parcelas, key=lambda p: p.numero)
        return ItemParcelado(c.id, c.descricao, c.parcelas, ultima.valor, _soma(parcelas))

    por_compra: dict[int, list[ct.Parcela]] = {}
    for p in abertas:
        por_compra.setdefault(p.compra_id, []).append(p)
    a.novas = sorted((item(i, ps) for i, ps in por_compra.items() if por_id[i].mes_primeira == mes),
                     key=lambda i: -i.total)
    if a.comparavel:
        por_compra_ant: dict[int, list[ct.Parcela]] = {}
        for p in abertas_ant:
            por_compra_ant.setdefault(p.compra_id, []).append(p)
        # terminou = a última parcela estava na fatura do mês passado
        a.terminaram = sorted((item(i, ps) for i, ps in por_compra_ant.items() if all(p.mes == ant for p in ps)),
                              key=lambda i: -i.por_mes)
        a.canceladas = _soma(abertas_ant) - _soma(do_mes_ant) + a.total_novas - _soma(abertas)

    # alívio: quando as parceladas de hoje terminam
    fins: dict[str, list[int]] = {}
    for ps in por_compra.values():
        ultima = max(ps, key=lambda p: (p.mes, p.numero))
        fins.setdefault(ultima.mes, []).append(max(ps, key=lambda p: p.numero).valor)
    a.alivios = [Alivio(m, len(v), sum(v)) for m, v in sorted(fins.items())]

    # dia a dia: com a fatura aberta, o mês passado conta só até o mesmo ponto
    atuais, anteriores = [], []
    for cartao, lista, _ in usados:
        proprias = [c for c in lista if _grupo(c, por_id) == "dia_a_dia"]
        atuais += _minhas(con, proprias, mes, mes, mes)
        itens_ant = _minhas(con, proprias, ant, ant, ant) if a.comparavel else []
        fecha, fecha_ant = ct.data_fechamento(cartao, mes), ct.data_fechamento(cartao, ant)
        if hoje < fecha:
            a.aberta = True
            if hoje < fecha_ant:              # a fatura deste mês nem começou neste cartão
                itens_ant = []
            elif any(por_id[p.compra_id].obs.startswith(OBS_SEM_DATA) for p in itens_ant):
                a.passado_inteiro = True      # sem as datas não dá para cortar no mesmo ponto
            else:
                faltam = date.fromisoformat(fecha) - date.fromisoformat(hoje)
                corte = (date.fromisoformat(fecha_ant) - max(faltam, timedelta(0))).isoformat()
                itens_ant = [p for p in itens_ant if p.data <= corte]
        anteriores += itens_ant
    a.dia_a_dia = par(_soma(anteriores), _soma(atuais))

    def contar(itens) -> int:
        return len({p.compra_id for p in itens if p.tipo == "compra"})
    a.qtd_compras = par(contar(anteriores), contar(atuais))
    if a.comparavel:
        nomes_cat = {r["id"]: r["nome"] for r in con.execute("SELECT id, nome FROM categorias")}

        def lugar(p):                          # o estorno conta no lugar da compra original
            origem = por_id.get(por_id[p.compra_id].origem_id)
            return (origem.descricao if origem else p.descricao).strip()
        a.lugares = _comparar_por(lugar, atuais, anteriores)
        a.categorias = _comparar_por(lambda p: nomes_cat.get(p.categoria_id, "Sem categoria"), atuais, anteriores)

    # assinaturas
    ass = {p.compra_id: p.valor for p in _minhas(con, grupos["assinaturas"], mes, mes, mes)}
    ass_ant = {p.compra_id: p.valor for p in _minhas(con, grupos["assinaturas"], ant, ant, ant)}
    a.assinaturas = par(sum(ass_ant.values()), sum(ass.values()))
    if a.comparavel:
        for i in sorted(set(ass) | set(ass_ant), key=lambda i: -abs(ass.get(i, 0) - ass_ant.get(i, 0))):
            antes, agora = ass_ant.get(i, 0), ass.get(i, 0)
            if antes == agora:
                continue
            situacao = ("nova" if not antes else "parou" if not agora else
                        "mais cara" if agora > antes else "mais barata")
            a.mudancas_assinaturas.append(ItemAssinatura(por_id[i].descricao, situacao, antes, agora))

    # ajustes: juros, tarifas, cashback, descontos e a sobra de pagamento a mais
    faturas = [ct.fatura(con, c.id, mes) for c, _, _ in usados]
    credito = sum(f.credito_anterior for f in faturas)
    credito_ant = sum(ct.fatura(con, c.id, ant).credito_anterior for c, _, _ in usados)
    a.ajustes = par(_soma(_minhas(con, grupos["ajustes"], ant, ant, ant)) - credito_ant,
                    _soma(_minhas(con, grupos["ajustes"], mes, mes, mes)) - credito)
    a.ja_pago = sum(f.parte_felipe_paga for f in faturas if f.pago > 0)

    partes = (a.falta_parceladas, a.dia_a_dia, a.assinaturas, a.ajustes)
    a.saldo = par(sum(x.anterior or 0 for x in partes), sum(x.atual for x in partes))
    a.frases = _frases(a)
    return a


# ---------------------------------------------------------------- frases

def _qtd(n: int, um: str, varios: str) -> str:
    return f"{n} {um if n == 1 else varios}"


def _frases(a: AnaliseCartao) -> list[Frase]:
    if not a.comparavel:
        return []
    saida = []

    # saldo devedor
    s = a.saldo
    if s.diferenca == 0:
        saida.append(Frase(f"Sua dívida no cartão está igual à do mês passado: {brl(s.atual)}.", "info",
                           "ACCOUNT_BALANCE_WALLET_ROUNDED"))
    elif a.passado_inteiro and s.diferenca < 0:
        saida.append(Frase(f"Sua dívida no cartão soma {brl(s.atual)} até agora. Mês passado inteiro: "
                           f"{brl(s.anterior)}.", "info", "ACCOUNT_BALANCE_WALLET_ROUNDED"))
    else:
        mais = s.diferenca > 0
        saida.append(Frase(f"Sua dívida no cartão foi de {brl(s.anterior)} para {brl(s.atual)}: "
                           f"{brl(abs(s.diferenca))} a {'mais' if mais else 'menos'}.", "ruim" if mais else "bom",
                           "ACCOUNT_BALANCE_WALLET_ROUNDED"))

    # parceladas
    f = a.falta_parceladas
    if f.anterior or f.atual:
        novas = ""
        if a.novas:
            novas = (f" Você fez {_qtd(len(a.novas), 'compra nova', 'compras novas')}: {brl(a.total_novas)} no total, "
                     f"{brl(a.novas_por_mes)} a mais por mês.")
        if f.diferenca:
            mais = f.diferenca > 0
            texto = (f"Em parceladas faltavam {brl(f.anterior)} e agora faltam {brl(f.atual)}: "
                     f"{brl(abs(f.diferenca))} a {'mais' if mais else 'menos'}.")
            tipo = "ruim" if mais else "bom"
        else:
            texto, tipo = f"Em parceladas você deve o mesmo do mês passado: {brl(f.atual)}.", "info"
        saida.append(Frase(texto + novas, tipo, "EXTENSION_ROUNDED"))

    # dia a dia
    d = a.dia_a_dia
    if d.anterior or d.atual:
        ponto = " até este ponto" if a.aberta and not a.passado_inteiro else ""
        if a.passado_inteiro and d.diferenca <= 0:
            texto = (f"No dia a dia você gastou {brl(d.atual)} até agora. Mês passado inteiro: {brl(d.anterior)}.")
            tipo = "info"
        elif d.diferenca == 0:
            texto, tipo = f"No dia a dia você gastou {brl(d.atual)}, igual ao mês passado{ponto}.", "info"
        else:
            mais = d.diferenca > 0
            texto = (f"No dia a dia você gastou {brl(d.atual)}. Mês passado{ponto} foram {brl(d.anterior)}: "
                     f"{brl(abs(d.diferenca))} a {'mais' if mais else 'menos'}.")
            tipo = "ruim" if mais else "bom"
            puxou = next(((n, x) for n, x in a.lugares if (x.diferenca > 0) == mais and x.diferenca), None)
            if puxou:
                texto += (f" O que mais {'subiu' if mais else 'caiu'} foi {puxou[0]} "
                          f"({brl(abs(puxou[1].diferenca))}).")
        saida.append(Frase(texto, tipo, "SHOPPING_BAG_ROUNDED"))
    return saida


def frase_resumo(a: AnaliseCartao) -> tuple[Frase, int] | None:
    """Uma linha para o menu Análise, com o tamanho da mudança em centavos."""
    d = a.saldo.diferenca
    if not a.comparavel or d == 0 or (a.passado_inteiro and d < 0):
        return None
    partes = [f"{nome} {brl(x.diferenca, True)}" for nome, x in
              (("parceladas", a.falta_parceladas), ("dia a dia", a.dia_a_dia), ("assinaturas", a.assinaturas),
               ("ajustes", a.ajustes)) if x.diferenca]
    texto = (f"Cartões: sua dívida está {brl(abs(d))} {'maior' if d > 0 else 'menor'} que no mês passado "
             f"({', '.join(partes)}).")
    return Frase(texto, "ruim" if d > 0 else "bom", "CREDIT_SCORE_ROUNDED"), abs(d)


def aviso_sem_base(a: AnaliseCartao) -> str:
    """Explica quais cartões ficaram de fora da comparação e por quê."""
    if not a.sem_base:
        return ""
    lista = ", ".join(f"{nome} (desde {mes_extenso(m).lower().replace(" ", " de ")})" for nome, m in a.sem_base)
    if a.comparavel:
        return f"Fora da comparação, porque o app ainda não tem a fatura do mês passado: {lista}."
    return (f"Ainda não dá para comparar: o app não tem a fatura do mês passado de {lista}. "
            "Por enquanto, veja só os números deste mês.")
