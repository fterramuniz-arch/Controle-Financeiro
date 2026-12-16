"""Números do Painel e da Análise (sem tela): balanço do mês em 4 visões, saldo por mês, saúde financeira.

Regras do balanço (combinadas com o Felipe):
- Planejado = tudo o que foi lançado no mês (efetivado ou não); Realizado = só o efetivado.
- Receitas, despesas e cartões são iguais nas visões "juros recebidos" e "juros contratados".
- Juros recebido planejado = juros das parcelas que vencem no mês; recebido realizado = juros que entraram de fato;
  contratado (planejado = realizado) = juros dos empréstimos feitos no mês (+ prorrogações, atrasos, juros extra).
- Cartões entram pela sua parte da fatura, no mês do vencimento. Dívidas: a parcela inteira entra no mês
  (família fica fora do balanço).
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

from lastro.datas import mes_atual, somar_meses


@dataclass
class Balanco:
    mes: str
    receitas_plan: int = 0
    receitas_real: int = 0
    despesas_plan: int = 0
    despesas_real: int = 0
    cartoes_plan: int = 0
    cartoes_real: int = 0
    juros_rec_plan: int = 0
    juros_contratado: int = 0
    juros_rec_real: int = 0
    itens_total: int = 0
    itens_efetivados: int = 0

    # as quatro colunas, na ordem combinada
    def colunas(self) -> list[dict]:
        base_p = self.receitas_plan - self.despesas_plan - self.cartoes_plan
        base_r = self.receitas_real - self.despesas_real - self.cartoes_real
        return [
            {"titulo": "Planejado", "sub": "juros recebidos", "receitas": self.receitas_plan,
             "juros": self.juros_rec_plan, "despesas": self.despesas_plan, "cartoes": self.cartoes_plan,
             "balanco": base_p + self.juros_rec_plan},
            {"titulo": "Planejado", "sub": "juros contratados", "receitas": self.receitas_plan,
             "juros": self.juros_contratado, "despesas": self.despesas_plan, "cartoes": self.cartoes_plan,
             "balanco": base_p + self.juros_contratado},
            {"titulo": "Realizado", "sub": "juros recebidos", "receitas": self.receitas_real,
             "juros": self.juros_rec_real, "despesas": self.despesas_real, "cartoes": self.cartoes_real,
             "balanco": base_r + self.juros_rec_real},
            {"titulo": "Realizado", "sub": "juros contratados", "receitas": self.receitas_real,
             "juros": self.juros_contratado, "despesas": self.despesas_real, "cartoes": self.cartoes_real,
             "balanco": base_r + self.juros_contratado},
        ]

    @property
    def saidas_plan(self) -> int:
        return self.despesas_plan + self.cartoes_plan

    @property
    def saidas_real(self) -> int:
        return self.despesas_real + self.cartoes_real

    @property
    def percentual_efetivado(self) -> float:
        return self.itens_efetivados / self.itens_total if self.itens_total else 0.0


def balanco(con: sqlite3.Connection, mes: str, itens: list | None = None) -> Balanco:
    from lastro import cartoes as ct
    from lastro import emprestimos as em
    b = Balanco(mes)
    for i in itens if itens is not None else ct.itens_do_mes_com_cartoes(con, mes):
        if i.fora_balanco or i.ignorado:
            continue
        if i.origem == "emprestimo_juros":
            continue                      # juros recebidos entram pela linha de juros
        b.itens_total += 1
        b.itens_efetivados += int(i.efetivado)
        if i.tipo == "receita":
            b.receitas_plan += i.valor
            b.receitas_real += i.valor if i.efetivado else 0
        elif i.origem == "fatura_resumo":
            b.cartoes_plan += i.valor
            b.cartoes_real += i.valor if i.efetivado else 0
        else:
            b.despesas_plan += i.valor
            b.despesas_real += i.valor if i.efetivado else 0
    b.juros_rec_plan = em.juros_recebido_planejado(con, mes)
    b.juros_contratado = em.juros_contratados(con, mes)
    b.juros_rec_real = em.juros_recebidos(con, mes)
    return b


# ---------------------------------------------------------------- saldo por mês (estilo Mobills)

@dataclass
class LinhaMes:
    mes: str
    receitas: int
    saidas: int
    balanco_recebido: int
    balanco_contratado: int
    previsto: bool            # mês atual ou futuro: valores planejados


def saldo_por_mes(con: sqlite3.Connection, ano: int) -> list[LinhaMes]:
    atual = mes_atual()
    saida = []
    for m in range(1, 13):
        mes = f"{ano}-{m:02d}"
        b = balanco(con, mes)
        if mes < atual:
            c_rec, c_con = b.colunas()[2], b.colunas()[3]
        else:
            c_rec, c_con = b.colunas()[0], b.colunas()[1]
        saida.append(LinhaMes(mes, c_rec["receitas"], c_rec["despesas"] + c_rec["cartoes"], c_rec["balanco"],
                              c_con["balanco"], mes >= atual))
    return saida


def meses_com_movimento(linhas: list[LinhaMes]) -> list[LinhaMes]:
    """Tira os meses vazios do começo do ano (antes de começar a usar o app)."""
    linhas = list(linhas)
    while linhas and not (linhas[0].receitas or linhas[0].saidas or linhas[0].balanco_contratado):
        linhas.pop(0)
    return linhas


# ---------------------------------------------------------------- cartão: dia 1º x hoje

@dataclass
class TermometroCartao:
    divida_inicio: int | None
    divida_hoje: int
    parceladas_qtd_inicio: int | None
    parceladas_qtd_hoje: int
    parceladas_inicio: int | None
    parceladas_hoje: int


def foto_cartao(con: sqlite3.Connection) -> dict:
    from lastro import cartoes as ct
    qtd, valor = ct.parceladas_ativas(con)
    return {"divida": ct.divida_felipe(con), "parceladas_qtd": qtd, "parceladas": valor}


def termometro_cartao(con: sqlite3.Connection, mes: str | None = None) -> TermometroCartao:
    import json
    mes = mes or mes_atual()
    fotos = {r["momento"]: r["detalhe"] for r in con.execute(
        "SELECT momento, detalhe FROM patrimonio_fotos WHERE mes = ?", (mes,))}

    def ler(momento) -> dict:
        try:
            return json.loads(fotos.get(momento) or "{}").get("cartao") or {}
        except (ValueError, AttributeError):
            return {}
    ini = ler("inicio")
    fim = foto_cartao(con) if mes == mes_atual() else ler("fim")
    return TermometroCartao(ini.get("divida"), fim.get("divida", 0), ini.get("parceladas_qtd"),
                            fim.get("parceladas_qtd", 0), ini.get("parceladas"), fim.get("parceladas", 0))


# ---------------------------------------------------------------- saúde financeira

@dataclass
class Indicador:
    chave: str
    valor: float | None
    texto: str
    rotulo: str
    nivel: int | None          # 2 verde, 1 amarelo, 0 vermelho, None sem dados
    explicacao: str = ""


@dataclass
class Saude:
    indicadores: list[Indicador] = field(default_factory=list)

    @property
    def pontos(self) -> float | None:
        validos = [i.nivel for i in self.indicadores if i.nivel is not None]
        return sum(validos) / (2 * len(validos)) if validos else None

    @property
    def nota(self) -> str:
        p = self.pontos
        if p is None:
            return "—"
        for limite, letra in ((0.95, "A"), (0.8, "B+"), (0.65, "B"), (0.5, "C+"), (0.35, "C")):
            if p >= limite:
                return letra
        return "D"

    @property
    def veredito(self) -> tuple[str, str]:
        """(frase, cor) do veredito geral."""
        p = self.pontos
        if p is None:
            return "Ainda sem dados", "#64748b"
        if p >= 0.75:
            return "Você está bem", "verde"
        if p >= 0.45:
            return "Atenção", "amarelo"
        return "Aperte os cintos", "vermelho"


def _nivel(valor: float | None, verde: float, amarelo: float, maior_melhor: bool = True) -> int | None:
    if valor is None:
        return None
    if maior_melhor:
        return 2 if valor >= verde else (1 if valor >= amarelo else 0)
    return 2 if valor <= verde else (1 if valor <= amarelo else 0)


def gasto_medio(con: sqlite3.Connection, mes: str, meses: int = 3) -> int:
    """Média do que saiu (despesas + cartões, realizado) nos meses anteriores; se não houver, o planejado do mês."""
    valores = [balanco(con, somar_meses(mes, -n)).saidas_real for n in range(1, meses + 1)]
    valores = [v for v in valores if v > 0]
    if valores:
        return round(sum(valores) / len(valores))
    return balanco(con, mes).saidas_plan


def reserva(con: sqlite3.Connection) -> int:
    """Dinheiro guardado: contas fora do disponível (reservas); sem nenhuma, poupanças."""
    from lastro import contas
    lista = contas.listar(con)
    fora = [c for c in lista if not c.no_disponivel]
    if not fora:
        fora = [c for c in lista if c.tipo == "poupanca"]
    return sum(max(0, contas.saldo(con, c.id)) for c in fora)


def saude(con: sqlite3.Connection, mes: str | None = None) -> Saude:
    from lastro import dividas as dv
    from lastro import patrimonio as pt
    from lastro.dinheiro import brl
    mes = mes or mes_atual()
    b = balanco(con, mes)
    renda = b.receitas_plan + b.juros_rec_plan
    sobra = b.colunas()[0]["balanco"]
    s = Saude()

    pct_sobra = sobra / renda * 100 if renda else None
    s.indicadores.append(Indicador(
        "sobra", pct_sobra, f"{pct_sobra:.0f}%" if pct_sobra is not None else "—", "Sobra do mês (da renda)",
        _nivel(pct_sobra, 20, 5), f"Sobram {brl(sobra)} de {brl(renda)} planejados. Bom: 20% ou mais."))

    gasto = gasto_medio(con, mes)
    res = reserva(con)
    meses_res = res / gasto if gasto else None
    s.indicadores.append(Indicador(
        "reserva", meses_res, (f"{meses_res:.1f} meses".replace(".", ",")) if meses_res is not None else "—",
        "Reserva de emergência", _nivel(meses_res, 6, 3),
        f"{brl(res)} guardados ÷ {brl(gasto)} de gasto médio por mês. Bom: 6 meses ou mais."))

    parcelas = dv.comprometimento(con, mes)
    pct_div = parcelas / renda * 100 if renda else None
    s.indicadores.append(Indicador(
        "dividas", pct_div, f"{pct_div:.0f}%" if pct_div is not None else "—", "Renda c/ dívidas",
        _nivel(pct_div, 30, 40, maior_melhor=False),
        f"Parcelas de dívidas do mês: {brl(parcelas)}. Bom: até 30% da renda."))

    liquido = pt.retrato(con).liquido
    var = pt.variacao_12m(con, liquido)
    base = liquido - var if var is not None else 0
    pct_pat = var / abs(base) * 100 if var is not None and base else None
    s.indicadores.append(Indicador(
        "patrimonio", pct_pat, (f"{pct_pat:+.1f}%".replace(".", ",")) if pct_pat is not None else "—",
        "Patrimônio em 12 meses", _nivel(pct_pat, 5, 0),
        "Quanto o patrimônio cresceu contra 12 meses atrás (ou a foto mais antiga). Bom: 5% ou mais."
        if pct_pat is not None else "Aparece quando houver fotos de meses anteriores."))
    return s


# ---------------------------------------------------------------- série de meses (abas Despesas, Receitas, Balanço)

@dataclass
class PontoMes:
    """Um mês do gráfico, já com a regra combinada: mês que passou = realizado (como fechou no último dia);
    mês atual e meses futuros = planejado."""
    mes: str
    fase: str                 # "passado", "atual" ou "futuro"
    receitas: int
    despesas: int
    cartoes: int
    juros_recebidos: int
    juros_contratados: int

    @property
    def saidas(self) -> int:
        return self.despesas + self.cartoes

    @property
    def balanco_recebido(self) -> int:
        return self.receitas + self.juros_recebidos - self.saidas

    @property
    def balanco_contratado(self) -> int:
        return self.receitas + self.juros_contratados - self.saidas

    def juros(self, visao: str) -> int:
        return self.juros_contratados if visao == "contratados" else self.juros_recebidos

    def balanco(self, visao: str) -> int:
        return self.balanco_contratado if visao == "contratados" else self.balanco_recebido


def ponto_mes(con: sqlite3.Connection, mes: str, atual: str | None = None) -> PontoMes:
    atual = atual or mes_atual()
    b = balanco(con, mes)
    if mes < atual:
        return PontoMes(mes, "passado", b.receitas_real, b.despesas_real, b.cartoes_real, b.juros_rec_real,
                        b.juros_contratado)
    return PontoMes(mes, "atual" if mes == atual else "futuro", b.receitas_plan, b.despesas_plan, b.cartoes_plan,
                    b.juros_rec_plan, b.juros_contratado)


def serie_meses(con: sqlite3.Connection, inicio: str, n: int = 12, atual: str | None = None) -> list[PontoMes]:
    return [ponto_mes(con, somar_meses(inicio, k), atual) for k in range(n)]


def janela_hoje(atual: str | None = None) -> str:
    """Início da janela de 12 meses que deixa o mês atual no meio (6 antes, 5 depois)."""
    return somar_meses(atual or mes_atual(), -6)


def media_3m(serie: list[PontoMes], indice: int, valor) -> int | None:
    """Média dos 3 meses antes do mês `indice` (precisa de 3 meses antes dele na série).
    Meses zerados (antes de começar a usar o app) não entram na conta."""
    if indice < 3:
        return None
    vals = [v for v in (valor(x) for x in serie[indice - 3:indice]) if v]
    return round(sum(vals) / len(vals)) if vals else None
