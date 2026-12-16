"""Regras do módulo Lançamentos: despesas, receitas, repetições, parcelados e efetivação.

Conceitos:
- Provisionado: o que você espera pagar ou receber. Efetivado: o que já aconteceu.
- Repetição ("todo mês") é uma REGRA. Os meses futuros não viram linhas no banco:
  aparecem como itens virtuais até você efetivar ou mudar aquele mês.
- Pagamento parcial divide o lançamento: a parte paga vira efetivada e o resto
  continua provisionado.
"""

import sqlite3
import uuid
from dataclasses import dataclass, replace

from lastro.datas import data_no_mes, hoje_iso, mes_de, somar_meses, ultimo_dia

TIPOS = {"despesa": "Despesa", "receita": "Receita"}


@dataclass
class Item:
    """Um lançamento do mês, gravado no banco ou virtual (vindo de uma regra)."""
    id: int | None
    tipo: str
    descricao: str
    valor: int
    data: str
    efetivado: bool = False
    conta_id: int | None = None
    categoria_id: int | None = None
    obs: str = ""
    fora_balanco: bool = False
    regra_id: int | None = None
    regra_mes: str | None = None
    grupo: str | None = None
    parcela: int | None = None
    parcelas: int | None = None
    ignorado: bool = False
    origem: str | None = None      # 'fatura' ou 'pessoa' quando o lançamento nasceu em outro módulo
    origem_id: int | None = None

    @property
    def virtual(self) -> bool:
        return self.id is None and self.regra_id is not None

    @property
    def atrasado(self) -> bool:
        return not self.efetivado and self.data < hoje_iso()

    @property
    def situacao(self) -> str:
        if self.efetivado:
            return "efetivado"
        return "atrasado" if self.atrasado else "provisionado"

    @property
    def sinal(self) -> int:
        return self.valor if self.tipo == "receita" else -self.valor


@dataclass
class Regra:
    id: int | None
    tipo: str
    descricao: str
    valor: int
    dia: int
    categoria_id: int | None
    conta_id: int | None
    mes_inicio: str
    mes_fim: str | None = None
    estimar: bool = False
    obs: str = ""


# ---------------------------------------------------------------- leitura

def _item(r: sqlite3.Row) -> Item:
    return Item(r["id"], r["tipo"], r["descricao"], r["valor"], r["data"], bool(r["efetivado"]),
                r["conta_id"], r["categoria_id"], r["obs"], bool(r["fora_balanco"]), r["regra_id"],
                r["regra_mes"], r["grupo"], r["parcela"], r["parcelas"], bool(r["ignorado"]),
                r["origem"] if "origem" in r.keys() else None,
                r["origem_id"] if "origem_id" in r.keys() else None)


def _regra(r: sqlite3.Row) -> Regra:
    return Regra(r["id"], r["tipo"], r["descricao"], r["valor"], r["dia"], r["categoria_id"], r["conta_id"],
                 r["mes_inicio"], r["mes_fim"], bool(r["estimar"]), r["obs"])


def obter(con: sqlite3.Connection, item_id: int) -> Item:
    r = con.execute("SELECT * FROM lancamentos WHERE id = ?", (item_id,)).fetchone()
    if r is None:
        raise KeyError(item_id)
    return _item(r)


def obter_regra(con: sqlite3.Connection, regra_id: int) -> Regra:
    r = con.execute("SELECT * FROM regras WHERE id = ?", (regra_id,)).fetchone()
    if r is None:
        raise KeyError(regra_id)
    return _regra(r)


def regras_ativas(con: sqlite3.Connection, mes: str) -> list[Regra]:
    return [_regra(r) for r in con.execute(
        "SELECT * FROM regras WHERE mes_inicio <= ? AND (mes_fim IS NULL OR mes_fim >= ?)", (mes, mes))]


def valor_da_regra(con: sqlite3.Connection, regra: Regra) -> int:
    """Valor previsto. Contas variáveis usam a média dos últimos 3 meses efetivados."""
    if not regra.estimar:
        return regra.valor
    valores = [r[0] for r in con.execute(
        "SELECT valor FROM lancamentos WHERE regra_id = ? AND efetivado = 1 AND ignorado = 0 "
        "ORDER BY regra_mes DESC, data DESC LIMIT 3", (regra.id,))]
    return round(sum(valores) / len(valores)) if valores else regra.valor


def itens_do_mes(con: sqlite3.Connection, mes: str, incluir_ignorados: bool = False) -> list[Item]:
    """Tudo o que pertence ao mês: lançamentos gravados + ocorrências virtuais das regras."""
    inicio, fim = f"{mes}-01", ultimo_dia(mes)
    gravados = [_item(r) for r in con.execute(
        "SELECT * FROM lancamentos WHERE (data BETWEEN ? AND ?) OR regra_mes = ? ORDER BY data, id",
        (inicio, fim, mes))]
    # uma ocorrência de regra pertence ao mês da regra, mesmo se paga em outro mês
    gravados = [i for i in gravados if i.regra_mes in (None, mes)]
    ja_tem = {i.regra_id for i in gravados if i.regra_id and i.regra_mes == mes}
    # partes pagas de uma ocorrência (pagamento parcial) também contam como "já tem"
    for r in regras_ativas(con, mes):
        if r.id in ja_tem:
            continue
        gravados.append(Item(None, r.tipo, r.descricao, valor_da_regra(con, r), data_no_mes(mes, r.dia),
                             False, r.conta_id, r.categoria_id, r.obs, False, r.id, mes))
    if not incluir_ignorados:
        gravados = [i for i in gravados if not i.ignorado]
    gravados.sort(key=lambda i: (i.data, i.id or 0))
    return gravados


def atrasados_anteriores(con: sqlite3.Connection, mes: str) -> list[Item]:
    """Provisionados de meses anteriores que ficaram sem pagar."""
    return [_item(r) for r in con.execute(
        "SELECT * FROM lancamentos WHERE efetivado = 0 AND ignorado = 0 AND data < ? ORDER BY data",
        (f"{mes}-01",)) if r["regra_mes"] is None or r["regra_mes"] < mes]


# ---------------------------------------------------------------- escrita

def _historico(con, item_id: int | None, acao: str, detalhe: str = "") -> None:
    con.execute("INSERT INTO historico (lancamento_id, acao, detalhe) VALUES (?, ?, ?)", (item_id, acao, detalhe))


def validar(i: Item) -> None:
    if i.tipo not in TIPOS:
        raise ValueError("Escolha se é despesa ou receita.")
    if not i.descricao.strip():
        raise ValueError("Escreva uma descrição.")
    if i.valor <= 0:
        raise ValueError("O valor precisa ser maior que zero.")
    if i.efetivado and not i.conta_id:
        raise ValueError("Para efetivar, escolha a conta.")
    if i.efetivado and i.data > hoje_iso():
        raise ValueError("Um lançamento efetivado não pode ter data no futuro.")


def _gravar(con, i: Item) -> int:
    campos = (i.tipo, i.descricao.strip(), i.valor, i.data, int(i.efetivado), i.conta_id, i.categoria_id,
              i.obs.strip(), int(i.fora_balanco), i.regra_id, i.regra_mes, int(i.ignorado), i.grupo,
              i.parcela, i.parcelas)
    if i.id is None:
        cur = con.execute(
            "INSERT INTO lancamentos (tipo, descricao, valor, data, efetivado, conta_id, categoria_id, obs, "
            "fora_balanco, regra_id, regra_mes, ignorado, grupo, parcela, parcelas) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", campos)
        return cur.lastrowid
    con.execute(
        "UPDATE lancamentos SET tipo=?, descricao=?, valor=?, data=?, efetivado=?, conta_id=?, categoria_id=?, "
        "obs=?, fora_balanco=?, regra_id=?, regra_mes=?, ignorado=?, grupo=?, parcela=?, parcelas=?, "
        "alterado_em=datetime('now','localtime') WHERE id=?", campos + (i.id,))
    return i.id


def criar_movimento(con: sqlite3.Connection, tipo: str, descricao: str, valor: int, data: str, conta_id: int,
                    origem: str, origem_id: int, categoria_id: int | None = None,
                    fora_balanco: bool = True) -> int:
    """Movimento de conta criado por outro módulo (pagamento de fatura, dinheiro de pessoa).

    Não abre transação própria: quem chama controla o `with con`.
    """
    cur = con.execute(
        "INSERT INTO lancamentos (tipo, descricao, valor, data, efetivado, conta_id, categoria_id, fora_balanco, "
        "origem, origem_id) VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?)",
        (tipo, descricao, valor, data, conta_id, categoria_id, int(fora_balanco), origem, origem_id))
    return cur.lastrowid


def salvar(con: sqlite3.Connection, i: Item) -> int:
    """Cria ou altera um lançamento avulso (ou uma ocorrência de regra, só aquele mês)."""
    validar(i)
    with con:
        novo = i.id is None
        i.id = _gravar(con, i)
        _historico(con, i.id, "criado" if novo else "alterado", f"{i.descricao} {i.valor}")
    return i.id


def criar_repeticao(con: sqlite3.Connection, i: Item, mes_fim: str | None = None, estimar: bool = False) -> int:
    """Cria uma regra "todo mês" a partir do primeiro lançamento.

    Se o primeiro já estiver efetivado, ele é gravado como a ocorrência daquele mês.
    """
    validar(replace(i, efetivado=False))
    mes = mes_de(i.data)
    with con:
        cur = con.execute(
            "INSERT INTO regras (tipo, descricao, valor, dia, categoria_id, conta_id, mes_inicio, mes_fim, estimar, obs) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (i.tipo, i.descricao.strip(), i.valor, int(i.data[8:10]), i.categoria_id, i.conta_id, mes, mes_fim,
             int(estimar), i.obs.strip()))
        regra_id = cur.lastrowid
        if i.efetivado:
            validar(i)
            i.regra_id, i.regra_mes = regra_id, mes
            i.id = _gravar(con, i)
        _historico(con, i.id, "repetição criada", f"regra {regra_id}")
    return regra_id


def criar_parcelado(con: sqlite3.Connection, i: Item, parcelas: int) -> list[int]:
    """Divide o valor total em N parcelas mensais. Os centavos que sobram vão na primeira."""
    if parcelas < 2 or parcelas > 120:
        raise ValueError("Informe de 2 a 120 parcelas.")
    validar(replace(i, efetivado=False))
    base, resto = divmod(i.valor, parcelas)
    grupo = uuid.uuid4().hex[:12]
    dia, mes = int(i.data[8:10]), mes_de(i.data)
    ids = []
    with con:
        for n in range(1, parcelas + 1):
            parte = replace(i, id=None, valor=base + (resto if n == 1 else 0),
                            data=data_no_mes(somar_meses(mes, n - 1), dia),
                            efetivado=i.efetivado and n == 1, grupo=grupo, parcela=n, parcelas=parcelas)
            if parte.efetivado:
                validar(parte)
            ids.append(_gravar(con, parte))
        _historico(con, ids[0], "parcelado criado", f"{parcelas}x")
    return ids


def materializar(con: sqlite3.Connection, i: Item) -> Item:
    """Transforma uma ocorrência virtual de regra em linha no banco (para mudar só aquele mês)."""
    if not i.virtual:
        return i
    with con:
        i.id = _gravar(con, i)
    return i


def efetivar(con: sqlite3.Connection, i: Item, valor: int, data: str, conta_id: int, parcial: bool = False) -> int:
    """Dá baixa. O valor real substitui o previsto.

    parcial=True: só uma parte foi paga; o resto continua provisionado no mesmo lançamento.
    """
    if valor <= 0:
        raise ValueError("O valor precisa ser maior que zero.")
    if not conta_id:
        raise ValueError("Escolha a conta.")
    if data > hoje_iso():
        raise ValueError("A data do pagamento não pode ser no futuro.")
    i = materializar(con, i)
    with con:
        if parcial:
            if valor >= i.valor:
                raise ValueError("No pagamento parcial, o valor pago precisa ser menor que o previsto.")
            pago = replace(i, id=None, valor=valor, data=data, efetivado=True, conta_id=conta_id)
            pago_id = _gravar(con, pago)
            con.execute("UPDATE lancamentos SET valor = valor - ? WHERE id = ?", (valor, i.id))
            _historico(con, i.id, "pagamento parcial", str(valor))
            return pago_id
        con.execute("UPDATE lancamentos SET valor=?, data=?, conta_id=?, efetivado=1, "
                    "alterado_em=datetime('now','localtime') WHERE id=?", (valor, data, conta_id, i.id))
        _historico(con, i.id, "efetivado", str(valor))
        return i.id


def desfazer_efetivacao(con: sqlite3.Connection, item_id: int) -> None:
    with con:
        con.execute("UPDATE lancamentos SET efetivado = 0 WHERE id = ?", (item_id,))
        _historico(con, item_id, "efetivação desfeita")


def efetivar_lote(con: sqlite3.Connection, itens: list[Item], data: str | None = None) -> int:
    """Efetiva vários de uma vez com o valor previsto. Pula os que não têm conta."""
    feitos = 0
    for i in itens:
        if i.efetivado or not i.conta_id:
            continue
        efetivar(con, i, i.valor, min(data or i.data, hoje_iso()), i.conta_id)
        feitos += 1
    return feitos


def excluir(con: sqlite3.Connection, i: Item, escopo: str = "este") -> None:
    """escopo: "este" (só este) ou "proximos" (este e os próximos, para repetição e parcelado)."""
    with con:
        if i.regra_id and escopo == "proximos":
            encerrar_regra(con, i.regra_id, somar_meses(i.regra_mes or mes_de(i.data), -1))
            if i.id:
                con.execute("DELETE FROM lancamentos WHERE id = ? AND efetivado = 0", (i.id,))
            return
        if i.regra_id:
            # pula só este mês: guarda a ocorrência marcada como ignorada
            if i.id is None:
                i.ignorado = True
                _gravar(con, i)
            elif i.efetivado:
                con.execute("DELETE FROM lancamentos WHERE id = ?", (i.id,))
                _historico(con, i.id, "excluído", i.descricao)
            else:
                con.execute("UPDATE lancamentos SET ignorado = 1 WHERE id = ?", (i.id,))
            return
        if i.grupo and escopo == "proximos":
            con.execute("DELETE FROM lancamentos WHERE grupo = ? AND parcela >= ?", (i.grupo, i.parcela))
            _historico(con, i.id, "parcelas excluídas", f"a partir da {i.parcela}")
            return
        con.execute("DELETE FROM lancamentos WHERE id = ?", (i.id,))
        _historico(con, i.id, "excluído", i.descricao)


def alterar_proximos(con: sqlite3.Connection, i: Item, novo: Item, estimar: bool | None = None) -> None:
    """Muda "deste mês em diante" (repetição) ou "esta e as próximas" (parcelado)."""
    validar(replace(novo, efetivado=False))
    with con:
        if i.regra_id:
            antiga = obter_regra(con, i.regra_id)
            mes = i.regra_mes or mes_de(i.data)
            if antiga.mes_inicio >= mes:
                con.execute("UPDATE regras SET tipo=?, descricao=?, valor=?, dia=?, categoria_id=?, conta_id=?, "
                            "estimar=?, obs=? WHERE id=?",
                            (novo.tipo, novo.descricao.strip(), novo.valor, int(novo.data[8:10]),
                             novo.categoria_id, novo.conta_id,
                             int(antiga.estimar if estimar is None else estimar), novo.obs, antiga.id))
            else:
                con.execute("UPDATE regras SET mes_fim = ? WHERE id = ?", (somar_meses(mes, -1), antiga.id))
                con.execute(
                    "INSERT INTO regras (tipo, descricao, valor, dia, categoria_id, conta_id, mes_inicio, mes_fim, "
                    "estimar, obs) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (novo.tipo, novo.descricao.strip(), novo.valor, int(novo.data[8:10]), novo.categoria_id,
                     novo.conta_id, mes, antiga.mes_fim,
                     int(antiga.estimar if estimar is None else estimar), novo.obs))
                nova_id = con.execute("SELECT last_insert_rowid()").fetchone()[0]
                # ocorrências já gravadas e ainda não pagas daqui pra frente passam para a nova regra
                con.execute("UPDATE lancamentos SET regra_id = ? WHERE regra_id = ? AND regra_mes >= ?",
                            (nova_id, antiga.id, mes))
            if i.id and not i.efetivado:
                con.execute("DELETE FROM lancamentos WHERE id = ? AND efetivado = 0", (i.id,))
            _historico(con, i.id, "repetição alterada daqui pra frente", novo.descricao)
            return
        if i.grupo:
            for r in con.execute("SELECT * FROM lancamentos WHERE grupo = ? AND parcela >= ?",
                                 (i.grupo, i.parcela)).fetchall():
                parte = _item(r)
                if parte.efetivado:
                    continue
                parte.descricao, parte.valor, parte.categoria_id = novo.descricao, novo.valor, novo.categoria_id
                parte.conta_id, parte.obs, parte.tipo = novo.conta_id, novo.obs, novo.tipo
                _gravar(con, parte)
            _historico(con, i.id, "parcelas alteradas", novo.descricao)
            return
    salvar(con, novo)


def encerrar_regra(con: sqlite3.Connection, regra_id: int, ultimo_mes: str) -> None:
    """A repetição para depois de ultimo_mes. O histórico fica."""
    con.execute("UPDATE regras SET mes_fim = ? WHERE id = ?", (ultimo_mes, regra_id))
    con.execute("DELETE FROM regras WHERE id = ? AND mes_fim < mes_inicio AND NOT EXISTS "
                "(SELECT 1 FROM lancamentos WHERE regra_id = ?)", (regra_id, regra_id))
    con.execute("DELETE FROM lancamentos WHERE regra_id = ? AND regra_mes > ? AND efetivado = 0",
                (regra_id, ultimo_mes))


# ---------------------------------------------------------------- ajudas

def possivel_duplicado(con: sqlite3.Connection, i: Item) -> Item | None:
    """Mesmo valor e descrição parecida a até 3 dias de distância."""
    r = con.execute(
        "SELECT * FROM lancamentos WHERE tipo = ? AND valor = ? AND lower(trim(descricao)) = lower(trim(?)) "
        "AND abs(julianday(data) - julianday(?)) <= 3 AND id != coalesce(?, 0) AND ignorado = 0 LIMIT 1",
        (i.tipo, i.valor, i.descricao, i.data, i.id)).fetchone()
    return _item(r) if r else None


@dataclass
class Sugestao:
    descricao: str
    categoria_id: int | None
    conta_id: int | None
    valor_medio: int | None


def sugestoes(con: sqlite3.Connection, texto: str, tipo: str, limite: int = 5) -> list[Sugestao]:
    """Autocompletar: descrições já usadas, com a categoria e a conta mais recentes e o valor médio."""
    t = texto.strip()
    if len(t) < 2:
        return []
    linhas = con.execute(
        "SELECT descricao, count(*) n, max(data) ult FROM lancamentos WHERE tipo = ? AND descricao LIKE ? "
        "GROUP BY lower(descricao) ORDER BY (lower(descricao) LIKE lower(?)) DESC, n DESC, ult DESC LIMIT ?",
        (tipo, f"%{t}%", f"{t}%", limite)).fetchall()
    saida = []
    for r in linhas:
        ult = con.execute("SELECT categoria_id, conta_id FROM lancamentos WHERE lower(descricao) = lower(?) "
                          "AND tipo = ? ORDER BY data DESC, id DESC LIMIT 1", (r["descricao"], tipo)).fetchone()
        valores = [x[0] for x in con.execute(
            "SELECT valor FROM lancamentos WHERE lower(descricao) = lower(?) AND tipo = ? AND efetivado = 1 "
            "ORDER BY data DESC LIMIT 3", (r["descricao"], tipo))]
        saida.append(Sugestao(r["descricao"], ult["categoria_id"], ult["conta_id"],
                              round(sum(valores) / len(valores)) if valores else None))
    return saida


def categoria_por_palavra(con: sqlite3.Connection, descricao: str) -> int | None:
    """Regras automáticas: se a descrição contém a palavra, usa a categoria."""
    d = descricao.lower()
    for r in con.execute("SELECT palavra, categoria_id FROM regras_categoria ORDER BY length(palavra) DESC"):
        if r["palavra"].lower() in d:
            return r["categoria_id"]
    return None


def sem_categoria(con: sqlite3.Connection) -> int:
    return con.execute("SELECT count(*) FROM lancamentos WHERE categoria_id IS NULL AND ignorado = 0 AND origem IS NULL").fetchone()[0]


# ---------------------------------------------------------------- totais

@dataclass
class TotaisMes:
    receitas_previstas: int = 0
    despesas_previstas: int = 0
    receitas_efetivadas: int = 0
    despesas_efetivadas: int = 0
    a_efetivar: int = 0

    @property
    def balanco_planejado(self) -> int:
        return self.receitas_previstas - self.despesas_previstas

    @property
    def balanco_realizado(self) -> int:
        return self.receitas_efetivadas - self.despesas_efetivadas

    @property
    def percentual_efetivado(self) -> float:
        total = self.receitas_previstas + self.despesas_previstas
        feito = self.receitas_efetivadas + self.despesas_efetivadas
        return feito / total if total else 0.0


def totais(itens: list[Item]) -> TotaisMes:
    """Planejado conta tudo; realizado só o efetivado. Itens fora do balanço não entram."""
    t = TotaisMes()
    for i in itens:
        if i.fora_balanco or i.ignorado:
            continue
        if i.tipo == "receita":
            t.receitas_previstas += i.valor
            if i.efetivado:
                t.receitas_efetivadas += i.valor
        else:
            t.despesas_previstas += i.valor
            if i.efetivado:
                t.despesas_efetivadas += i.valor
        if not i.efetivado:
            t.a_efetivar += 1
    return t


def proximos_dias(con: sqlite3.Connection, dias: int = 7) -> list[Item]:
    from datetime import date, timedelta
    hoje = date.today()
    fim = (hoje + timedelta(days=dias)).isoformat()
    meses = {hoje.isoformat()[:7], fim[:7]}
    itens = [i for m in sorted(meses) for i in itens_do_mes(con, m)]
    return [i for i in itens if not i.efetivado and i.data <= fim]
