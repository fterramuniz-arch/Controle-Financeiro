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


def saldo(con: sqlite3.Connection, conta_id: int) -> int:
    """Saldo de hoje, em centavos.

    Por enquanto é o saldo inicial. Quando o módulo Lançamentos chegar,
    somará os lançamentos efetivados e as transferências.
    """
    return obter(con, conta_id).saldo_inicial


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
    disponivel = fora = 0
    for c in listar(con):
        s = saldo(con, c.id)
        if c.no_disponivel:
            disponivel += s
        else:
            fora += s
    return {"disponivel": disponivel, "fora": fora, "total": disponivel + fora,
            # previsto no fim do mês = hoje + provisionados (chega com Lançamentos)
            "previsto_fim_mes": disponivel}
