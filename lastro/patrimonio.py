"""Patrimônio: tudo o que o Felipe tem menos tudo o que ele deve.

Regras (combinadas com o Felipe):
- Ativos: contas, bens (com depreciação automática opcional), a receber de empréstimos (capital + juros
  contratados), a receber de pessoas (o que devem hoje), consórcio (o já pago; contemplado -> o bem entra),
  FGTS e investimentos (valor informado).
- Passivos: saldo das dívidas (só a amortização reduz) e a sua parte do cartão em aberto.
- Fotos: no primeiro e no último dia de cada mês (o app grava a de início ao abrir no mês e atualiza a de fim
  a cada abertura), para a visão do ano mês a mês.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import date

from lastro.banco import gravar_config, ler_config
from lastro.datas import hoje_iso, mes_atual, somar_meses

TIPOS_BEM = {"imovel": "Imóvel", "veiculo": "Veículo", "terreno": "Terreno", "investimento": "Investimento",
             "fgts": "FGTS / direitos", "outro": "Outro bem"}
ICONES_BEM = {"imovel": ("HOME_ROUNDED", "#f97316"), "veiculo": ("DIRECTIONS_CAR_ROUNDED", "#0ea5e9"),
              "terreno": ("LANDSCAPE_ROUNDED", "#84cc16"), "investimento": ("SAVINGS_ROUNDED", "#10b981"),
              "fgts": ("WORK_ROUNDED", "#6366f1"), "outro": ("CATEGORY_ROUNDED", "#64748b")}
DEPRECIACAO_PADRAO = {"veiculo": 1000}     # 10% ao ano (em centésimos de %)


@dataclass
class Bem:
    id: int | None
    nome: str
    tipo: str
    valor: int                    # valor na data da avaliação
    data_avaliacao: str
    depreciacao: int = 0          # % ao ano em centésimos (1000 = 10%)
    divida_id: int | None = None  # financiamento ou consórcio ligado a este bem
    ativo: bool = True
    obs: str = ""


def _bem(r) -> Bem:
    return Bem(r["id"], r["nome"], r["tipo"], r["valor"], r["data_avaliacao"], r["depreciacao"], r["divida_id"],
               bool(r["ativo"]), r["obs"])


def salvar_bem(con: sqlite3.Connection, b: Bem) -> int:
    if not b.nome.strip():
        raise ValueError("Dê um nome para o bem (ex.: Apartamento, Carro).")
    if b.tipo not in TIPOS_BEM:
        raise ValueError("Escolha o tipo do bem.")
    if b.valor < 0:
        raise ValueError("O valor não pode ser negativo.")
    if not 0 <= b.depreciacao <= 5000:
        raise ValueError("A depreciação precisa ficar entre 0% e 50% ao ano.")
    vals = (b.nome.strip(), b.tipo, b.valor, b.data_avaliacao, b.depreciacao, b.divida_id, int(b.ativo), b.obs.strip())
    with con:
        if b.id is None:
            b.id = con.execute("INSERT INTO bens (nome, tipo, valor, data_avaliacao, depreciacao, divida_id, ativo, "
                               "obs) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", vals).lastrowid
        else:
            con.execute("UPDATE bens SET nome=?, tipo=?, valor=?, data_avaliacao=?, depreciacao=?, divida_id=?, "
                        "ativo=?, obs=? WHERE id=?", vals + (b.id,))
    return b.id


def listar_bens(con: sqlite3.Connection, incluir_inativos: bool = False) -> list[Bem]:
    sql = "SELECT * FROM bens" + ("" if incluir_inativos else " WHERE ativo = 1") + " ORDER BY valor DESC"
    return [_bem(r) for r in con.execute(sql)]


def obter_bem(con: sqlite3.Connection, bem_id: int) -> Bem:
    r = con.execute("SELECT * FROM bens WHERE id = ?", (bem_id,)).fetchone()
    if r is None:
        raise ValueError("Bem não encontrado.")
    return _bem(r)


def excluir_bem(con: sqlite3.Connection, bem_id: int) -> None:
    with con:
        con.execute("DELETE FROM bens WHERE id = ?", (bem_id,))


def valor_atual(b: Bem, data: str | None = None) -> int:
    """Valor com a depreciação aplicada desde a avaliação (composta, por dia)."""
    if not b.depreciacao:
        return b.valor
    dias = (date.fromisoformat(data or hoje_iso()) - date.fromisoformat(b.data_avaliacao)).days
    if dias <= 0:
        return b.valor
    return round(b.valor * (1 - b.depreciacao / 10000) ** (dias / 365))


# ---------------------------------------------------------------- composição

@dataclass
class Linha:
    nome: str
    valor: int
    detalhe: str = ""
    icone: str = "CIRCLE_ROUNDED"
    cor: str = "#64748b"
    destino: str | None = None     # tela onde se mexe nisso
    bem_id: int | None = None


@dataclass
class Grupo:
    nome: str
    cor: str
    linhas: list[Linha] = field(default_factory=list)

    @property
    def total(self) -> int:
        return sum(l.valor for l in self.linhas)


@dataclass
class Retrato:
    ativos: list[Grupo]
    passivos: list[Grupo]

    @property
    def total_ativos(self) -> int:
        return sum(g.total for g in self.ativos)

    @property
    def total_passivos(self) -> int:
        return sum(g.total for g in self.passivos)

    @property
    def liquido(self) -> int:
        return self.total_ativos - self.total_passivos


def retrato(con: sqlite3.Connection) -> Retrato:
    from lastro import cartoes as ct
    from lastro import contas
    from lastro import dividas as dv
    from lastro import emprestimos as em
    from lastro import pessoas as ps
    from lastro.dinheiro import brl

    g_contas = Grupo("Contas", "#2563eb")
    for c in contas.listar(con):
        s = contas.saldo(con, c.id)
        if s:
            g_contas.linhas.append(Linha(c.nome, s, c.banco or "", "ACCOUNT_BALANCE_WALLET_ROUNDED", c.cor, "contas"))

    dividas = {d.id: d for d in dv.listar(con)}
    saldos = {d.id: dv.saldo(con, d) for d in dividas.values()}
    g_bens = Grupo("Bens", "#f97316")
    g_fin = Grupo("Investimentos e FGTS", "#10b981")
    for b in listar_bens(con):
        v = valor_atual(b)
        icone, cor = ICONES_BEM.get(b.tipo, ICONES_BEM["outro"])
        det = TIPOS_BEM[b.tipo]
        if b.depreciacao:
            det += f" · perde {b.depreciacao / 100:g}% ao ano".replace(".", ",")
        if b.divida_id in saldos:
            det += f" · líquido {brl(v - saldos[b.divida_id])}"
        (g_fin if b.tipo in ("investimento", "fgts") else g_bens).linhas.append(
            Linha(b.nome, v, det, icone, cor, "patrimonio", b.id))

    g_receber = Grupo("A receber", "#a855f7")
    cart = em.carteira(con)
    if cart:
        g_receber.linhas.append(Linha("Empréstimos (capital + juros)", cart, "Investimentos", "HANDSHAKE_ROUNDED",
                                      "#a855f7", "investimentos"))
    pessoas = sum(max(0, ps.saldo(con, p.id)) for p in ps.listar(con))
    if pessoas:
        g_receber.linhas.append(Linha("Pessoas (devem hoje)", pessoas, "Cartões e Pessoas", "GROUP_ROUNDED",
                                      "#14b8a6", "cartoes"))
    bens_ligados = {b.divida_id for b in listar_bens(con) if b.divida_id}
    for d in dividas.values():
        if d.tipo == "consorcio" and not d.contemplado:
            pago = d.ja_pago + con.execute("SELECT COALESCE(sum(amortizacao), 0) FROM divida_movimentos WHERE "
                                           "divida_id = ?", (d.id,)).fetchone()[0]
            if pago:
                g_receber.linhas.append(Linha(f"{d.nome} (já pago)", pago, "Dívidas", "GROUPS_ROUNDED",
                                              "#0ea5e9", "dividas"))

    g_div = Grupo("Dívidas", "#ef4444")
    for d in dividas.values():
        if d.tipo == "consorcio" and not d.contemplado:
            continue          # antes da contemplação, o que falta pagar ainda não é dívida de um bem que você tem
        s = saldos[d.id]
        if s:
            icone, cor = dv.ICONES.get(d.tipo, dv.ICONES["outro"])
            det = dv.TIPOS[d.tipo] + (" · bem ligado" if d.id in bens_ligados else "")
            g_div.linhas.append(Linha(d.nome, s, det, icone, cor, "dividas"))
    g_cartao = Grupo("Cartões", "#14b8a6")
    cart_div = ct.divida_felipe(con)
    if cart_div > 0:
        g_cartao.linhas.append(Linha("Sua parte das faturas e parcelas", cart_div, "este mês em diante",
                                     "CREDIT_CARD_ROUNDED", "#14b8a6", "cartoes"))

    ativos = [g for g in (g_contas, g_bens, g_fin, g_receber) if g.linhas]
    passivos = [g for g in (g_div, g_cartao) if g.linhas]
    return Retrato(ativos, passivos)


# ---------------------------------------------------------------- fotos mensais

def registrar_foto(con: sqlite3.Connection, r: Retrato | None = None, hoje: str | None = None) -> None:
    """Grava a foto de início do mês (se ainda não tem) e atualiza a de fim (a mais recente do mês)."""
    r = r or retrato(con)
    h = hoje or hoje_iso()
    mes = h[:7]
    from lastro.painel import foto_cartao
    detalhe = json.dumps({"grupos": {g.nome: g.total for g in r.ativos + r.passivos}, "cartao": foto_cartao(con)},
                         ensure_ascii=False)
    with con:
        con.execute("INSERT OR IGNORE INTO patrimonio_fotos (mes, momento, data, ativos, passivos, detalhe) "
                    "VALUES (?, 'inicio', ?, ?, ?, ?)", (mes, h, r.total_ativos, r.total_passivos, detalhe))
        con.execute("INSERT INTO patrimonio_fotos (mes, momento, data, ativos, passivos, detalhe) "
                    "VALUES (?, 'fim', ?, ?, ?, ?) ON CONFLICT(mes, momento) DO UPDATE SET data = excluded.data, "
                    "ativos = excluded.ativos, passivos = excluded.passivos, detalhe = excluded.detalhe",
                    (mes, h, r.total_ativos, r.total_passivos, detalhe))


@dataclass
class Mes:
    mes: str
    inicio: int | None
    fim: int | None

    @property
    def variacao(self) -> int | None:
        if self.inicio is None or self.fim is None:
            return None
        return self.fim - self.inicio

    @property
    def variacao_pct(self) -> float | None:
        if self.variacao is None or not self.inicio:
            return None
        return self.variacao / abs(self.inicio) * 100


def ano(con: sqlite3.Connection, ano_: int) -> list[Mes]:
    fotos = {(r["mes"], r["momento"]): r["ativos"] - r["passivos"] for r in con.execute(
        "SELECT * FROM patrimonio_fotos WHERE mes LIKE ?", (f"{ano_}-%",))}
    return [Mes(f"{ano_}-{m:02d}", fotos.get((f"{ano_}-{m:02d}", "inicio")), fotos.get((f"{ano_}-{m:02d}", "fim")))
            for m in range(1, 13)]


def anos_com_fotos(con: sqlite3.Connection) -> list[int]:
    anos = [int(r[0]) for r in con.execute("SELECT DISTINCT substr(mes, 1, 4) FROM patrimonio_fotos ORDER BY 1")]
    return anos or [int(mes_atual()[:4])]


def variacao_mes_anterior(con: sqlite3.Connection, liquido: int, mes: str | None = None) -> int | None:
    anterior = somar_meses(mes or mes_atual(), -1)
    r = con.execute("SELECT ativos - passivos FROM patrimonio_fotos WHERE mes = ? AND momento = 'fim'",
                    (anterior,)).fetchone()
    if r is None:
        r = con.execute("SELECT ativos - passivos FROM patrimonio_fotos WHERE mes = ? AND momento = 'inicio'",
                        (mes or mes_atual(),)).fetchone()
    return None if r is None else liquido - r[0]


def variacao_12m(con: sqlite3.Connection, liquido: int) -> int | None:
    """Para a saúde financeira: quanto o patrimônio mudou contra 12 meses atrás (ou a foto mais antiga)."""
    alvo = somar_meses(mes_atual(), -12)
    r = con.execute("SELECT ativos - passivos, mes FROM patrimonio_fotos WHERE mes >= ? ORDER BY mes, momento DESC "
                    "LIMIT 1", (alvo,)).fetchone()
    if r is None or r[1] >= mes_atual():
        return None               # só fotos deste mês: ainda não dá para comparar
    return liquido - r[0]


# ---------------------------------------------------------------- meta

def meta(con: sqlite3.Connection) -> int:
    try:
        return int(ler_config(con, "meta_patrimonio", "0") or 0)
    except ValueError:
        return 0


def gravar_meta(con: sqlite3.Connection, valor: int) -> None:
    if valor < 0:
        raise ValueError("A meta não pode ser negativa.")
    gravar_config(con, "meta_patrimonio", str(valor))
