"""Orçamento: limite mensal por categoria, só a sua parte.

- O limite repete todo mês até você mudar (vale a partir do mês escolhido).
- Dá para ajustar só um mês.
- Gasto = efetivado + provisionado do mês (subcategorias somam na principal).
- Opcional por categoria: a sobra acumula para o mês seguinte.
"""

import sqlite3
from dataclasses import dataclass

from lastro import lancamentos as lanc
from lastro.categorias import arvore
from lastro.datas import somar_meses


def definir_limite(con: sqlite3.Connection, categoria_id: int, mes: str, valor: int, so_este_mes: bool = False) -> None:
    if valor < 0:
        raise ValueError("O limite não pode ser negativo.")
    with con:
        con.execute("INSERT INTO orcamento_limites (categoria_id, mes_inicio, valor, so_este_mes) VALUES (?, ?, ?, ?) "
                    "ON CONFLICT(categoria_id, mes_inicio, so_este_mes) DO UPDATE SET valor = excluded.valor",
                    (categoria_id, mes, valor, int(so_este_mes)))


def limite(con: sqlite3.Connection, categoria_id: int, mes: str) -> int | None:
    r = con.execute("SELECT valor FROM orcamento_limites WHERE categoria_id = ? AND mes_inicio = ? AND so_este_mes = 1",
                    (categoria_id, mes)).fetchone()
    if r:
        return r[0]
    r = con.execute("SELECT valor FROM orcamento_limites WHERE categoria_id = ? AND mes_inicio <= ? AND so_este_mes = 0 "
                    "ORDER BY mes_inicio DESC LIMIT 1", (categoria_id, mes)).fetchone()
    return r[0] if r and r[0] > 0 else None


def definir_acumula(con: sqlite3.Connection, categoria_id: int, acumula: bool) -> None:
    with con:
        con.execute("INSERT INTO orcamento_acumula (categoria_id, acumula) VALUES (?, ?) "
                    "ON CONFLICT(categoria_id) DO UPDATE SET acumula = excluded.acumula", (categoria_id, int(acumula)))


def acumula(con: sqlite3.Connection, categoria_id: int) -> bool:
    r = con.execute("SELECT acumula FROM orcamento_acumula WHERE categoria_id = ?", (categoria_id,)).fetchone()
    return bool(r and r[0])


def _ids_familia(con, categoria_id: int) -> set[int]:
    return {categoria_id} | {r[0] for r in con.execute("SELECT id FROM categorias WHERE pai_id = ?", (categoria_id,))}


def gasto(con: sqlite3.Connection, categoria_id: int, mes: str, itens: list[lanc.Item] | None = None) -> tuple[int, int]:
    """(efetivado, provisionado) do mês na categoria e subcategorias."""
    ids = _ids_familia(con, categoria_id)
    itens = itens if itens is not None else _itens(con, mes)
    efet = prov = 0
    for i in itens:
        if i.tipo != "despesa" or i.categoria_id not in ids or i.fora_balanco:
            continue
        if i.efetivado:
            efet += i.valor
        else:
            prov += i.valor
    return efet, prov


def sobra_anterior(con: sqlite3.Connection, categoria_id: int, mes: str, profundidade: int = 12) -> int:
    """Sobra acumulada dos meses anteriores (só se a categoria acumula)."""
    if not acumula(con, categoria_id) or profundidade == 0:
        return 0
    anterior = somar_meses(mes, -1)
    lim = limite(con, categoria_id, anterior)
    if lim is None:
        return 0
    efet, prov = gasto(con, categoria_id, anterior)
    sobra = lim + sobra_anterior(con, categoria_id, anterior, profundidade - 1) - efet - prov
    return max(sobra, 0)


def sugestao(con: sqlite3.Connection, categoria_id: int, mes: str) -> int:
    """Média do efetivado nos 3 meses anteriores, arredondada para cima em R$ 10."""
    total = sum(gasto(con, categoria_id, somar_meses(mes, -k))[0] for k in (1, 2, 3))
    media = total / 3
    return int(-(-media // 1000) * 1000) if media else 0


@dataclass
class LinhaOrcamento:
    categoria_id: int
    nome: str
    icone: str
    cor: str
    limite: int | None
    efetivado: int
    provisionado: int
    sobra_anterior: int = 0

    @property
    def usado(self) -> int:
        return self.efetivado + self.provisionado

    @property
    def disponivel(self) -> int:
        return (self.limite or 0) + self.sobra_anterior

    @property
    def percentual(self) -> float:
        return self.usado / self.disponivel if self.disponivel else 0.0

    @property
    def cor_barra(self) -> str:
        if self.percentual > 1:
            return "vermelho"
        if self.percentual >= 0.8:
            return "amarelo"
        return "verde"


def _itens(con, mes: str) -> list:
    """Lançamentos + sua parte das compras no cartão (pelo mês da fatura), cada uma na sua categoria."""
    from lastro import cartoes
    return lanc.itens_do_mes(con, mes) + cartoes.itens_por_categoria(con, mes)


def painel(con: sqlite3.Connection, mes: str) -> list[LinhaOrcamento]:
    itens = _itens(con, mes)
    linhas = []
    for c in arvore(con, "despesa"):
        for x in [c] + c.filhas:
            lim = limite(con, x.id, mes)
            efet, prov = gasto(con, x.id, mes, itens)
            if lim is None and x is not c:
                continue
            nome = x.nome if x is c else f"{c.nome} › {x.nome}"
            linhas.append(LinhaOrcamento(x.id, nome, x.icone, x.cor, lim, efet, prov,
                                         sobra_anterior(con, x.id, mes) if lim else 0))
    return linhas


def resumo(con: sqlite3.Connection, mes: str) -> dict:
    itens = lanc.itens_do_mes(con, mes)
    t = lanc.totais(itens)
    orcado = sum(l.limite or 0 for l in painel(con, mes) if l.limite)
    return {"orcado": orcado, "receita_prevista": t.receitas_previstas,
            "sobra_planejada": t.receitas_previstas - orcado}


def alerta_ao_lancar(con: sqlite3.Connection, item: lanc.Item) -> str | None:
    """Mensagem quando uma despesa deixa a categoria perto (80%) ou acima do limite."""
    if item.tipo != "despesa" or not item.categoria_id:
        return None
    mes = item.regra_mes or item.data[:7]
    candidatos = [item.categoria_id]
    pai = con.execute("SELECT pai_id FROM categorias WHERE id = ?", (item.categoria_id,)).fetchone()
    if pai and pai[0]:
        candidatos.append(pai[0])
    for cid in candidatos:
        lim = limite(con, cid, mes)
        if not lim:
            continue
        efet, prov = gasto(con, cid, mes)
        total = lim + sobra_anterior(con, cid, mes)
        nome = con.execute("SELECT nome FROM categorias WHERE id = ?", (cid,)).fetchone()[0]
        usado = efet + prov
        if usado > total:
            from lastro.dinheiro import brl
            return f"Atenção: {nome} passou do limite do mês em {brl(usado - total)}."
        if usado >= 0.8 * total:
            return f"Atenção: {nome} já usou {round(usado / total * 100)}% do limite do mês."
    return None
