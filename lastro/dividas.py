"""Dívidas: o que o Felipe deve (financiamento, consórcio, empréstimo de família, outros).

Regras (combinadas com o Felipe):
- A parcela inteira sai no saldo do mês; no patrimônio só a amortização reduz a dívida.
- Financiamento: calculado pela tabela (SAC ou Price) a partir do saldo, da taxa e das parcelas que faltam;
  o saldo do extrato do banco corrige quando ele quiser.
- Consórcio: sem juros (saldo = parcelas que faltam × valor da parcela); o já pago vira patrimônio.
- Família: "pago quando posso"; os juros correm por dia sobre o saldo e o pagamento abate os juros
  acumulados primeiro. Esses pagamentos saem da conta mas NÃO entram no balanço do mês.
"""
from __future__ import annotations

import math
import sqlite3
from dataclasses import dataclass
from datetime import date

from lastro.datas import data_no_mes, hoje_iso, mes_atual, somar_meses
from lastro.dinheiro import brl

TIPOS = {"financiamento": "Financiamento", "consorcio": "Consórcio", "familia": "Família (pago quando posso)",
         "emprestimo": "Empréstimo", "outro": "Outra dívida"}
ICONES = {"financiamento": ("HOME_WORK_ROUNDED", "#f97316"), "consorcio": ("GROUPS_ROUNDED", "#0ea5e9"),
          "familia": ("FAMILY_RESTROOM_ROUNDED", "#ec4899"), "emprestimo": ("ACCOUNT_BALANCE_ROUNDED", "#ef4444"),
          "outro": ("RECEIPT_LONG_ROUNDED", "#64748b")}
MILHAO = 1_000_000


# ---------------------------------------------------------------- taxa (guardada em milionésimos ao mês)

def para_taxa(texto: str, anual: bool = False) -> int:
    """'0,7' -> 7000 (0,7% ao mês). Com anual=True converte a taxa anual em mensal equivalente."""
    t = (texto or "0").replace("%", "").replace(",", ".").strip() or "0"
    try:
        v = float(t) / 100
    except ValueError as ex:
        raise ValueError("Taxa inválida.") from ex
    if v < 0 or v > (5 if anual else 0.5):
        raise ValueError("Taxa fora do normal. Confira se é ao mês ou ao ano.")
    if anual:
        v = (1 + v) ** (1 / 12) - 1
    return round(v * MILHAO)


def taxa_texto(taxa: int) -> str:
    return (f"{taxa / MILHAO * 100:.2f}".rstrip("0").rstrip(".") + "% ao mês").replace(".", ",")


def _i(taxa: int) -> float:
    return taxa / MILHAO


# ---------------------------------------------------------------- dados

@dataclass
class Divida:
    id: int | None
    nome: str
    tipo: str
    saldo_inicial: int                 # saldo devedor na data_saldo
    data_saldo: str
    credor: str = ""
    sistema: str = "price"             # price | sac
    valor_original: int = 0
    data_inicio: str | None = None
    taxa: int = 0                      # milionésimos ao mês (0,7% = 7000)
    parcelas_totais: int = 0
    parcelas_pagas: int = 0            # pagas antes de entrar no app
    valor_parcela: int = 0             # consórcio / família / outra: parcela combinada
    dia: int = 10
    encargos: int = 0                  # seguros e taxas fixas da parcela (não abatem a dívida)
    entra_balanco: bool = True
    conta_id: int | None = None
    carta: int = 0                     # consórcio: valor da carta
    ja_pago: int = 0                   # consórcio: quanto já pagou antes do app
    contemplado: bool = False
    ativa: bool = True
    obs: str = ""

    @property
    def calculada(self) -> bool:
        """Parcela vem da tabela (SAC/Price) e não de um valor fixo."""
        return self.tipo in ("financiamento", "emprestimo") or (self.tipo == "outro" and self.taxa and
                                                               self.parcelas_totais and not self.valor_parcela)


_CAMPOS = ["nome", "credor", "tipo", "sistema", "valor_original", "data_inicio", "saldo_inicial", "data_saldo",
           "taxa", "parcelas_totais", "parcelas_pagas", "valor_parcela", "dia", "encargos", "entra_balanco",
           "conta_id", "carta", "ja_pago", "contemplado", "ativa", "obs"]


def _divida(r) -> Divida:
    return Divida(r["id"], r["nome"], r["tipo"], r["saldo_inicial"], r["data_saldo"], r["credor"], r["sistema"],
                  r["valor_original"], r["data_inicio"], r["taxa"], r["parcelas_totais"], r["parcelas_pagas"],
                  r["valor_parcela"], r["dia"], r["encargos"], bool(r["entra_balanco"]), r["conta_id"], r["carta"],
                  r["ja_pago"], bool(r["contemplado"]), bool(r["ativa"]), r["obs"])


def validar(d: Divida) -> None:
    if not d.nome.strip():
        raise ValueError("Dê um nome para a dívida (ex.: Financiamento da casa).")
    if d.tipo not in TIPOS:
        raise ValueError("Escolha o tipo da dívida.")
    if d.saldo_inicial < 0:
        raise ValueError("O saldo devedor não pode ser negativo.")
    if not 1 <= d.dia <= 31:
        raise ValueError("Dia do vencimento entre 1 e 31.")
    if d.tipo in ("financiamento", "emprestimo"):
        if d.parcelas_totais - d.parcelas_pagas <= 0:
            raise ValueError("Informe quantas parcelas faltam.")
    if d.tipo == "consorcio" and d.valor_parcela <= 0:
        raise ValueError("Informe o valor da parcela do consórcio.")
    if d.tipo == "familia":
        d.entra_balanco = False


def salvar(con: sqlite3.Connection, d: Divida) -> int:
    validar(d)
    if d.tipo == "consorcio" and d.parcelas_totais:
        d.saldo_inicial = max(0, d.parcelas_totais - d.parcelas_pagas) * d.valor_parcela
    vals = [getattr(d, c) for c in _CAMPOS]
    vals = [int(v) if isinstance(v, bool) else v for v in vals]
    with con:
        if d.id is None:
            d.id = con.execute(f"INSERT INTO dividas ({', '.join(_CAMPOS)}) VALUES ({', '.join('?' * len(_CAMPOS))})",
                               vals).lastrowid
        else:
            con.execute(f"UPDATE dividas SET {', '.join(c + ' = ?' for c in _CAMPOS)} WHERE id = ?", vals + [d.id])
    return d.id


def obter(con: sqlite3.Connection, divida_id: int) -> Divida:
    r = con.execute("SELECT * FROM dividas WHERE id = ?", (divida_id,)).fetchone()
    if r is None:
        raise ValueError("Dívida não encontrada.")
    return _divida(r)


def listar(con: sqlite3.Connection, incluir_encerradas: bool = False) -> list[Divida]:
    sql = "SELECT * FROM dividas" + ("" if incluir_encerradas else " WHERE ativa = 1") + " ORDER BY id"
    return [_divida(r) for r in con.execute(sql)]


def encerrar(con: sqlite3.Connection, divida_id: int, ativa: bool = False) -> None:
    with con:
        con.execute("UPDATE dividas SET ativa = ? WHERE id = ?", (int(ativa), divida_id))


def excluir(con: sqlite3.Connection, divida_id: int) -> None:
    with con:
        ids = [r[0] for r in con.execute("SELECT id FROM divida_movimentos WHERE divida_id = ?", (divida_id,))]
        for i in ids:
            con.execute("DELETE FROM lancamentos WHERE origem = 'divida' AND origem_id = ?", (i,))
        con.execute("DELETE FROM dividas WHERE id = ?", (divida_id,))


# ---------------------------------------------------------------- estado atual

def movimentos(con: sqlite3.Connection, divida_id: int) -> list[sqlite3.Row]:
    return con.execute("SELECT * FROM divida_movimentos WHERE divida_id = ? ORDER BY data, id",
                       (divida_id,)).fetchall()


def saldo(con: sqlite3.Connection, d: Divida, ate: str | None = None) -> int:
    """Saldo devedor (sem os juros que ainda vão correr)."""
    sql, args = "SELECT saldo FROM divida_movimentos WHERE divida_id = ?", [d.id]
    if ate:
        sql += " AND data <= ?"
        args.append(ate)
    r = con.execute(sql + " ORDER BY data DESC, id DESC LIMIT 1", args).fetchone()
    if r:
        return r[0]
    return d.saldo_inicial if not ate or ate >= d.data_saldo else d.saldo_inicial


def _ultima_data(con, d: Divida) -> str:
    r = con.execute("SELECT data FROM divida_movimentos WHERE divida_id = ? AND tipo IN ('pagamento', 'extra', "
                    "'correcao') ORDER BY data DESC, id DESC LIMIT 1", (d.id,)).fetchone()
    return r[0] if r else d.data_saldo


def parcelas_pagas_total(con: sqlite3.Connection, d: Divida) -> int:
    n = con.execute("SELECT count(*) FROM divida_movimentos WHERE divida_id = ? AND tipo = 'pagamento'",
                    (d.id,)).fetchone()[0]
    return d.parcelas_pagas + n


def parcelas_restantes(con: sqlite3.Connection, d: Divida) -> int:
    if not d.parcelas_totais:
        return 0
    return max(0, d.parcelas_totais - parcelas_pagas_total(con, d))


def juros_familia(con: sqlite3.Connection, d: Divida, data: str | None = None) -> int:
    """Juros simples por dia sobre o saldo, desde o último pagamento (ou do saldo inicial)."""
    h = data or hoje_iso()
    inicio = _ultima_data(con, d)
    dias = (date.fromisoformat(h) - date.fromisoformat(inicio)).days
    if dias <= 0:
        return 0
    return round(saldo(con, d) * _i(d.taxa) / 30 * dias)


@dataclass
class Parcela:
    valor: int
    juros: int
    amortizacao: int
    encargos: int


def _parcela_tabela(s: int, i: float, n: int, sistema: str, encargos: int) -> Parcela:
    if n <= 0 or s <= 0:
        return Parcela(0, 0, 0, 0)
    juros = round(s * i)
    if sistema == "sac":
        amort = round(s / n)
    elif i > 0:
        pmt = s * i / (1 - (1 + i) ** -n)
        amort = round(pmt) - juros
    else:
        amort = round(s / n)
    amort = min(s, amort) if n > 1 else s
    return Parcela(juros + amort + encargos, juros, amort, encargos)


def proxima_parcela(con: sqlite3.Connection, d: Divida, data: str | None = None) -> Parcela:
    s = saldo(con, d)
    if d.tipo == "familia":
        j = juros_familia(con, d, data)
        amort = min(s, d.valor_parcela) if d.valor_parcela else 0
        return Parcela(j + amort, j, amort, 0)
    if d.tipo == "consorcio":
        return Parcela(d.valor_parcela, 0, min(s, d.valor_parcela), 0)
    if d.calculada:
        return _parcela_tabela(s, _i(d.taxa), parcelas_restantes(con, d), d.sistema, d.encargos)
    v = d.valor_parcela or s
    j = round(s * _i(d.taxa))
    return Parcela(v, j, max(0, min(s, v - j - d.encargos)), d.encargos)


# ---------------------------------------------------------------- pagar, amortizar, corrigir, desfazer

def _categoria(con, chave: str) -> int | None:
    r = con.execute("SELECT id FROM categorias WHERE chave_sistema = ?", (chave,)).fetchone()
    return r[0] if r else None


def _lancar(con, d: Divida, mov: int, data: str, conta_id: int, juros: int, resto: int, rotulo: str) -> None:
    from lastro import lancamentos as lanc
    fora = not d.entra_balanco
    if juros:
        lanc.criar_movimento(con, "despesa", f"Juros · {d.nome}", juros, data, conta_id, "divida", mov,
                             categoria_id=_categoria(con, "juros_dividas"), fora_balanco=fora)
    if resto:
        lanc.criar_movimento(con, "despesa", f"{rotulo} · {d.nome}", resto, data, conta_id, "divida", mov,
                             fora_balanco=fora)


def pagar(con: sqlite3.Connection, divida_id: int, valor: int, data: str, conta_id: int | None,
          obs: str = "") -> int:
    """Paga uma parcela (ou, na família, o quanto puder). Divide em juros, encargos e amortização."""
    d = obter(con, divida_id)
    if valor <= 0:
        raise ValueError("O valor precisa ser maior que zero.")
    if not conta_id:
        raise ValueError("Escolha de qual conta saiu o pagamento.")
    s = saldo(con, d)
    if d.tipo == "familia":
        juros = min(valor, juros_familia(con, d, data))
        encargos = 0
    elif d.tipo == "consorcio":
        juros, encargos = 0, 0
    else:
        juros = min(valor, round(s * _i(d.taxa)))
        encargos = min(valor - juros, d.encargos)
    amort = min(s, valor - juros - encargos)
    sobra = valor - juros - encargos - amort
    juros += sobra          # pagou mais que a dívida: o que passou conta como juros/encargo
    novo = s - amort
    with con:
        mov = con.execute("INSERT INTO divida_movimentos (divida_id, tipo, data, valor, juros, amortizacao, encargos, "
                          "saldo, conta_id, obs) VALUES (?, 'pagamento', ?, ?, ?, ?, ?, ?, ?, ?)",
                          (divida_id, data, valor, juros, amort, encargos, novo, conta_id, obs.strip())).lastrowid
        rotulo = "Pagamento" if d.tipo == "familia" else f"Parcela {parcelas_pagas_total(con, d)}" + (
            f"/{d.parcelas_totais}" if d.parcelas_totais else "")
        _lancar(con, d, mov, data, conta_id, juros, amort + encargos, rotulo)
    return mov


def novo_prazo(s: int, i: float, parcela_sem_encargos: int, sistema: str, n_atual: int, amort_sac: int) -> int:
    """Quantas parcelas faltam mantendo a mesma parcela (Price) ou a mesma amortização (SAC)."""
    if s <= 0:
        return 0
    if sistema == "sac":
        return max(1, math.ceil(s / max(1, amort_sac)))
    if i <= 0:
        return max(1, math.ceil(s / max(1, parcela_sem_encargos)))
    x = 1 - s * i / parcela_sem_encargos
    if x <= 0:
        return n_atual
    return max(1, min(n_atual, math.ceil(-math.log(x) / math.log(1 + i))))


def amortizar(con: sqlite3.Connection, divida_id: int, valor: int, data: str, conta_id: int | None,
              modo: str = "prazo") -> int:
    """Amortização extra: tudo abate o saldo. modo 'prazo' (mesma parcela, termina antes) ou 'parcela'
    (mesmo prazo, parcela menor)."""
    d = obter(con, divida_id)
    if not conta_id:
        raise ValueError("Escolha de qual conta saiu o dinheiro.")
    s = saldo(con, d)
    if valor <= 0 or valor > s:
        raise ValueError(f"A amortização precisa ser entre R$ 0,01 e o saldo ({brl(s)}).")
    reduzir = 0
    if d.calculada and modo == "prazo":
        n = parcelas_restantes(con, d)
        p = _parcela_tabela(s, _i(d.taxa), n, d.sistema, 0)
        reduzir = n - novo_prazo(s - valor, _i(d.taxa), p.valor, d.sistema, n, p.amortizacao)
    elif d.tipo == "consorcio":
        reduzir = valor // max(1, d.valor_parcela)
    with con:
        mov = con.execute("INSERT INTO divida_movimentos (divida_id, tipo, data, valor, amortizacao, saldo, conta_id, "
                          "obs) VALUES (?, 'extra', ?, ?, ?, ?, ?, ?)",
                          (divida_id, data, valor, valor, s - valor, conta_id, f"prazo:{reduzir}")).lastrowid
        if reduzir:
            con.execute("UPDATE dividas SET parcelas_totais = parcelas_totais - ? WHERE id = ?", (reduzir, divida_id))
        _lancar(con, d, mov, data, conta_id, 0, valor, "Amortização extra")
    return mov


def corrigir_saldo(con: sqlite3.Connection, divida_id: int, novo_saldo: int, data: str,
                   restantes: int | None = None) -> int:
    """O extrato do banco mostra outro saldo: passa a valer o do banco (sem mexer nas contas)."""
    d = obter(con, divida_id)
    if novo_saldo < 0:
        raise ValueError("O saldo não pode ser negativo.")
    antes_pagas = d.parcelas_pagas
    with con:
        mov = con.execute("INSERT INTO divida_movimentos (divida_id, tipo, data, valor, saldo, obs) "
                          "VALUES (?, 'correcao', ?, 0, ?, ?)",
                          (divida_id, data, novo_saldo, f"pagas:{antes_pagas}")).lastrowid
        if restantes is not None and d.parcelas_totais:
            feitas = parcelas_pagas_total(con, d) - d.parcelas_pagas
            con.execute("UPDATE dividas SET parcelas_pagas = ? WHERE id = ?",
                        (max(0, d.parcelas_totais - restantes - feitas), divida_id))
    return mov


def desfazer_ultimo(con: sqlite3.Connection, divida_id: int) -> None:
    r = con.execute("SELECT * FROM divida_movimentos WHERE divida_id = ? ORDER BY id DESC LIMIT 1",
                    (divida_id,)).fetchone()
    if r is None:
        raise ValueError("Não há nada para desfazer.")
    with con:
        con.execute("DELETE FROM lancamentos WHERE origem = 'divida' AND origem_id = ?", (r["id"],))
        obs = r["obs"] or ""
        if r["tipo"] == "extra" and obs.startswith("prazo:"):
            con.execute("UPDATE dividas SET parcelas_totais = parcelas_totais + ? WHERE id = ?",
                        (int(obs[6:] or 0), divida_id))
        if r["tipo"] == "correcao" and obs.startswith("pagas:"):
            con.execute("UPDATE dividas SET parcelas_pagas = ? WHERE id = ?", (int(obs[6:] or 0), divida_id))
        con.execute("DELETE FROM divida_movimentos WHERE id = ?", (r["id"],))


# ---------------------------------------------------------------- projeção e simulador

def primeiro_vencimento(d: Divida) -> str:
    """Mês da primeira parcela depois do saldo informado (cadastrou dia 16 com vencimento dia 10: só no mês seguinte)."""
    mes = d.data_saldo[:7]
    return mes if data_no_mes(mes, d.dia) > d.data_saldo else somar_meses(mes, 1)


@dataclass
class LinhaProjecao:
    mes: str
    parcela: int
    juros: int
    amortizacao: int
    saldo: int


def projecao(con: sqlite3.Connection, d: Divida, limite: int = 600, extra: int = 0,
             modo: str = "prazo") -> list[LinhaProjecao]:
    """Mês a mês até quitar (financiamento/empréstimo pela tabela; consórcio e família pela parcela fixa).
    `extra` simula uma amortização extra agora."""
    s = saldo(con, d) - extra
    hoje_mes = mes_atual()
    pago_este_mes = con.execute("SELECT 1 FROM divida_movimentos WHERE divida_id = ? AND tipo = 'pagamento' AND "
                                "substr(data, 1, 7) = ?", (d.id, hoje_mes)).fetchone()
    mes = max(somar_meses(hoje_mes, 1) if pago_este_mes else hoje_mes, primeiro_vencimento(d))
    i = _i(d.taxa)
    saida: list[LinhaProjecao] = []
    n = parcelas_restantes(con, d)
    if d.calculada:
        if extra and modo == "prazo":
            p0 = _parcela_tabela(s + extra, i, n, d.sistema, 0)
            n = novo_prazo(s, i, p0.valor, d.sistema, n, p0.amortizacao)
        while s > 0 and n > 0 and len(saida) < limite:
            p = _parcela_tabela(s, i, n, d.sistema, d.encargos)
            s -= p.amortizacao
            n -= 1
            saida.append(LinhaProjecao(mes, p.valor, p.juros, p.amortizacao, s))
            mes = somar_meses(mes, 1)
        return saida
    parcela = d.valor_parcela
    if parcela <= 0:
        return []
    while s > 0 and len(saida) < limite:
        j = 0 if d.tipo == "consorcio" else round(s * i)
        if d.tipo != "consorcio" and parcela <= j:
            break                                   # a parcela não cobre nem os juros: nunca quita
        amort = min(s, parcela - j)
        s -= amort
        saida.append(LinhaProjecao(mes, amort + j, j, amort, s))
        mes = somar_meses(mes, 1)
    return saida


def quitacao(con: sqlite3.Connection, d: Divida) -> tuple[str | None, int]:
    """(mês previsto da última parcela, juros que ainda vai pagar)."""
    p = projecao(con, d)
    if not p:
        return None, 0
    return p[-1].mes, sum(x.juros for x in p)


@dataclass
class Simulacao:
    quitacao_antes: str | None
    quitacao_depois: str | None
    juros_antes: int
    juros_depois: int
    parcela_antes: int
    parcela_depois: int

    @property
    def economia(self) -> int:
        return self.juros_antes - self.juros_depois


def simular_extra(con: sqlite3.Connection, d: Divida, extra: int, modo: str = "prazo") -> Simulacao:
    antes = projecao(con, d)
    depois = projecao(con, d, extra=extra, modo=modo)
    return Simulacao(antes[-1].mes if antes else None, depois[-1].mes if depois else None,
                     sum(x.juros for x in antes), sum(x.juros for x in depois),
                     antes[0].parcela if antes else 0, depois[0].parcela if depois else 0)


# ---------------------------------------------------------------- números para telas, painel e patrimônio

def total_devido(con: sqlite3.Connection) -> int:
    return sum(saldo(con, d) for d in listar(con))


def _soma_mov(con, campo: str, mes: str, so_balanco: bool = False) -> int:
    sql = (f"SELECT COALESCE(sum(m.{campo}), 0) FROM divida_movimentos m JOIN dividas d ON d.id = m.divida_id "
           "WHERE m.tipo IN ('pagamento', 'extra') AND substr(m.data, 1, 7) = ?")
    if so_balanco:
        sql += " AND d.entra_balanco = 1"
    return con.execute(sql, (mes,)).fetchone()[0]


def pago_no_mes(con: sqlite3.Connection, mes: str) -> int:
    return _soma_mov(con, "valor", mes)


def juros_pagos(con: sqlite3.Connection, mes: str) -> int:
    return _soma_mov(con, "juros", mes)


def comprometimento(con: sqlite3.Connection, mes: str) -> int:
    """Quanto das parcelas do mês (pagas ou previstas) sai da renda, para a saúde financeira."""
    total = 0
    for d in listar(con):
        if d.tipo == "familia":
            continue
        pago = con.execute("SELECT COALESCE(sum(valor), 0) FROM divida_movimentos WHERE divida_id = ? AND "
                           "tipo = 'pagamento' AND substr(data, 1, 7) = ?", (d.id, mes)).fetchone()[0]
        total += pago or proxima_parcela(con, d).valor
    return total


def proxima_quitacao(con: sqlite3.Connection) -> tuple[Divida, str] | None:
    melhor = None
    for d in listar(con):
        q, _ = quitacao(con, d)
        if q and (melhor is None or q < melhor[1]):
            melhor = (d, q)
    return melhor


def aviso_familia(con: sqlite3.Connection, d: Divida, hoje: str | None = None) -> str:
    """Família sem pagamento há mais de um mês: mostra os juros que já correram."""
    if d.tipo != "familia":
        return ""
    ult = _ultima_data(con, d)
    dias = (date.fromisoformat(hoje or hoje_iso()) - date.fromisoformat(ult)).days
    if dias <= 31:
        return ""
    return f"Sem pagamento há {dias} dias: {brl(juros_familia(con, d, hoje))} de juros já correram."


def itens_previstos(con: sqlite3.Connection, mes: str) -> list:
    """Parcelas do mês que ainda não foram pagas, como lançamentos provisionados (entram no planejado)."""
    from lastro import lancamentos as lanc
    atual = mes_atual()
    if mes < atual:
        return []
    distancia = (int(mes[:4]) * 12 + int(mes[5:7])) - (int(atual[:4]) * 12 + int(atual[5:7]))
    saida = []
    for d in listar(con):
        if d.tipo == "familia" and not d.valor_parcela:
            continue
        pago = con.execute("SELECT 1 FROM divida_movimentos WHERE divida_id = ? AND tipo = 'pagamento' AND "
                           "substr(data, 1, 7) = ?", (d.id, mes)).fetchone()
        if pago:
            continue
        linha = next((x for x in projecao(con, d, limite=distancia + 2) if x.mes == mes), None)
        if linha is None or linha.parcela <= 0:
            continue
        saida.append(lanc.Item(None, "despesa", f"Parcela · {d.nome}", linha.parcela, data_no_mes(mes, d.dia),
                               False, d.conta_id, fora_balanco=not d.entra_balanco,
                               origem="divida_prevista", origem_id=d.id))
    return saida
