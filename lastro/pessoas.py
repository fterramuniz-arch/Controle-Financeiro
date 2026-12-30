"""Pessoas: quem usa seus cartões ou pega dinheiro emprestado sem juros.

O extrato da pessoa funciona como a lista que o Felipe mandava no WhatsApp:
saldo anterior + itens do mês (agrupados por fatura) − pagamentos = saldo.
Pagamentos abatem o saldo, sem precisar ligar a uma compra.
Saldo positivo = a pessoa deve ao Felipe. Negativo = o Felipe deve a ela (pagou a mais).
"""

import sqlite3
from dataclasses import dataclass

from lastro.datas import br, data_no_mes, hoje_iso, mes_atual, mes_de, mes_extenso, somar_meses
from lastro.dinheiro import brl


@dataclass
class Pessoa:
    id: int | None
    nome: str
    apelido: str = ""
    telefone: str = ""
    saldo_inicial: int = 0
    data_saldo_inicial: str | None = None
    obs: str = ""
    ativa: bool = True


def _pessoa(r) -> Pessoa:
    return Pessoa(r["id"], r["nome"], r["apelido"], r["telefone"], r["saldo_inicial"], r["data_saldo_inicial"],
                  r["obs"], bool(r["ativa"]))


def salvar(con: sqlite3.Connection, p: Pessoa) -> int:
    if not p.nome.strip():
        raise ValueError("Escreva o nome da pessoa.")
    outra = con.execute("SELECT id FROM pessoas WHERE nome = ? COLLATE NOCASE AND id IS NOT ?",
                        (p.nome.strip(), p.id)).fetchone()
    if outra:
        raise ValueError(f"Já existe uma pessoa chamada \"{p.nome.strip()}\".")
    if p.saldo_inicial and not p.data_saldo_inicial:
        p.data_saldo_inicial = hoje_iso()
    campos = (p.nome.strip(), p.apelido.strip(), p.telefone.strip(), p.saldo_inicial, p.data_saldo_inicial,
              p.obs.strip(), int(p.ativa))
    with con:
        if p.id is None:
            p.id = con.execute("INSERT INTO pessoas (nome, apelido, telefone, saldo_inicial, data_saldo_inicial, obs, "
                               "ativa) VALUES (?, ?, ?, ?, ?, ?, ?)", campos).lastrowid
        else:
            con.execute("UPDATE pessoas SET nome=?, apelido=?, telefone=?, saldo_inicial=?, data_saldo_inicial=?, "
                        "obs=?, ativa=? WHERE id=?", campos + (p.id,))
    return p.id


def id_por_nome(con: sqlite3.Connection, nome: str) -> int | None:
    r = con.execute("SELECT id FROM pessoas WHERE nome = ? COLLATE NOCASE", (nome.strip(),)).fetchone()
    return r[0] if r else None


def criar_rapido(con: sqlite3.Connection, nome: str, telefone: str = "") -> int:
    """Pessoa nova criada na hora, de dentro de uma compra ou de um empréstimo."""
    return id_por_nome(con, nome) or salvar(con, Pessoa(None, nome, telefone=telefone))


def listar(con: sqlite3.Connection, incluir_inativas: bool = False) -> list[Pessoa]:
    sql = "SELECT * FROM pessoas" + ("" if incluir_inativas else " WHERE ativa = 1") + " ORDER BY nome"
    return [_pessoa(r) for r in con.execute(sql)]


def obter(con: sqlite3.Connection, pessoa_id: int) -> Pessoa:
    r = con.execute("SELECT * FROM pessoas WHERE id = ?", (pessoa_id,)).fetchone()
    if r is None:
        raise ValueError("Pessoa não encontrada.")
    return _pessoa(r)


def nomes(con: sqlite3.Connection) -> dict[int, str]:
    return {p.id: (p.apelido or p.nome) for p in listar(con, incluir_inativas=True)}


# ---------------------------------------------------------------- movimentos

def receber(con: sqlite3.Connection, pessoa_id: int, valor: int, data: str, conta_id: int, obs: str = "") -> int:
    """A pessoa pagou na sua conta (Pix, dinheiro). Entra na conta, não entra no balanço."""
    from lastro import lancamentos as lanc
    if valor <= 0:
        raise ValueError("O valor precisa ser maior que zero.")
    if not conta_id:
        raise ValueError("Escolha em qual conta o dinheiro entrou.")
    p = obter(con, pessoa_id)
    with con:
        mid = con.execute("INSERT INTO pessoa_movimentos (pessoa_id, tipo, data, valor, conta_id, obs) "
                          "VALUES (?, 'pagamento', ?, ?, ?, ?)", (pessoa_id, data, valor, conta_id, obs)).lastrowid
        lanc.criar_movimento(con, "receita", f"Pagamento de {p.apelido or p.nome}", valor, data, conta_id,
                             "pessoa", mid)
    return mid


def emprestar(con: sqlite3.Connection, pessoa_id: int, valor: int, data: str, conta_id: int, obs: str = "") -> int:
    """Empréstimo sem juros: sai da sua conta, não é despesa, vira a receber da pessoa."""
    from lastro import lancamentos as lanc
    if valor <= 0:
        raise ValueError("O valor precisa ser maior que zero.")
    if not conta_id:
        raise ValueError("Escolha de qual conta o dinheiro saiu.")
    p = obter(con, pessoa_id)
    with con:
        mid = con.execute("INSERT INTO pessoa_movimentos (pessoa_id, tipo, data, valor, conta_id, obs) "
                          "VALUES (?, 'emprestimo', ?, ?, ?, ?)", (pessoa_id, data, valor, conta_id, obs)).lastrowid
        lanc.criar_movimento(con, "despesa", f"Emprestado para {p.apelido or p.nome}", valor, data, conta_id,
                             "pessoa", mid)
    return mid


def perdoar(con: sqlite3.Connection, pessoa_id: int, valor: int, data: str, obs: str = "") -> int:
    """'Deixa pra lá': abate o saldo da pessoa e vira despesa sua na categoria Ajuda à família."""
    from lastro import lancamentos as lanc
    if valor <= 0:
        raise ValueError("O valor precisa ser maior que zero.")
    p = obter(con, pessoa_id)
    cat = con.execute("SELECT id FROM categorias WHERE chave_sistema = 'ajuda_familia'").fetchone()
    with con:
        mid = con.execute("INSERT INTO pessoa_movimentos (pessoa_id, tipo, data, valor, obs) "
                          "VALUES (?, 'perdao', ?, ?, ?)", (pessoa_id, data, valor, obs)).lastrowid
        con.execute("INSERT INTO lancamentos (tipo, descricao, valor, data, efetivado, categoria_id, origem, origem_id) "
                    "VALUES ('despesa', ?, ?, ?, 1, ?, 'pessoa', ?)",
                    (f"Ajuda: {p.apelido or p.nome}", valor, data, cat[0] if cat else None, mid))
    return mid


def desfazer_movimento(con: sqlite3.Connection, movimento_id: int) -> None:
    with con:
        con.execute("DELETE FROM lancamentos WHERE origem = 'pessoa' AND origem_id = ?", (movimento_id,))
        con.execute("DELETE FROM pessoa_movimentos WHERE id = ?", (movimento_id,))


# ---------------------------------------------------------------- extrato

@dataclass
class LinhaExtrato:
    data: str
    descricao: str
    valor: int            # + aumenta o que a pessoa deve, − abate
    grupo: str            # "Fatura Itaú · vence 10/01", "Empréstimos", "Pagamentos"
    rotulo: str = ""      # 3/10, Fixo
    tipo: str = "compra"  # compra, emprestimo, pagamento, perdao, pagamento_cartao
    ref_id: int | None = None


def _linhas(con, pessoa_id: int, mes_ini: str, mes_fim: str) -> list[LinhaExtrato]:
    from lastro import cartoes as ct
    cartoes = {c.id: c for c in ct.listar_cartoes(con, incluir_inativos=True)}
    saida: list[LinhaExtrato] = []
    compras = [c for c in ct.listar_compras(con) if any(p == pessoa_id for p, _ in c.donos)]
    for p in ct.parcelas(con, mes_ini, mes_fim, compras=compras):
        if p.pessoa_id != pessoa_id or not (mes_ini <= p.mes_pessoa <= mes_fim):
            continue
        c = cartoes[p.cartao_id]
        venc = ct.data_vencimento(c, p.mes_pessoa)
        saida.append(LinhaExtrato(venc, p.descricao, p.valor, f"Fatura {c.nome} · vence {br(venc)[:5]}",
                                  p.rotulo, "compra", p.compra_id))
    ini, fim = f"{mes_ini}-01", data_no_mes(mes_fim, 31)
    for r in con.execute("SELECT * FROM pessoa_movimentos WHERE pessoa_id = ? AND data BETWEEN ? AND ?",
                         (pessoa_id, ini, fim)):
        if r["tipo"] == "emprestimo":
            saida.append(LinhaExtrato(r["data"], r["obs"] or "Dinheiro emprestado", r["valor"], "Empréstimos",
                                      "", "emprestimo", r["id"]))
        else:
            nome = {"pagamento": "Pagamento", "perdao": "Deixei pra lá"}.get(r["tipo"], r["tipo"])
            saida.append(LinhaExtrato(r["data"], nome + (f" · {r['obs']}" if r["obs"] else ""), -r["valor"],
                                      "Pagamentos", "", r["tipo"], r["id"]))
    for r in con.execute("SELECT * FROM fatura_pagamentos WHERE pessoa_id = ? AND data BETWEEN ? AND ?",
                         (pessoa_id, ini, fim)):
        nome = cartoes[r["cartao_id"]].nome if r["cartao_id"] in cartoes else "cartão"
        saida.append(LinhaExtrato(r["data"], f"Pagou direto no {nome}", -r["valor"], "Pagamentos", "",
                                  "pagamento_cartao", r["id"]))
    saida.sort(key=lambda l: (l.tipo in ("pagamento", "perdao", "pagamento_cartao"), l.data, l.grupo))
    return saida


def saldo(con: sqlite3.Connection, pessoa_id: int, ate_mes: str | None = None) -> int:
    """O que a pessoa deve até o fim do mês informado (padrão: este mês)."""
    p = obter(con, pessoa_id)
    ate = ate_mes or mes_atual()
    inicio = mes_de(p.data_saldo_inicial) if p.data_saldo_inicial else "0000-01"
    return p.saldo_inicial + sum(l.valor for l in _linhas(con, pessoa_id, inicio, ate))


@dataclass
class Extrato:
    pessoa: Pessoa
    mes: str
    saldo_anterior: int
    linhas: list[LinhaExtrato]

    @property
    def do_mes(self) -> int:
        return sum(l.valor for l in self.linhas if l.valor > 0)

    @property
    def pagamentos(self) -> int:
        return -sum(l.valor for l in self.linhas if l.valor < 0)

    @property
    def saldo(self) -> int:
        return self.saldo_anterior + sum(l.valor for l in self.linhas)


def extrato(con: sqlite3.Connection, pessoa_id: int, mes: str) -> Extrato:
    p = obter(con, pessoa_id)
    return Extrato(p, mes, saldo(con, pessoa_id, somar_meses(mes, -1)), _linhas(con, pessoa_id, mes, mes))


def a_vencer(con: sqlite3.Connection, pessoa_id: int, a_partir: str | None = None) -> int:
    """Parcelas da pessoa que ainda vão vencer depois do mês informado."""
    return sum(v for _, v in a_vencer_por_mes(con, pessoa_id, a_partir or mes_atual()))


def a_vencer_por_mes(con: sqlite3.Connection, pessoa_id: int, depois_de: str) -> list[tuple[str, int]]:
    """(mês, total das parcelas) de cada mês depois do informado; assinaturas não entram."""
    mes = somar_meses(depois_de, 1)
    tot: dict[str, int] = {}
    for l in _linhas(con, pessoa_id, mes, somar_meses(mes, 120)):
        if l.tipo == "compra" and l.rotulo != "Fixo":
            tot[mes_de(l.data)] = tot.get(mes_de(l.data), 0) + l.valor
    return sorted((m, v) for m, v in tot.items() if v)


def projecao(con: sqlite3.Connection, pessoa_id: int, meses: int = 6) -> list[tuple[str, int, int]]:
    """Próximos meses: (mês, itens do mês, saldo acumulado se ela não pagar nada)."""
    atual = mes_atual()
    acumulado = saldo(con, pessoa_id, atual)
    saida = []
    for n in range(1, meses + 1):
        mes = somar_meses(atual, n)
        itens = sum(l.valor for l in _linhas(con, pessoa_id, mes, mes) if l.tipo in ("compra", "emprestimo"))
        acumulado += itens
        saida.append((mes, itens, acumulado))
    return saida


def resumo(con: sqlite3.Connection) -> list[tuple[Pessoa, int, int]]:
    """(pessoa, deve hoje, a vencer), quem deve mais primeiro."""
    lista = [(p, saldo(con, p.id), a_vencer(con, p.id)) for p in listar(con)]
    return sorted(lista, key=lambda x: -x[1])


def texto_whatsapp(con: sqlite3.Connection, pessoa_id: int, mes: str) -> str:
    """Texto do extrato do mês para copiar e colar no WhatsApp."""
    e = extrato(con, pessoa_id, mes)
    nome = e.pessoa.apelido or e.pessoa.nome
    partes = [f"*{nome} · {mes_extenso(mes)}*", ""]
    if e.saldo_anterior:
        partes.append(f"Saldo anterior: {brl(e.saldo_anterior)}")
    grupo = None
    for l in e.linhas:
        if l.valor < 0:
            continue
        if l.grupo != grupo:
            grupo = l.grupo
            partes += ["", f"_{grupo}_"]
        rot = f" ({l.rotulo})" if l.rotulo else ""
        partes.append(f"• {l.descricao}{rot}: {brl(l.valor)}")
    pags = [l for l in e.linhas if l.valor < 0]
    if pags:
        partes += ["", "_Pagamentos_"]
        partes += [f"• {br(l.data)[:5]} {l.descricao}: {brl(-l.valor)}" for l in pags]
    partes += ["", f"*Saldo: {brl(e.saldo)}*"]
    return "\n".join(partes)
