"""Análise do mês: o app "conversando" com o Felipe, por regras e contas (sem IA externa, funciona offline).

Tom direto e sério. Partes (aprovadas):
- veredito com cor (Você está bem / Atenção / Aperte os cintos);
- 3 frases principais, escolhidas pelo impacto em R$;
- ritmo do mês (dia X, já saiu Y% do mês típico);
- comparações: mês passado, média de 3 meses e o mesmo mês do ano passado;
- categorias que mais subiram e caíram, maiores gastos;
- alertas (orçamento, saldo negativo previsto, atrasos, dívida do cartão subindo, assinatura nova ou mais cara);
- elogios.
"""
from __future__ import annotations

import calendar
import sqlite3
from dataclasses import dataclass, field
from datetime import date

from lastro import painel as pn
from lastro.datas import hoje_iso, mes_atual, mes_extenso, somar_meses
from lastro.dinheiro import brl

OUTROS = -1
DIVIDAS = -2
INVESTIMENTOS = -3
PSEUDO = {OUTROS: ("Outros (sem categoria)", "LABEL_ROUNDED", "#94a3b8"),
          DIVIDAS: ("Parcelas de dívidas", "TRENDING_DOWN_ROUNDED", "#f97316"),
          INVESTIMENTOS: ("Empréstimos recebidos", "HANDSHAKE_ROUNDED", "#a855f7")}


@dataclass
class Frase:
    texto: str
    impacto: int          # em centavos, para ordenar
    tipo: str = "info"    # info | bom | ruim
    icone: str = "INFO_ROUNDED"


@dataclass
class CategoriaMes:
    id: int
    nome: str
    icone: str
    cor: str
    atual: int
    media: int

    @property
    def diferenca(self) -> int:
        return self.atual - self.media

    @property
    def pct(self) -> float | None:
        return self.diferenca / self.media * 100 if self.media else None


@dataclass
class Ritmo:
    dia: int
    dias: int
    gasto: int
    tipico: int
    base: str = "historico"      # historico (média de 3 meses) | planejado (sem histórico ainda)

    @property
    def pct_mes(self) -> float:
        return self.dia / self.dias

    @property
    def pct_gasto(self) -> float | None:
        return self.gasto / self.tipico if self.tipico else None

    @property
    def situacao(self) -> str:
        """'acima', 'abaixo' ou 'no ritmo' (folga de 10 pontos)."""
        if self.pct_gasto is None or self.base != "historico":
            return "sem base"
        if self.pct_gasto > self.pct_mes + 0.10:
            return "acima"
        if self.pct_gasto < self.pct_mes - 0.10:
            return "abaixo"
        return "no ritmo"


@dataclass
class Comparacao:
    rotulo: str
    receitas: int | None
    saidas: int | None
    balanco: int | None


@dataclass
class Analise:
    mes: str
    veredito: str
    cor: str                      # verde | amarelo | vermelho
    principais: list[Frase] = field(default_factory=list)
    ritmo: Ritmo | None = None
    comparacoes: list[Comparacao] = field(default_factory=list)
    categorias: list[CategoriaMes] = field(default_factory=list)
    maiores: list[tuple[str, int, str]] = field(default_factory=list)   # (descrição, valor, data)
    alertas: list[Frase] = field(default_factory=list)
    elogios: list[Frase] = field(default_factory=list)
    nota: str = "—"
    fechado: bool = False         # mês já terminou: vira o relatório completo


# ---------------------------------------------------------------- gastos por categoria

def _itens_categoria(con, mes: str) -> list:
    from lastro import cartoes as ct
    from lastro import lancamentos as lanc
    return [i for i in lanc.itens_do_mes(con, mes) + ct.itens_por_categoria(con, mes)
            if i.tipo == "despesa" and not i.fora_balanco and not i.ignorado]


def _raizes(con) -> dict[int, tuple[int, str, str, str]]:
    """categoria -> (categoria principal, nome, ícone, cor)."""
    linhas = {r["id"]: r for r in con.execute("SELECT id, nome, icone, cor, pai_id FROM categorias")}
    saida = {}
    for cid, r in linhas.items():
        raiz = linhas.get(r["pai_id"]) if r["pai_id"] else r
        raiz = raiz or r
        saida[cid] = (raiz["id"], raiz["nome"], raiz["icone"], raiz["cor"])
    return saida


def gastos_por_categoria(con: sqlite3.Connection, mes: str, raizes: dict | None = None) -> dict[int, int]:
    raizes = raizes or _raizes(con)
    tot: dict[int, int] = {}
    for i in _itens_categoria(con, mes):
        if i.categoria_id in raizes:
            chave = raizes[i.categoria_id][0]
        else:
            chave = DIVIDAS if i.origem in ("divida", "divida_prevista") else OUTROS
        tot[chave] = tot.get(chave, 0) + i.valor
    return tot


def categorias(con: sqlite3.Connection, mes: str) -> list[CategoriaMes]:
    raizes = _raizes(con)
    atual = gastos_por_categoria(con, mes, raizes)
    anteriores = [gastos_por_categoria(con, somar_meses(mes, -n), raizes) for n in (1, 2, 3)]
    usados = [a for a in anteriores if a] or [{}]
    ids = set(atual) | {k for a in anteriores for k in a}
    info = {v[0]: v[1:] for v in raizes.values()}
    saida = []
    for cid in ids:
        media = round(sum(a.get(cid, 0) for a in usados) / len(usados))
        nome, icone, cor = info.get(cid, PSEUDO.get(cid, PSEUDO[OUTROS]))
        saida.append(CategoriaMes(cid, nome, icone, cor, atual.get(cid, 0), media))
    saida.sort(key=lambda c: -abs(c.diferenca))
    return saida


def maiores_gastos(con: sqlite3.Connection, mes: str, n: int = 5) -> list[tuple[str, int, str]]:
    itens = sorted(_itens_categoria(con, mes), key=lambda i: -i.valor)[:n]
    return [(i.descricao, i.valor, i.data) for i in itens]


# ---------------------------------------------------------------- ritmo e comparações

def ritmo(con: sqlite3.Connection, mes: str, hoje: str | None = None) -> Ritmo:
    h = hoje or hoje_iso()
    a, m = int(mes[:4]), int(mes[5:7])
    dias = calendar.monthrange(a, m)[1]
    if mes < h[:7]:
        dia = dias
    elif mes > h[:7]:
        dia = 0
    else:
        dia = int(h[8:10])
    b = pn.balanco(con, mes)
    tem_historico = any(pn.balanco(con, somar_meses(mes, -n)).saidas_real for n in (1, 2, 3))
    return Ritmo(dia, dias, b.saidas_real, pn.gasto_medio(con, mes), "historico" if tem_historico else "planejado")


def _comparacao(con, rotulo: str, meses: list[str], realizado: bool) -> Comparacao:
    bs = [pn.balanco(con, m) for m in meses]
    bs = [b for b in bs if b.itens_total]
    if not bs:
        return Comparacao(rotulo, None, None, None)
    n = len(bs)
    col = 2 if realizado else 0
    rec = round(sum(b.colunas()[col]["receitas"] + b.colunas()[col]["juros"] for b in bs) / n)
    sai = round(sum(b.colunas()[col]["despesas"] + b.colunas()[col]["cartoes"] for b in bs) / n)
    return Comparacao(rotulo, rec, sai, rec - sai)


def comparacoes(con: sqlite3.Connection, mes: str) -> list[Comparacao]:
    atual = mes_atual()
    return [
        _comparacao(con, f"{mes_extenso(mes)} (planejado)", [mes], realizado=False),
        _comparacao(con, f"{mes_extenso(somar_meses(mes, -1))}", [somar_meses(mes, -1)], realizado=True),
        _comparacao(con, "Média dos 3 meses anteriores", [somar_meses(mes, -n) for n in (1, 2, 3)], realizado=True),
        _comparacao(con, f"{mes_extenso(somar_meses(mes, -12))} (ano passado)", [somar_meses(mes, -12)],
                    realizado=somar_meses(mes, -12) < atual),
    ]


# ---------------------------------------------------------------- alertas e elogios

def alertas_e_elogios(con: sqlite3.Connection, mes: str, cats: list[CategoriaMes], b: pn.Balanco,
                      saude: pn.Saude) -> tuple[list[Frase], list[Frase]]:
    from lastro import cartoes as ct
    from lastro import contas
    from lastro import dividas as dv
    from lastro import emprestimos as em
    from lastro import lancamentos as lanc
    from lastro import orcamento as orc
    alertas: list[Frase] = []
    elogios: list[Frase] = []
    hoje = hoje_iso()
    corrente = mes == mes_atual()

    # orçamento
    for l in orc.painel(con, mes):
        if not l.limite:
            continue
        if l.percentual > 1:
            alertas.append(Frase(f"{l.nome} passou do orçamento em {brl(l.usado - l.disponivel)} "
                                 f"({l.percentual * 100:.0f}% do limite).", l.usado - l.disponivel, "ruim",
                                 "TRACK_CHANGES_ROUNDED"))
        elif l.percentual >= 0.8 and corrente:
            alertas.append(Frase(f"{l.nome} já usou {l.percentual * 100:.0f}% do orçamento; restam "
                                 f"{brl(l.disponivel - l.usado)}.", l.disponivel - l.usado, "info",
                                 "TRACK_CHANGES_ROUNDED"))

    # saldo negativo previsto
    balanco_plan = b.colunas()[0]["balanco"]
    if balanco_plan < 0:
        alertas.append(Frase(f"O mês fecha negativo no planejado: faltam {brl(-balanco_plan)}.", -balanco_plan,
                             "ruim", "TRENDING_DOWN_ROUNDED"))
    if corrente:
        for c in contas.listar(con):
            prev = contas.previsto_fim_mes(con, c.id)
            if prev < 0:
                alertas.append(Frase(f"A conta {c.nome} deve ficar negativa no fim do mês ({brl(prev, True)}).",
                                     -prev, "ruim", "ACCOUNT_BALANCE_WALLET_ROUNDED"))

    # atrasos
    if corrente:
        atrasados = [i for i in lanc.itens_do_mes(con, mes) + lanc.atrasados_anteriores(con, mes)
                     if i.atrasado and not i.ignorado]
        if atrasados:
            alertas.append(Frase(f"{len(atrasados)} lançamento(s) vencido(s) sem efetivar, somando "
                                 f"{brl(sum(i.valor for i in atrasados))}.", sum(i.valor for i in atrasados), "ruim",
                                 "SCHEDULE_ROUNDED"))
        for f in ct.faturas_do_mes(con, mes):
            if f.situacao() == "Atrasada":
                alertas.append(Frase(f"Fatura {f.cartao.nome} vencida: faltam {brl(f.falta)}.", f.falta, "ruim",
                                     "CREDIT_CARD_ROUNDED"))
        atraso_emp = em.em_atraso(con)
        if atraso_emp:
            v = sum(p.saldo for p in atraso_emp)
            alertas.append(Frase(f"{len(atraso_emp)} parcela(s) de empréstimo em atraso para receber "
                                 f"({brl(v)}).", v, "ruim", "HANDSHAKE_ROUNDED"))
        for d in dv.listar(con):
            aviso = dv.aviso_familia(con, d)
            if aviso:
                alertas.append(Frase(f"{d.nome}: {aviso[0].lower() + aviso[1:]}", dv.juros_familia(con, d), "info",
                                     "FAMILY_RESTROOM_ROUNDED"))

    # cartão: este mês x mês passado; sem o mês passado no app, compara com o dia 1º
    from lastro import analise_cartao as ac
    resumo = ac.frase_resumo(comp := ac.analisar(con, mes))
    if resumo:
        frase, impacto = resumo
        (alertas if frase.tipo == "ruim" else elogios).append(Frase(frase.texto, impacto, frase.tipo, frase.icone))
    tc = pn.termometro_cartao(con, mes)
    if not comp.comparavel and tc.divida_inicio is not None:
        dif = tc.divida_hoje - tc.divida_inicio
        if dif > 0:
            alertas.append(Frase(f"A dívida do cartão (sua parte) subiu {brl(dif)} desde o dia 1º.", dif, "ruim",
                                 "CREDIT_SCORE_ROUNDED"))
        elif dif < 0:
            elogios.append(Frase(f"A dívida do cartão caiu {brl(-dif)} desde o dia 1º.", -dif, "bom",
                                 "CREDIT_SCORE_ROUNDED"))

    # assinaturas novas ou mais caras
    for c, valor in ct.assinaturas(con):
        if c.mes_primeira == mes:
            alertas.append(Frase(f"Assinatura nova no cartão: {c.descricao} ({brl(valor)} por mês).", valor * 12,
                                 "info", "SUBSCRIPTIONS_ROUNDED"))
    for r in con.execute("SELECT r.compra_id, r.valor, c.descricao FROM compra_reajustes r JOIN compras c "
                         "ON c.id = r.compra_id WHERE r.mes_inicio = ?", (mes,)):
        ant = con.execute("SELECT valor FROM compra_reajustes WHERE compra_id = ? AND mes_inicio < ? "
                          "ORDER BY mes_inicio DESC LIMIT 1", (r["compra_id"], mes)).fetchone()
        antes = ant[0] if ant else con.execute("SELECT valor FROM compras WHERE id = ?",
                                                (r["compra_id"],)).fetchone()[0]
        if r["valor"] > antes:
            alertas.append(Frase(f"{r['descricao']} ficou mais cara: de {brl(antes)} para {brl(r['valor'])} por mês.",
                                 (r["valor"] - antes) * 12, "info", "SUBSCRIPTIONS_ROUNDED"))

    # elogios
    if balanco_plan > 0:
        elogios.append(Frase(f"O planejado do mês fecha positivo: sobram {brl(balanco_plan)}.", balanco_plan, "bom",
                             "SAVINGS_ROUNDED"))
    for c in cats:
        if c.media and c.diferenca < 0 and (c.pct or 0) <= -15 and not corrente:
            elogios.append(Frase(f"Você gastou {brl(-c.diferenca)} a menos em {c.nome} que a média.", -c.diferenca,
                                 "bom", "THUMB_UP_ROUNDED"))
    ind = {i.chave: i for i in saude.indicadores}
    if ind.get("reserva") and ind["reserva"].nivel == 2:
        elogios.append(Frase(f"Reserva de emergência sólida: {ind['reserva'].texto}.", 0, "bom", "SHIELD_ROUNDED"))
    if ind.get("patrimonio") and ind["patrimonio"].nivel == 2:
        elogios.append(Frase(f"Seu patrimônio cresceu {ind['patrimonio'].texto} em 12 meses.", 0, "bom",
                             "ROCKET_LAUNCH_ROUNDED"))
    if corrente and not any(a.tipo == "ruim" and a.icone in ("SCHEDULE_ROUNDED", "CREDIT_CARD_ROUNDED")
                            for a in alertas) and b.itens_total:
        elogios.append(Frase("Nenhuma conta vencida sem pagar.", 0, "bom", "TASK_ALT_ROUNDED"))
    alertas.sort(key=lambda f: (f.tipo != "ruim", -f.impacto))
    elogios.sort(key=lambda f: -f.impacto)
    return alertas, elogios


# ---------------------------------------------------------------- montagem

def analisar(con: sqlite3.Connection, mes: str | None = None, hoje: str | None = None) -> Analise:
    mes = mes or mes_atual()
    b = pn.balanco(con, mes)
    saude = pn.saude(con, mes)
    cats = categorias(con, mes)
    alertas, elogios = alertas_e_elogios(con, mes, cats, b, saude)
    rt = ritmo(con, mes, hoje)

    # veredito por regras: balanço do mês + saúde + alertas graves
    graves = [a for a in alertas if a.tipo == "ruim"]
    balanco_plan = b.colunas()[0]["balanco"]
    pontos = saude.pontos
    if balanco_plan < 0 or (pontos is not None and pontos < 0.45) or len(graves) >= 4:
        veredito, cor = "Aperte os cintos", "vermelho"
    elif graves or (pontos is not None and pontos < 0.75) or rt.situacao == "acima":
        veredito, cor = "Atenção", "amarelo"
    else:
        veredito, cor = "Você está bem", "verde"

    # frases principais: o que mais pesa em R$
    candidatas: list[Frase] = []
    if b.itens_total:
        if balanco_plan >= 0:
            candidatas.append(Frase(f"Pelo planejado, sobram {brl(balanco_plan)} neste mês.", balanco_plan, "bom",
                                    "SAVINGS_ROUNDED"))
        else:
            candidatas.append(Frase(f"Pelo planejado, faltam {brl(-balanco_plan)} para fechar o mês.", -balanco_plan,
                                    "ruim", "TRENDING_DOWN_ROUNDED"))
    subiu = next((c for c in cats if c.diferenca > 0 and c.media), None)
    caiu = next((c for c in cats if c.diferenca < 0 and c.media), None)
    if subiu:
        candidatas.append(Frase(f"{subiu.nome} está {brl(subiu.diferenca)} acima da média de 3 meses "
                                f"({subiu.pct:+.0f}%).", subiu.diferenca, "ruim",
                                "NORTH_EAST_ROUNDED"))
    if caiu:
        candidatas.append(Frase(f"{caiu.nome} está {brl(-caiu.diferenca)} abaixo da média de 3 meses.",
                                -caiu.diferenca, "bom", "SOUTH_EAST_ROUNDED"))
    if b.juros_rec_plan:
        falta = b.juros_rec_plan - b.juros_rec_real
        if falta > 0:
            candidatas.append(Frase(f"Dos juros previstos para o mês ({brl(b.juros_rec_plan)}), já entraram "
                                    f"{brl(b.juros_rec_real)}.", falta, "info", "PERCENT_ROUNDED"))
    if b.juros_contratado:
        candidatas.append(Frase(f"Você contratou {brl(b.juros_contratado)} de juros novos no mês.",
                                b.juros_contratado, "bom", "HANDSHAKE_ROUNDED"))
    if rt.pct_gasto is not None and rt.dia and mes == mes_atual():
        if rt.situacao == "acima":
            candidatas.append(Frase(f"Gastos acima do ritmo: dia {rt.dia}, já saiu {rt.pct_gasto * 100:.0f}% do "
                                    "seu mês típico.", rt.gasto - round(rt.tipico * rt.pct_mes), "ruim",
                                    "SPEED_ROUNDED"))
    candidatas += [a for a in alertas if a.tipo == "ruim"]
    vistos, principais = set(), []
    for f in sorted(candidatas, key=lambda f: -f.impacto):
        if f.texto not in vistos:
            vistos.add(f.texto)
            principais.append(f)
        if len(principais) == 3:
            break

    return Analise(mes, veredito, cor, principais, rt, comparacoes(con, mes), cats, maiores_gastos(con, mes),
                   alertas, elogios, saude.nota, mes < (hoje or hoje_iso())[:7])


# ---------------------------------------------------------------- receitas por categoria (aba Receitas)

def receitas_por_categoria(con: sqlite3.Connection, mes: str) -> list[CategoriaMes]:
    """De onde vem o dinheiro do mês (planejado: efetivado ou não), por categoria principal.
    Os juros de empréstimos ficam de fora: eles aparecem no card "Juros do mês"."""
    from lastro import lancamentos as lanc
    raizes = _raizes(con)
    info = {v[0]: v[1:] for v in raizes.values()}
    tot: dict[int, int] = {}
    for i in lanc.itens_do_mes(con, mes):
        if i.tipo != "receita" or i.fora_balanco or i.ignorado or i.origem == "emprestimo_juros":
            continue
        chave = raizes[i.categoria_id][0] if i.categoria_id in raizes else (
            INVESTIMENTOS if i.origem == "emprestimo" else OUTROS)
        tot[chave] = tot.get(chave, 0) + i.valor
    saida = []
    for cid, valor in tot.items():
        nome, icone, cor = info.get(cid, PSEUDO.get(cid, PSEUDO[OUTROS]))
        saida.append(CategoriaMes(cid, nome, icone, cor, valor, 0))
    saida.sort(key=lambda c: -c.atual)
    return saida
