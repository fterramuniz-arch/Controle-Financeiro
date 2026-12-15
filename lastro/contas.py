"""Regras do módulo Contas."""

import sqlite3
from dataclasses import dataclass

TIPOS = {
    "corrente": "Conta corrente",
    "poupanca": "Poupança",
    "digital": "Digital / caixinha",
    "dinheiro": "Dinheiro vivo",
}


@dataclass
class Conta:
    id: int | None
    nome: str
    tipo: str
    banco: str
    cor: str
    saldo_inicial: int
    data_saldo_inicial: str
    no_disponivel: bool = True
    ativa: bool = True


def _de_linha(r: sqlite3.Row) -> Conta:
    return Conta(r["id"], r["nome"], r["tipo"], r["banco"], r["cor"], r["saldo_inicial"],
                 r["data_saldo_inicial"], bool(r["no_disponivel"]), bool(r["ativa"]))


def validar(c: Conta) -> None:
    if not c.nome.strip():
        raise ValueError("Dê um nome para a conta.")
    if c.tipo not in TIPOS:
        raise ValueError("Escolha o tipo da conta.")
    if not c.data_saldo_inicial:
        raise ValueError("Informe a data do saldo inicial.")


def salvar(con: sqlite3.Connection, c: Conta) -> int:
    validar(c)
    campos = (c.nome.strip(), c.tipo, c.banco.strip(), c.cor, c.saldo_inicial,
              c.data_saldo_inicial, int(c.no_disponivel))
    with con:
        if c.id is None:
            cur = con.execute(
                "INSERT INTO contas (nome, tipo, banco, cor, saldo_inicial, data_saldo_inicial, no_disponivel) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)", campos)
            return cur.lastrowid
        con.execute(
            "UPDATE contas SET nome=?, tipo=?, banco=?, cor=?, saldo_inicial=?, data_saldo_inicial=?, "
            "no_disponivel=? WHERE id=?", campos + (c.id,))
        return c.id


def listar(con: sqlite3.Connection, incluir_inativas: bool = False) -> list[Conta]:
    sql = "SELECT * FROM contas" + ("" if incluir_inativas else " WHERE ativa = 1") + " ORDER BY ativa DESC, nome"
    return [_de_linha(r) for r in con.execute(sql)]


def obter(con: sqlite3.Connection, conta_id: int) -> Conta:
    r = con.execute("SELECT * FROM contas WHERE id = ?", (conta_id,)).fetchone()
    if r is None:
        raise KeyError(conta_id)
    return _de_linha(r)


def saldo(con: sqlite3.Connection, conta_id: int, ate: str | None = None) -> int:
    """Saldo em centavos: saldo inicial + lançamentos efetivados + transferências.

    Conta o que aconteceu a partir do dia do saldo inicial (o saldo inicial é o do início daquele dia).
    """
    c = obter(con, conta_id)
    ate = ate or "9999-12-31"
    mov = con.execute(
        "SELECT coalesce(sum(CASE tipo WHEN 'receita' THEN valor ELSE -valor END), 0) FROM lancamentos "
        "WHERE conta_id = ? AND efetivado = 1 AND ignorado = 0 AND data >= ? AND data <= ?",
        (conta_id, c.data_saldo_inicial, ate)).fetchone()[0]
    entra = con.execute("SELECT coalesce(sum(valor), 0) FROM transferencias WHERE para_conta_id = ? "
                        "AND data >= ? AND data <= ?", (conta_id, c.data_saldo_inicial, ate)).fetchone()[0]
    sai = con.execute("SELECT coalesce(sum(valor), 0) FROM transferencias WHERE de_conta_id = ? "
                      "AND data >= ? AND data <= ?", (conta_id, c.data_saldo_inicial, ate)).fetchone()[0]
    return c.saldo_inicial + mov + entra - sai


def previsto_fim_mes(con: sqlite3.Connection, conta_id: int) -> int:
    """Saldo de hoje + o que ainda está provisionado para esta conta até o fim do mês (inclui atrasados)."""
    from lastro import lancamentos as lanc
    from lastro.datas import mes_atual
    mes = mes_atual()
    pendentes = [i for i in lanc.itens_do_mes(con, mes) + lanc.atrasados_anteriores(con, mes)
                 if not i.efetivado and i.conta_id == conta_id]
    return saldo(con, conta_id) + sum(i.sinal for i in pendentes)


def desativar(con: sqlite3.Connection, conta_id: int) -> None:
    if saldo(con, conta_id) != 0:
        raise ValueError("Essa conta ainda tem saldo. Transfira o saldo para outra conta antes de desativar.")
    with con:
        con.execute("UPDATE contas SET ativa = 0 WHERE id = ?", (conta_id,))


def reativar(con: sqlite3.Connection, conta_id: int) -> None:
    with con:
        con.execute("UPDATE contas SET ativa = 1 WHERE id = ?", (conta_id,))


def resumo(con: sqlite3.Connection) -> dict:
    """Totais dos cards do topo da tela Contas."""
    from lastro import lancamentos as lanc
    from lastro.datas import mes_atual
    disponivel = fora = 0
    for c in listar(con):
        s = saldo(con, c.id)
        if c.no_disponivel:
            disponivel += s
        else:
            fora += s
    mes = mes_atual()
    ids_fora = {c.id for c in listar(con) if not c.no_disponivel}
    pendentes = [i for i in lanc.itens_do_mes(con, mes) + lanc.atrasados_anteriores(con, mes)
                 if not i.efetivado and i.conta_id not in ids_fora]
    return {"disponivel": disponivel, "fora": fora, "total": disponivel + fora,
            "previsto_fim_mes": disponivel + sum(i.sinal for i in pendentes)}


# ---------------------------------------------------------------- transferências

@dataclass
class Transferencia:
    id: int | None
    de_conta_id: int
    para_conta_id: int
    valor: int
    data: str
    obs: str = ""


def transferir(con: sqlite3.Connection, t: Transferencia) -> int:
    """Transferência entre contas suas. Não entra no balanço do mês."""
    if t.de_conta_id == t.para_conta_id:
        raise ValueError("Escolha duas contas diferentes.")
    if t.valor <= 0:
        raise ValueError("O valor precisa ser maior que zero.")
    with con:
        if t.id is None:
            cur = con.execute("INSERT INTO transferencias (de_conta_id, para_conta_id, valor, data, obs) "
                              "VALUES (?, ?, ?, ?, ?)", (t.de_conta_id, t.para_conta_id, t.valor, t.data, t.obs))
            return cur.lastrowid
        con.execute("UPDATE transferencias SET de_conta_id=?, para_conta_id=?, valor=?, data=?, obs=? WHERE id=?",
                    (t.de_conta_id, t.para_conta_id, t.valor, t.data, t.obs, t.id))
        return t.id


def excluir_transferencia(con: sqlite3.Connection, transf_id: int) -> None:
    with con:
        con.execute("DELETE FROM transferencias WHERE id = ?", (transf_id,))


def transferencias_do_mes(con: sqlite3.Connection, mes: str) -> list[Transferencia]:
    return [Transferencia(r["id"], r["de_conta_id"], r["para_conta_id"], r["valor"], r["data"], r["obs"])
            for r in con.execute("SELECT * FROM transferencias WHERE substr(data, 1, 7) = ? ORDER BY data, id",
                                 (mes,))]


def deixa_negativa(con: sqlite3.Connection, conta_id: int, valor: int) -> bool:
    return saldo(con, conta_id) - valor < 0


# ---------------------------------------------------------------- conferência com o banco

def conferir(con: sqlite3.Connection, conta_id: int, saldo_banco: int, data: str, como: str = "ajuste") -> int:
    """Compara com o saldo do banco e registra a diferença.

    como: "ajuste" (padrão, fica fora do balanço do mês), "despesa" ou "receita" esquecida (entra no balanço).
    Devolve a diferença (banco − Lastro).
    """
    from lastro import lancamentos as lanc
    dif = saldo_banco - saldo(con, conta_id, ate=data)
    lanc_id = None
    if dif != 0:
        cat_id = None
        if como == "ajuste":
            r = con.execute("SELECT id FROM categorias WHERE chave_sistema = 'ajuste_saldo'").fetchone()
            cat_id = r[0] if r else None
        item = lanc.Item(None, "receita" if dif > 0 else "despesa",
                         "Ajuste de saldo" if como == "ajuste" else ("Receita esquecida" if dif > 0
                                                                     else "Despesa esquecida"),
                         abs(dif), data, True, conta_id, cat_id, "Conferência com o banco",
                         fora_balanco=(como == "ajuste"))
        lanc_id = lanc.salvar(con, item)
    with con:
        con.execute("INSERT INTO conferencias (conta_id, data, saldo_banco, diferenca, lancamento_id) "
                    "VALUES (?, ?, ?, ?, ?)", (conta_id, data, saldo_banco, dif, lanc_id))
    return dif


def ultima_conferencia(con: sqlite3.Connection, conta_id: int) -> str | None:
    r = con.execute("SELECT max(data) FROM conferencias WHERE conta_id = ?", (conta_id,)).fetchone()
    return r[0]


@dataclass
class LinhaExtrato:
    data: str
    descricao: str
    valor: int
    saldo: int
    tipo: str  # lancamento, transferencia, inicial
    ref_id: int | None = None


def extrato(con: sqlite3.Connection, conta_id: int, mes: str | None = None) -> list[LinhaExtrato]:
    """Extrato da conta com o saldo linha a linha, igual ao do banco (mais recente em cima)."""
    c = obter(con, conta_id)
    nomes = {x.id: x.nome for x in listar(con, incluir_inativas=True)}
    mov = []
    # no mesmo dia, a ordem é a de registro (um ajuste de conferência fica depois do que já existia)
    for r in con.execute("SELECT id, data, descricao, tipo, valor, alterado_em FROM lancamentos WHERE conta_id = ? "
                         "AND efetivado = 1 AND ignorado = 0 AND data >= ?", (conta_id, c.data_saldo_inicial)):
        mov.append((r["data"], r["alterado_em"], r["id"], r["descricao"],
                    r["valor"] if r["tipo"] == "receita" else -r["valor"], "lancamento"))
    for r in con.execute("SELECT * FROM transferencias WHERE (de_conta_id = ? OR para_conta_id = ?) AND data >= ?",
                         (conta_id, conta_id, c.data_saldo_inicial)):
        if r["para_conta_id"] == conta_id:
            mov.append((r["data"], r["criado_em"], r["id"], f"Transferência de {nomes.get(r['de_conta_id'], '?')}",
                        r["valor"], "transferencia"))
        else:
            mov.append((r["data"], r["criado_em"], r["id"], f"Transferência para {nomes.get(r['para_conta_id'], '?')}",
                        -r["valor"], "transferencia"))
    mov.sort()
    linhas = [LinhaExtrato(c.data_saldo_inicial, "Saldo inicial", c.saldo_inicial, c.saldo_inicial, "inicial")]
    acumulado = c.saldo_inicial
    for data, _, ref, desc, valor, tipo in mov:
        acumulado += valor
        linhas.append(LinhaExtrato(data, desc, valor, acumulado, tipo, ref))
    if mes:
        linhas = [l for l in linhas if l.data[:7] == mes]
    return list(reversed(linhas))
