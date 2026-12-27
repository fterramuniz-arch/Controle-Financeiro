"""Cartões de crédito: cadastro, compras, faturas, pagamentos e limite.

Conceitos (combinados com o Felipe):
- A fatura de um mês é identificada pelo mês do VENCIMENTO.
- Compra feita antes do dia do fechamento cai na fatura que fecha naquele mês;
  no dia do fechamento ou depois, cai na seguinte. Se o vencimento é num dia
  menor que o fechamento (fecha 28, vence 5), o vencimento é no mês seguinte ao fechamento.
- Cada compra tem dono(s): o Felipe (pessoa_id vazio) ou outra pessoa, ou dividida.
  Só a parte do Felipe entra no balanço do mês. A parte dos outros vira "a receber" no extrato da pessoa.
- Parcelas não são gravadas uma a uma: são calculadas a partir da compra.
- Pagar a fatura: cada linha diz quem pagou. Felipe pagando sai da conta dele
  (movimento fora do balanço); a pessoa pagando direto no cartão não mexe na conta dele.
- Pagou a mais: a sobra vira crédito na fatura seguinte.
"""

import sqlite3
from dataclasses import dataclass, field
from datetime import date

from lastro.datas import data_no_mes, hoje_iso, mes_atual, mes_de, somar_meses, ultimo_dia_util

TIPOS_COMPRA = {
    "compra": "Compra",
    "estorno": "Estorno",
    "cashback": "Cashback",
    "desconto": "Desconto de antecipação",
    "encargo": "Encargos / juros",
    "tarifa": "Anuidade / tarifa",
    "iof": "IOF",
}
CREDITOS = {"estorno", "cashback", "desconto"}


# ---------------------------------------------------------------- cadastro

@dataclass
class Cartao:
    id: int | None
    nome: str
    fechamento: int
    vencimento: int
    limite: int = 0
    final: str = ""
    cor: str = "#2563eb"
    padrao: bool = False
    ativo: bool = True
    ajuste_limite: int = 0


def _cartao(r) -> Cartao:
    return Cartao(r["id"], r["nome"], r["fechamento"], r["vencimento"], r["limite"], r["final"], r["cor"],
                  bool(r["padrao"]), bool(r["ativo"]), r["ajuste_limite"])


def validar_cartao(c: Cartao) -> None:
    if not c.nome.strip():
        raise ValueError("Dê um nome ao cartão.")
    for dia, nome in ((c.fechamento, "fechamento"), (c.vencimento, "vencimento")):
        if not 1 <= int(dia or 0) <= 31:
            raise ValueError(f"O dia do {nome} precisa ser entre 1 e 31.")
    if c.fechamento == c.vencimento:
        raise ValueError("O fechamento e o vencimento não podem ser no mesmo dia.")
    if c.limite < 0:
        raise ValueError("O limite não pode ser negativo.")
    if c.final and (not c.final.isdigit() or len(c.final) != 4):
        raise ValueError("Os números finais do cartão são 4 dígitos.")


def salvar_cartao(con: sqlite3.Connection, c: Cartao) -> int:
    validar_cartao(c)
    with con:
        if c.padrao:
            con.execute("UPDATE cartoes SET padrao = 0")
        campos = (c.nome.strip(), c.final, c.fechamento, c.vencimento, c.limite, c.cor, int(c.padrao),
                  int(c.ativo), c.ajuste_limite)
        if c.id is None:
            c.id = con.execute("INSERT INTO cartoes (nome, final, fechamento, vencimento, limite, cor, padrao, "
                               "ativo, ajuste_limite) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", campos).lastrowid
            if con.execute("SELECT count(*) FROM cartoes").fetchone()[0] == 1:
                con.execute("UPDATE cartoes SET padrao = 1 WHERE id = ?", (c.id,))
        else:
            con.execute("UPDATE cartoes SET nome=?, final=?, fechamento=?, vencimento=?, limite=?, cor=?, padrao=?, "
                        "ativo=?, ajuste_limite=? WHERE id=?", campos + (c.id,))
    return c.id


def listar_cartoes(con: sqlite3.Connection, incluir_inativos: bool = False) -> list[Cartao]:
    sql = "SELECT * FROM cartoes" + ("" if incluir_inativos else " WHERE ativo = 1") + " ORDER BY padrao DESC, nome"
    return [_cartao(r) for r in con.execute(sql)]


def obter_cartao(con: sqlite3.Connection, cartao_id: int) -> Cartao:
    r = con.execute("SELECT * FROM cartoes WHERE id = ?", (cartao_id,)).fetchone()
    if r is None:
        raise ValueError("Cartão não encontrado.")
    return _cartao(r)


def cartao_padrao(con: sqlite3.Connection) -> Cartao | None:
    lista = listar_cartoes(con)
    return lista[0] if lista else None


def desativar_cartao(con: sqlite3.Connection, cartao_id: int) -> None:
    c = obter_cartao(con, cartao_id)
    futuras = [x for x in parcelas(con, mes_atual(), somar_meses(mes_atual(), 120), cartao_id, fixo_ate=mes_atual())
               if x.tipo not in CREDITOS]
    if futuras:
        raise ValueError(f"O {c.nome} ainda tem parcelas a vencer. Ele fica ativo até a última fatura.")
    with con:
        con.execute("UPDATE cartoes SET ativo = 0, padrao = 0 WHERE id = ?", (cartao_id,))


# ---------------------------------------------------------------- ciclo da fatura

def _dia(mes: str, dia: int) -> int:
    return int(data_no_mes(mes, dia)[8:])


def mes_da_fatura(c: Cartao, data: str) -> str:
    """Mês (do vencimento) da fatura em que cai uma compra feita nesta data."""
    mes = mes_de(data)
    dia = int(data[8:10])
    mes_fecha = mes if dia < _dia(mes, c.fechamento) else somar_meses(mes, 1)
    return mes_fecha if c.vencimento > c.fechamento else somar_meses(mes_fecha, 1)


def data_fechamento(c: Cartao, mes: str) -> str:
    mes_fecha = mes if c.vencimento > c.fechamento else somar_meses(mes, -1)
    return data_no_mes(mes_fecha, c.fechamento)


def data_vencimento(c: Cartao, mes: str) -> str:
    """Vencimento 31 = "último dia do mês": o banco usa o último dia útil (dez/2026 vence 30/12)."""
    if c.vencimento >= 31:
        return ultimo_dia_util(mes)
    return data_no_mes(mes, c.vencimento)


def proxima_fatura(con: sqlite3.Connection, cartao_id: int, mes: str, ate: int = 12) -> "Fatura | None":
    """A primeira fatura com valor depois deste mês (para mostrar no lugar de "Sem fatura")."""
    for k in range(1, ate + 1):
        f = fatura(con, cartao_id, somar_meses(mes, k))
        if f.situacao() != "Sem fatura":
            return f
    return None


def fatura_aberta(c: Cartao, hoje: str | None = None) -> str:
    """Mês da fatura que está recebendo compras hoje."""
    return mes_da_fatura(c, hoje or hoje_iso())


# ---------------------------------------------------------------- compras

@dataclass
class Compra:
    id: int | None
    cartao_id: int
    descricao: str
    data: str
    valor: int                       # valor total, sempre positivo
    parcelas: int = 1                # 0 = fixo (assinatura, todo mês)
    tipo: str = "compra"
    parcela_inicial: int = 1         # compra já em andamento (ex.: começa na 4 de 7)
    mes_primeira: str = ""           # fatura da parcela 1 (calculada pela data se vazia)
    mes_fim: str | None = None       # fixo: último mês
    categoria_id: int | None = None  # categoria da parte do Felipe
    origem_id: int | None = None     # estorno/IOF: a compra original
    cancelada_mes: str | None = None
    importacao_id: int | None = None
    obs: str = ""
    descricao_banco: str = ""
    donos: list = field(default_factory=list)  # [(pessoa_id ou None, valor total dessa pessoa)]

    @property
    def fixo(self) -> bool:
        return self.parcelas == 0

    @property
    def credito(self) -> bool:
        return self.tipo in CREDITOS


def _compra(con, r) -> Compra:
    donos = [(d["pessoa_id"], d["valor"]) for d in
             con.execute("SELECT pessoa_id, valor FROM compra_donos WHERE compra_id = ? ORDER BY id", (r["id"],))]
    return Compra(r["id"], r["cartao_id"], r["descricao"], r["data"], r["valor"], r["parcelas"], r["tipo"],
                  r["parcela_inicial"], r["mes_primeira"], r["mes_fim"], r["categoria_id"], r["origem_id"],
                  r["cancelada_mes"], r["importacao_id"], r["obs"], r["descricao_banco"], donos)


def obter_compra(con: sqlite3.Connection, compra_id: int) -> Compra:
    r = con.execute("SELECT * FROM compras WHERE id = ?", (compra_id,)).fetchone()
    if r is None:
        raise ValueError("Compra não encontrada.")
    return _compra(con, r)


def listar_compras(con: sqlite3.Connection, cartao_id: int | None = None) -> list[Compra]:
    sql, args = "SELECT * FROM compras", ()
    if cartao_id:
        sql, args = sql + " WHERE cartao_id = ?", (cartao_id,)
    return [_compra(con, r) for r in con.execute(sql + " ORDER BY data, id", args)]


def validar_compra(c: Compra) -> None:
    if not c.descricao.strip():
        raise ValueError("Escreva uma descrição.")
    if c.valor <= 0:
        raise ValueError("O valor precisa ser maior que zero.")
    if c.tipo not in TIPOS_COMPRA:
        raise ValueError("Tipo de lançamento do cartão inválido.")
    if c.parcelas < 0 or c.parcelas > 120:
        raise ValueError("Número de parcelas inválido.")
    if c.parcelas and not 1 <= c.parcela_inicial <= c.parcelas:
        raise ValueError("A parcela atual precisa estar entre 1 e o total de parcelas.")
    if c.donos:
        if any(v <= 0 for _, v in c.donos):
            raise ValueError("Cada parte da divisão precisa ter valor maior que zero.")
        if sum(v for _, v in c.donos) != c.valor:
            raise ValueError("A soma das partes precisa dar o valor total da compra.")
        pessoas = [p for p, _ in c.donos]
        if len(set(pessoas)) != len(pessoas):
            raise ValueError("A mesma pessoa aparece duas vezes na divisão.")


def salvar_compra(con: sqlite3.Connection, c: Compra) -> int:
    """Cria ou altera uma compra (todas as parcelas mudam junto)."""
    if not c.donos:
        c.donos = [(None, c.valor)]
    if not c.mes_primeira:
        cartao = obter_cartao(con, c.cartao_id)
        c.mes_primeira = mes_da_fatura(cartao, c.data)
    validar_compra(c)
    campos = (c.cartao_id, c.tipo, c.descricao.strip(), c.descricao_banco, c.data, c.valor, c.parcelas,
              c.parcela_inicial, c.mes_primeira, c.mes_fim, c.categoria_id, c.origem_id, c.cancelada_mes,
              c.importacao_id, c.obs.strip())
    with con:
        if c.id is None:
            c.id = con.execute(
                "INSERT INTO compras (cartao_id, tipo, descricao, descricao_banco, data, valor, parcelas, "
                "parcela_inicial, mes_primeira, mes_fim, categoria_id, origem_id, cancelada_mes, importacao_id, obs) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", campos).lastrowid
        else:
            con.execute(
                "UPDATE compras SET cartao_id=?, tipo=?, descricao=?, descricao_banco=?, data=?, valor=?, parcelas=?, "
                "parcela_inicial=?, mes_primeira=?, mes_fim=?, categoria_id=?, origem_id=?, cancelada_mes=?, "
                "importacao_id=?, obs=?, alterado_em=datetime('now','localtime') WHERE id=?", campos + (c.id,))
            con.execute("DELETE FROM compra_donos WHERE compra_id = ?", (c.id,))
        con.executemany("INSERT INTO compra_donos (compra_id, pessoa_id, valor) VALUES (?, ?, ?)",
                        [(c.id, p, v) for p, v in c.donos])
    return c.id


def compra_em_andamento(con: sqlite3.Connection, c: Compra, parcela_atual: int, mes_parcela_atual: str) -> int:
    """Migração: compra que já está na parcela X. Só as parcelas de X em diante entram no app."""
    c.parcela_inicial = parcela_atual
    c.mes_primeira = somar_meses(mes_parcela_atual, -(parcela_atual - 1))
    return salvar_compra(con, c)


def excluir_compra(con: sqlite3.Connection, compra_id: int) -> None:
    with con:
        con.execute("DELETE FROM compras WHERE id = ?", (compra_id,))


def reajustar_fixo(con: sqlite3.Connection, compra_id: int, a_partir: str, valor: int) -> None:
    """Assinatura mudou de preço a partir de um mês."""
    if valor <= 0:
        raise ValueError("O novo valor precisa ser maior que zero.")
    with con:
        con.execute("INSERT INTO compra_reajustes (compra_id, mes_inicio, valor) VALUES (?, ?, ?) "
                    "ON CONFLICT(compra_id, mes_inicio) DO UPDATE SET valor = excluded.valor",
                    (compra_id, a_partir, valor))


def encerrar_fixo(con: sqlite3.Connection, compra_id: int, ultimo_mes: str) -> None:
    with con:
        con.execute("UPDATE compras SET mes_fim = ? WHERE id = ?", (ultimo_mes, compra_id))


# ---------------------------------------------------------------- parcelas (calculadas)

@dataclass
class Parcela:
    compra_id: int
    cartao_id: int
    numero: int          # 0 no fixo
    total: int           # nº de parcelas (0 = fixo)
    mes: str             # fatura em que cai
    mes_pessoa: str      # mês que conta no extrato da pessoa (muda só se a antecipação passar para ela)
    valor: int           # com sinal: crédito é negativo
    pessoa_id: int | None
    descricao: str
    data: str
    tipo: str
    categoria_id: int | None

    @property
    def rotulo(self) -> str:
        if self.total == 0:
            return "Fixo"
        return f"{self.numero}/{self.total}" if self.total > 1 else ""


def dividir(total: int, n: int) -> list[int]:
    """Divide em n partes; os centavos que sobram ficam na primeira."""
    base = total // n
    return [base + total - base * n] + [base] * (n - 1)


def _partes(valor: int, donos: list, total_compra: int) -> list[tuple]:
    """Reparte um valor entre os donos na mesma proporção da compra (centavos que sobram no primeiro)."""
    if len(donos) == 1:
        return [(donos[0][0], valor)]
    partes = [(p, valor * v // total_compra) for p, v in donos]
    resto = valor - sum(v for _, v in partes)
    return [(partes[0][0], partes[0][1] + resto)] + partes[1:]


def _reajustes(con) -> dict:
    r: dict[int, list] = {}
    for x in con.execute("SELECT compra_id, mes_inicio, valor FROM compra_reajustes ORDER BY mes_inicio"):
        r.setdefault(x["compra_id"], []).append((x["mes_inicio"], x["valor"]))
    return r


def _antecipacoes(con) -> dict:
    r: dict[int, list] = {}
    for x in con.execute("SELECT * FROM antecipacoes ORDER BY id"):
        r.setdefault(x["compra_id"], []).append(x)
    return r


def parcelas(con: sqlite3.Connection, mes_ini: str, mes_fim: str, cartao_id: int | None = None,
             fixo_ate: str | None = None, compras: list[Compra] | None = None) -> list[Parcela]:
    """Todas as parcelas (de todos os donos) que caem nas faturas de mes_ini até mes_fim."""
    reaj, antec = _reajustes(con), _antecipacoes(con)
    saida: list[Parcela] = []
    for c in compras if compras is not None else listar_compras(con, cartao_id):
        if cartao_id and c.cartao_id != cartao_id:
            continue
        sinal = -1 if c.credito else 1
        if c.fixo:
            fim = min(x for x in (mes_fim, c.mes_fim, fixo_ate) if x)
            mes = max(c.mes_primeira, mes_ini)
            while mes <= fim:
                valor = c.valor
                for inicio, v in reaj.get(c.id, []):
                    if inicio <= mes:
                        valor = v
                for pessoa, v in _partes(valor, c.donos, c.valor):
                    saida.append(Parcela(c.id, c.cartao_id, 0, 0, mes, mes, sinal * v, pessoa, c.descricao,
                                         c.data, c.tipo, c.categoria_id))
                mes = somar_meses(mes, 1)
            continue
        valores_por_dono = [(p, dividir(v, c.parcelas)) for p, v in c.donos]
        for k in range(c.parcela_inicial, c.parcelas + 1):
            original = somar_meses(c.mes_primeira, k - 1)
            if c.cancelada_mes and original >= c.cancelada_mes:
                continue
            mes, mes_pessoa = original, original
            for a in antec.get(c.id, []):
                if k >= a["a_partir"]:
                    mes = a["mes"]
                    if a["passar_pessoa"]:
                        mes_pessoa = a["mes"]
            if not (mes_ini <= mes <= mes_fim or mes_ini <= mes_pessoa <= mes_fim):
                continue
            for pessoa, lista in valores_por_dono:
                saida.append(Parcela(c.id, c.cartao_id, k, c.parcelas, mes, mes_pessoa, sinal * lista[k - 1],
                                     pessoa, c.descricao, c.data, c.tipo, c.categoria_id))
    return saida


# ---------------------------------------------------------------- faturas

@dataclass
class Fatura:
    cartao: Cartao
    mes: str
    itens: list[Parcela]
    pago: int
    credito_anterior: int  # sobra de pagamento a mais na fatura anterior (positivo)

    @property
    def total(self) -> int:
        return sum(i.valor for i in self.itens) - self.credito_anterior

    @property
    def parte_felipe(self) -> int:
        return sum(i.valor for i in self.itens if i.pessoa_id is None) - self.credito_anterior

    @property
    def por_pessoa(self) -> dict[int, int]:
        r: dict[int, int] = {}
        for i in self.itens:
            if i.pessoa_id is not None:
                r[i.pessoa_id] = r.get(i.pessoa_id, 0) + i.valor
        return r

    @property
    def dos_outros(self) -> int:
        return sum(self.por_pessoa.values())

    @property
    def falta(self) -> int:
        return max(0, self.total - self.pago)

    @property
    def fechamento(self) -> str:
        return data_fechamento(self.cartao, self.mes)

    @property
    def vencimento(self) -> str:
        return data_vencimento(self.cartao, self.mes)

    @property
    def parte_felipe_paga(self) -> int:
        """Quanto da parte do Felipe já conta como realizado (proporcional ao que foi pago)."""
        if self.total <= 0:
            return self.parte_felipe
        if self.pago >= self.total:
            return self.parte_felipe
        return round(self.parte_felipe * self.pago / self.total)

    def situacao(self, hoje: str | None = None) -> str:
        hoje = hoje or hoje_iso()
        if not self.itens and self.credito_anterior == 0:
            return "Sem fatura"
        if self.total <= 0 or self.pago >= self.total:
            return "Paga"
        if hoje > self.vencimento:
            return "Atrasada"
        if self.pago > 0:
            return "Parcial"
        if hoje == self.vencimento:
            return "Vence hoje"
        if hoje >= self.fechamento:
            return "Fechada"
        return "Aberta"


def pago_na_fatura(con: sqlite3.Connection, cartao_id: int, mes: str) -> int:
    return con.execute("SELECT coalesce(sum(valor), 0) FROM fatura_pagamentos WHERE cartao_id = ? AND mes = ?",
                       (cartao_id, mes)).fetchone()[0]


def _credito_anterior(con, cartao: Cartao, mes: str, profundidade: int = 0) -> int:
    anterior = somar_meses(mes, -1)
    pago = pago_na_fatura(con, cartao.id, anterior)
    if pago == 0 or profundidade > 24:
        return 0
    total_ant = sum(p.valor for p in parcelas(con, anterior, anterior, cartao.id) if p.mes == anterior)
    total_ant -= _credito_anterior(con, cartao, anterior, profundidade + 1)
    return max(0, pago - total_ant)


def fatura(con: sqlite3.Connection, cartao_id: int, mes: str) -> Fatura:
    c = obter_cartao(con, cartao_id)
    itens = [p for p in parcelas(con, mes, mes, cartao_id) if p.mes == mes]
    itens.sort(key=lambda p: (p.data, p.compra_id))
    return Fatura(c, mes, itens, pago_na_fatura(con, cartao_id, mes), _credito_anterior(con, c, mes))


def faturas_do_mes(con: sqlite3.Connection, mes: str) -> list[Fatura]:
    return [fatura(con, c.id, mes) for c in listar_cartoes(con, incluir_inativos=True)
            if c.ativo or pago_na_fatura(con, c.id, mes) or
            any(p.mes == mes for p in parcelas(con, mes, mes, c.id))]


# ---------------------------------------------------------------- pagamento

@dataclass
class LinhaPagamento:
    valor: int
    conta_id: int | None = None   # Felipe pagou desta conta
    pessoa_id: int | None = None  # a pessoa pagou direto no cartão


def pagar(con: sqlite3.Connection, cartao_id: int, mes: str, linhas: list[LinhaPagamento], data: str,
          obs: str = "") -> list[int]:
    from lastro import lancamentos as lanc
    linhas = [l for l in linhas if l.valor]
    if not linhas:
        raise ValueError("Informe pelo menos um valor pago.")
    for l in linhas:
        if l.valor < 0:
            raise ValueError("Valor pago não pode ser negativo.")
        if (l.conta_id is None) == (l.pessoa_id is None):
            raise ValueError("Em cada linha, escolha de qual conta saiu ou qual pessoa pagou.")
    c = obter_cartao(con, cartao_id)
    ids = []
    with con:
        for l in linhas:
            pid = con.execute("INSERT INTO fatura_pagamentos (cartao_id, mes, data, valor, pessoa_id, conta_id, obs) "
                              "VALUES (?, ?, ?, ?, ?, ?, ?)",
                              (cartao_id, mes, data, l.valor, l.pessoa_id, l.conta_id, obs)).lastrowid
            if l.conta_id:
                lanc.criar_movimento(con, "despesa", f"Fatura {c.nome}", l.valor, data, l.conta_id,
                                     "fatura", pid)
            ids.append(pid)
    return ids


def pagamentos(con: sqlite3.Connection, cartao_id: int, mes: str) -> list[sqlite3.Row]:
    return con.execute("SELECT * FROM fatura_pagamentos WHERE cartao_id = ? AND mes = ? ORDER BY data, id",
                       (cartao_id, mes)).fetchall()


def desfazer_pagamento(con: sqlite3.Connection, pagamento_id: int) -> None:
    with con:
        con.execute("DELETE FROM lancamentos WHERE origem = 'fatura' AND origem_id = ?", (pagamento_id,))
        con.execute("DELETE FROM fatura_pagamentos WHERE id = ?", (pagamento_id,))


# ---------------------------------------------------------------- estorno, antecipação, extras

def estornar(con: sqlite3.Connection, compra_id: int, data: str, valor: int | None = None) -> int:
    """Estorno ligado à compra. Sem valor = estorno total: cancela as parcelas que ainda não vieram
    e devolve as que já foram cobradas. O crédito vai para o dono da compra."""
    c = obter_compra(con, compra_id)
    cartao = obter_cartao(con, c.cartao_id)
    mes = mes_da_fatura(cartao, data)
    if valor is None:
        if c.fixo:
            encerrar_fixo(con, compra_id, somar_meses(mes, -1))
            return 0
        ja_cobrado = sum(p.valor for p in parcelas(con, "0000-01", somar_meses(mes, -1), compras=[c])
                         if p.mes < mes)
        with con:
            con.execute("UPDATE compras SET cancelada_mes = ? WHERE id = ?", (mes, compra_id))
        if ja_cobrado <= 0:
            return 0
        valor = ja_cobrado
    donos = _partes(valor, c.donos, c.valor) if not c.fixo else [(c.donos[0][0], valor)]
    return salvar_compra(con, Compra(None, c.cartao_id, f"Estorno: {c.descricao}", data, valor, 1, "estorno",
                                     mes_primeira=mes, categoria_id=c.categoria_id, origem_id=c.id,
                                     donos=donos))


def antecipar(con: sqlite3.Connection, compra_id: int, quantas: int, desconto: int, data: str | None = None,
              passar_para_pessoa: bool = False) -> None:
    """Antecipa as últimas `quantas` parcelas para a fatura aberta. O desconto fica com o Felipe
    (a não ser que ele passe para a pessoa); o extrato da pessoa mantém o cronograma original."""
    c = obter_compra(con, compra_id)
    if c.fixo:
        raise ValueError("Assinatura não tem parcelas para antecipar.")
    cartao = obter_cartao(con, c.cartao_id)
    mes = mes_da_fatura(cartao, data or hoje_iso())
    futuras = sorted({p.numero for p in parcelas(con, somar_meses(mes, 1), "9999-12", compras=[c])})
    if quantas < 1 or quantas > len(futuras):
        raise ValueError(f"Dá para antecipar de 1 a {len(futuras)} parcela(s).")
    a_partir = futuras[-quantas]
    with con:
        con.execute("INSERT INTO antecipacoes (compra_id, a_partir, mes, desconto, passar_pessoa) "
                    "VALUES (?, ?, ?, ?, ?)", (compra_id, a_partir, mes, desconto, int(passar_para_pessoa)))
    if desconto > 0:
        donos = _partes(desconto, c.donos, c.valor) if passar_para_pessoa else [(None, desconto)]
        salvar_compra(con, Compra(None, c.cartao_id, f"Desconto antecipação: {c.descricao}", data or hoje_iso(),
                                  desconto, 1, "desconto", mes_primeira=mes, categoria_id=c.categoria_id,
                                  origem_id=c.id, donos=donos))


def corrigir_limite(con: sqlite3.Connection, cartao_id: int, disponivel_no_banco: int) -> None:
    """O banco mostra outro disponível: guarda a diferença como ajuste."""
    c = obter_cartao(con, cartao_id)
    c.ajuste_limite = 0
    calculado = limite_disponivel(con, c)
    with con:
        con.execute("UPDATE cartoes SET ajuste_limite = ? WHERE id = ?", (disponivel_no_banco - calculado, cartao_id))


# ---------------------------------------------------------------- resumos

def em_aberto(con: sqlite3.Connection, c: Cartao, hoje: str | None = None) -> int:
    """Tudo o que ainda vai ser cobrado (de todos os donos), menos o que já foi pago."""
    atual = mes_atual() if hoje is None else mes_de(hoje)
    lista = parcelas(con, "0000-01", "9999-12", c.id, fixo_ate=fatura_aberta(c, hoje))
    por_mes: dict[str, int] = {}
    for p in lista:
        por_mes[p.mes] = por_mes.get(p.mes, 0) + p.valor
    total = 0
    for mes, valor in por_mes.items():
        if mes < somar_meses(atual, -1):  # faturas antigas sem pagamento registrado não travam o limite
            continue
        total += max(0, valor - pago_na_fatura(con, c.id, mes))
    return total


def limite_disponivel(con: sqlite3.Connection, c: Cartao, hoje: str | None = None) -> int:
    return c.limite - em_aberto(con, c, hoje) + c.ajuste_limite


def divida_felipe(con: sqlite3.Connection, a_partir: str | None = None) -> int:
    """Sua parte de tudo o que vence deste mês em diante (todos os cartões), menos o já pago deste mês."""
    mes = a_partir or mes_atual()
    total = 0
    for c in listar_cartoes(con, incluir_inativos=True):
        lista = parcelas(con, mes, "9999-12", c.id, fixo_ate=mes)
        total += sum(p.valor for p in lista if p.pessoa_id is None and p.mes >= mes)
        f = fatura(con, c.id, mes)
        total -= f.parte_felipe_paga
        total -= fatura(con, c.id, somar_meses(mes, 1)).credito_anterior  # pagou a mais: abate a próxima
    return total


def parceladas_ativas(con: sqlite3.Connection, a_partir: str | None = None) -> tuple[int, int]:
    """(quantas compras parceladas suas ainda têm parcela, quanto falta delas)."""
    mes = a_partir or mes_atual()
    lista = [p for p in parcelas(con, mes, "9999-12", fixo_ate=mes)
             if p.pessoa_id is None and p.total > 1 and p.mes >= mes]
    return len({p.compra_id for p in lista}), sum(p.valor for p in lista)


def assinaturas(con: sqlite3.Connection) -> list[tuple[Compra, int]]:
    """Compras fixas ainda ativas com o valor deste mês."""
    mes = mes_atual()
    saida = []
    for c in listar_compras(con):
        if c.fixo and (c.mes_fim is None or c.mes_fim >= mes):
            valor = sum(p.valor for p in parcelas(con, mes, mes, compras=[c]))
            saida.append((c, valor or c.valor))
    return saida


def resumo_mes(con: sqlite3.Connection, mes: str) -> dict:
    fs = faturas_do_mes(con, mes)
    return {
        "total": sum(max(0, f.total) for f in fs),
        "parte_felipe": sum(f.parte_felipe for f in fs),
        "dos_outros": sum(f.dos_outros for f in fs),
        "falta": sum(f.falta for f in fs),
        "faturas": fs,
    }


def itens_balanco(con: sqlite3.Connection, mes: str):
    """A sua parte de cada fatura do mês, como itens do balanço (data = vencimento).

    Se a fatura foi paga em parte, vira dois itens: o que já conta como realizado e o que falta.
    """
    from lastro import lancamentos as lanc
    itens = []
    for f in faturas_do_mes(con, mes):
        parte = f.parte_felipe
        if parte <= 0:
            continue
        paga = min(parte, f.parte_felipe_paga)
        base = dict(tipo="despesa", descricao=f"Fatura {f.cartao.nome}", data=f.vencimento,
                    origem="fatura_resumo", origem_id=f.cartao.id)
        if paga > 0:
            itens.append(lanc.Item(None, valor=paga, efetivado=True, **base))
        if parte - paga > 0:
            itens.append(lanc.Item(None, valor=parte - paga, efetivado=False, **base))
    return itens


def itens_por_categoria(con: sqlite3.Connection, mes: str):
    """Sua parte de cada parcela do mês, com a categoria (para o Orçamento; não usar no balanço)."""
    from lastro import lancamentos as lanc
    saida = []
    for f in faturas_do_mes(con, mes):
        paga = f.situacao() == "Paga"
        for p in f.itens:
            if p.pessoa_id is None and p.categoria_id:
                saida.append(lanc.Item(None, "despesa", p.descricao, p.valor, f.vencimento, paga,
                                       categoria_id=p.categoria_id, origem="cartao_categoria"))
    return saida


def itens_do_mes_com_cartoes(con: sqlite3.Connection, mes: str):
    """Lançamentos do mês + a sua parte das faturas (os pagamentos de fatura ficam só no extrato da conta)."""
    from lastro import dividas
    from lastro import lancamentos as lanc
    return ([i for i in lanc.itens_do_mes(con, mes) if i.origem != "fatura"] + itens_balanco(con, mes)
            + dividas.itens_previstos(con, mes))


def dias_ate(data: str, hoje: str | None = None) -> int:
    return (date.fromisoformat(data) - date.fromisoformat(hoje or hoje_iso())).days
