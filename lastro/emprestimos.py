"""Investimentos: empréstimos com juros que o Felipe faz para outras pessoas.

Regras (combinadas com o Felipe):
- 1 parcela em até 31 dias = taxa redonda sobre o valor (5% de 1.000 = 1.050).
- Mais de 1 parcela, ou prazo maior = "tabela de cheque" (desconto comercial simples):
  cada parcela vale P × (1 − taxa/30 × dias até o vencimento); P é o menor valor em reais inteiros
  cuja soma dá pelo menos o valor emprestado. Juros contratados = total − valor emprestado.
- Contratado conta no dia do empréstimo; Recebido conta quando a pessoa paga.
- Atraso: juros simples (taxa de atraso/30 × dias) sobre o saldo, arredondado para cima ao real.
  Na hora do recebimento o atraso vira juros da parcela (entra em Contratado e Recebido nessa data).
- Ordem do pagamento: juros (com o atraso) primeiro, depois o capital. Pagou a mais = juros extra.
- Patrimônio: tudo o que falta receber (capital + juros contratados).
- Corrigir valor (digitado errado) vale desde o dia do empréstimo; não é desconto nem renegociação.
- Toda ação vira um evento na linha do tempo e pode ser desfeita (a última de cada empréstimo).
"""
from __future__ import annotations

import json
import math
import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta
from fractions import Fraction

from lastro.datas import br, data_no_mes, hoje_iso, mes_atual, somar_meses
from lastro.dinheiro import brl

FREQUENCIAS = {"mensal": "Mensal", "quinzenal": "Quinzenal", "semanal": "Semanal", "personalizada": "Personalizada"}
FORMAS = {"cheque": "Cheque", "promissoria": "Nota promissória", "outro": "Outro / sem garantia"}
TAXA_PADRAO = 500        # 5,00% ao mês (guardado em centésimos de %)
ATRASO_PADRAO = 500


# ---------------------------------------------------------------- contas

def _d(iso: str) -> date:
    return date.fromisoformat(iso[:10])


def dias_entre(inicio: str, fim: str) -> int:
    return (_d(fim) - _d(inicio)).days


def para_cima_real(centavos) -> int:
    """Arredonda para cima até o real inteiro (aceita Fraction)."""
    return int(math.ceil(Fraction(centavos) / 100)) * 100


def taxa_texto(taxa: int) -> str:
    return (f"{taxa / 100:.2f}".rstrip("0").rstrip(".") + "%").replace(".", ",")


def para_taxa(texto: str) -> int:
    """'5' / '5,5' / '5%' -> 500 / 550."""
    t = (texto or "").replace("%", "").replace(",", ".").strip()
    try:
        v = round(float(t) * 100)
    except ValueError as ex:
        raise ValueError("Taxa inválida.") from ex
    if not 0 <= v <= 5000:
        raise ValueError("A taxa precisa estar entre 0% e 50% ao mês.")
    return v


def vencimentos_sugeridos(primeiro: str, n: int, frequencia: str = "mensal") -> list[str]:
    """Datas das parcelas a partir da primeira (mensal mantém o mesmo dia do mês)."""
    if n < 1:
        return []
    d0 = _d(primeiro)
    if frequencia == "quinzenal":
        return [(d0 + timedelta(days=15 * k)).isoformat() for k in range(n)]
    if frequencia == "semanal":
        return [(d0 + timedelta(days=7 * k)).isoformat() for k in range(n)]
    return [data_no_mes(somar_meses(primeiro[:7], k), d0.day) for k in range(n)]


@dataclass
class LinhaCalculo:
    vencimento: str
    dias: int
    valor: int          # parcela (centavos)
    liquido: int        # quanto ela "vale hoje" pela tabela de cheque
    capital: int
    juros: int


def calcular(capital: int, data: str, vencimentos: list[str], taxa: int,
             parcela_combinada: int | None = None) -> list[LinhaCalculo]:
    """Monta as parcelas. Sem parcela combinada, usa a regra do Felipe (5% redondo ou tabela de cheque)."""
    if capital <= 0:
        raise ValueError("O valor emprestado precisa ser maior que zero.")
    if not vencimentos:
        raise ValueError("Informe pelo menos um vencimento.")
    vencs = sorted(vencimentos)
    dias = [dias_entre(data, v) for v in vencs]
    if any(x <= 0 for x in dias):
        raise ValueError("Os vencimentos precisam ser depois da data do empréstimo.")
    por_dia = Fraction(taxa, 10000 * 30)
    fatores = [1 - por_dia * x for x in dias]
    if any(f <= 0 for f in fatores):
        raise ValueError("Prazo longo demais para essa taxa (a tabela de cheque não fecha).")
    if parcela_combinada:
        p = parcela_combinada
        if p * len(vencs) < capital:
            raise ValueError("As parcelas combinadas não chegam nem ao valor emprestado.")
    elif len(vencs) == 1 and dias[0] <= 31:
        p = para_cima_real(Fraction(capital * (10000 + taxa), 10000))
    else:
        p = para_cima_real(Fraction(capital) / sum(fatores))
    liquidos = [p * f for f in fatores]
    soma = sum(liquidos)
    capitais = [int(capital * lq / soma) for lq in liquidos]
    capitais[-1] += capital - sum(capitais)
    return [LinhaCalculo(v, x, p, int(lq), c, p - c) for v, x, lq, c in zip(vencs, dias, liquidos, capitais)]


def simular(capital: int, data: str, primeiro: str, taxa: int, ate: int = 10,
            frequencia: str = "mensal") -> list[tuple[int, int, int, int]]:
    """Simulador compacto: (nº de parcelas, valor da parcela, total, juros) de 1x até `ate`x."""
    saida = []
    for n in range(1, ate + 1):
        try:
            linhas = calcular(capital, data, vencimentos_sugeridos(primeiro, n, frequencia), taxa)
        except ValueError:
            break
        total = sum(x.valor for x in linhas)
        saida.append((n, linhas[0].valor, total, total - capital))
    return saida


# ---------------------------------------------------------------- dados

@dataclass
class Emprestimo:
    id: int
    codigo: str
    pessoa_id: int
    pessoa: str
    valor: int
    data: str
    taxa: int
    taxa_atraso: int
    frequencia: str
    conta_id: int | None
    situacao: str
    origem_id: int | None
    obs: str
    forma: str = ""
    cheque_titular: str = ""
    cheque_banco: str = ""

    @property
    def forma_texto(self) -> str:
        """Ex.: "Cheque de João (Itaú)", "Nota promissória" ou "" quando não foi informado."""
        if self.forma == "cheque":
            txt = "Cheque" + (f" de {self.cheque_titular}" if self.cheque_titular else "")
            return txt + (f" ({self.cheque_banco})" if self.cheque_banco else "")
        return FORMAS.get(self.forma, "")


@dataclass
class Parcela:
    id: int
    emprestimo_id: int
    numero: int
    total_parcelas: int
    vencimento: str
    capital: int
    juros: int
    pago_capital: int
    pago_juros: int
    desde: str | None
    situacao: str
    quitada_em: str | None

    @property
    def valor(self) -> int:
        return self.capital + self.juros

    @property
    def pago(self) -> int:
        return self.pago_capital + self.pago_juros

    @property
    def saldo(self) -> int:
        return max(0, self.valor - self.pago) if self.situacao == "aberta" else 0

    @property
    def aberta(self) -> bool:
        return self.situacao == "aberta"

    def dias_atraso(self, hoje: str | None = None) -> int:
        h = hoje or hoje_iso()
        if not self.aberta or h <= self.vencimento:
            return 0
        return dias_entre(self.vencimento, h)


def _emp(r) -> Emprestimo:
    return Emprestimo(r["id"], r["codigo"], r["pessoa_id"], r["pessoa"], r["valor"], r["data"], r["taxa"],
                      r["taxa_atraso"], r["frequencia"], r["conta_id"], r["situacao"], r["origem_id"], r["obs"],
                      r["forma"], r["cheque_titular"], r["cheque_banco"])


def _validar_forma(forma: str, titular: str, banco: str) -> tuple[str, str, str]:
    """Cheque pede o nome de quem é o cheque; nas outras formas os dados do cheque ficam vazios."""
    if forma and forma not in FORMAS:
        raise ValueError("Forma do empréstimo inválida.")
    if forma != "cheque":
        return forma, "", ""
    if not (titular or "").strip():
        raise ValueError("Informe de quem é o cheque.")
    return forma, titular.strip(), (banco or "").strip()


_SQL_EMP = ("SELECT e.*, COALESCE(NULLIF(p.apelido, ''), p.nome) AS pessoa FROM emprestimos e "
            "JOIN pessoas p ON p.id = e.pessoa_id")


def obter(con: sqlite3.Connection, emprestimo_id: int) -> Emprestimo:
    r = con.execute(_SQL_EMP + " WHERE e.id = ?", (emprestimo_id,)).fetchone()
    if r is None:
        raise ValueError("Empréstimo não encontrado.")
    return _emp(r)


def listar(con: sqlite3.Connection, pessoa_id: int | None = None, so_ativos: bool = False) -> list[Emprestimo]:
    sql, args = _SQL_EMP + " WHERE 1=1", []
    if pessoa_id:
        sql += " AND e.pessoa_id = ?"
        args.append(pessoa_id)
    if so_ativos:
        sql += " AND e.situacao = 'ativo'"
    return [_emp(r) for r in con.execute(sql + " ORDER BY e.data DESC, e.id DESC", args)]


def parcelas(con: sqlite3.Connection, emprestimo_id: int | None = None, mes: str | None = None,
             so_abertas: bool = False) -> list[Parcela]:
    sql = ("SELECT pa.*, (SELECT count(*) FROM emprestimo_parcelas x WHERE x.emprestimo_id = pa.emprestimo_id) AS n "
           "FROM emprestimo_parcelas pa JOIN emprestimos e ON e.id = pa.emprestimo_id WHERE 1=1")
    args: list = []
    if emprestimo_id:
        sql += " AND pa.emprestimo_id = ?"
        args.append(emprestimo_id)
    if mes:
        sql += " AND substr(pa.vencimento, 1, 7) = ?"
        args.append(mes)
    if so_abertas:
        sql += " AND pa.situacao = 'aberta'"
    return [Parcela(r["id"], r["emprestimo_id"], r["numero"], r["n"], r["vencimento"], r["capital"], r["juros"],
                    r["pago_capital"], r["pago_juros"], r["desde"], r["situacao"], r["quitada_em"])
            for r in con.execute(sql + " ORDER BY pa.vencimento, pa.numero", args)]


def obter_parcela(con: sqlite3.Connection, parcela_id: int) -> Parcela:
    r = con.execute("SELECT emprestimo_id FROM emprestimo_parcelas WHERE id = ?", (parcela_id,)).fetchone()
    if r is None:
        raise ValueError("Parcela não encontrada.")
    return next(p for p in parcelas(con, r[0]) if p.id == parcela_id)


def saldo_emprestimo(con: sqlite3.Connection, emprestimo_id: int) -> int:
    return sum(p.saldo for p in parcelas(con, emprestimo_id))


# ---------------------------------------------------------------- atraso e devido

def atraso(p: Parcela, taxa_atraso: int, data: str | None = None) -> int:
    """Juros de atraso até a data (para o saldo virar um valor redondo em reais)."""
    h = data or hoje_iso()
    inicio = max(p.vencimento, p.desde or p.vencimento)
    if not p.aberta or h <= inicio or p.saldo <= 0:
        return 0
    exato = Fraction(p.saldo) * Fraction(taxa_atraso, 10000 * 30) * dias_entre(inicio, h)
    return para_cima_real(p.saldo + exato) - p.saldo


def devido(con: sqlite3.Connection, parcela_id: int, data: str | None = None) -> int:
    p = obter_parcela(con, parcela_id)
    e = obter(con, p.emprestimo_id)
    return p.saldo + atraso(p, e.taxa_atraso, data)


# ---------------------------------------------------------------- eventos (linha do tempo + desfazer)

def _foto(con, emprestimo_id: int) -> dict:
    e = con.execute("SELECT situacao FROM emprestimos WHERE id = ?", (emprestimo_id,)).fetchone()
    ps = [dict(r) for r in con.execute("SELECT * FROM emprestimo_parcelas WHERE emprestimo_id = ?", (emprestimo_id,))]
    return {"situacao": e["situacao"], "parcelas": ps}


def _evento(con, emprestimo_id: int, tipo: str, data: str, descricao: str, antes: dict | None = None,
            **campos) -> int:
    cols = ["emprestimo_id", "tipo", "data", "descricao", "antes"] + list(campos)
    vals = [emprestimo_id, tipo, data, descricao, json.dumps(antes or {})] + list(campos.values())
    return con.execute(f"INSERT INTO emprestimo_eventos ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                       vals).lastrowid


def eventos(con: sqlite3.Connection, emprestimo_id: int) -> list[sqlite3.Row]:
    return con.execute("SELECT * FROM emprestimo_eventos WHERE emprestimo_id = ? ORDER BY id DESC",
                       (emprestimo_id,)).fetchall()


def ultimo_evento(con: sqlite3.Connection, emprestimo_id: int) -> sqlite3.Row | None:
    # trocar a pessoa não conta: não mexe em valores e se corrige ligando de novo
    return con.execute("SELECT * FROM emprestimo_eventos WHERE emprestimo_id = ? AND desfeito = 0 "
                       "AND tipo NOT IN ('criado', 'pessoa') ORDER BY id DESC LIMIT 1", (emprestimo_id,)).fetchone()


def _atualizar_situacao(con, emprestimo_id: int) -> None:
    abertas = con.execute("SELECT count(*) FROM emprestimo_parcelas WHERE emprestimo_id = ? AND situacao = 'aberta'",
                          (emprestimo_id,)).fetchone()[0]
    atual = con.execute("SELECT situacao FROM emprestimos WHERE id = ?", (emprestimo_id,)).fetchone()[0]
    if atual in ("ativo", "quitado"):
        con.execute("UPDATE emprestimos SET situacao = ? WHERE id = ?",
                    ("ativo" if abertas else "quitado", emprestimo_id))


def desfazer_ultimo(con: sqlite3.Connection, emprestimo_id: int) -> str:
    """Volta a última ação (recebimento, prorrogação...) como se não tivesse acontecido."""
    ev = ultimo_evento(con, emprestimo_id)
    if ev is None:
        raise ValueError("Não há nada para desfazer nesse empréstimo.")
    antes = json.loads(ev["antes"] or "{}")
    if antes.get("novo_emprestimo") and ultimo_evento(con, antes["novo_emprestimo"]):
        raise ValueError("O empréstimo novo da renegociação já tem recebimentos ou ações. Desfaça esses primeiro.")
    with con:
        con.execute("DELETE FROM lancamentos WHERE origem IN ('emprestimo', 'emprestimo_juros') AND origem_id = ?",
                    (ev["id"],))
        if antes.get("novo_emprestimo"):
            _apagar(con, antes["novo_emprestimo"])
        if "valor" in antes:  # correção do valor emprestado
            _gravar_valor(con, emprestimo_id, antes["valor"])
        if "parcelas" in antes:
            con.execute("DELETE FROM emprestimo_parcelas WHERE emprestimo_id = ?", (emprestimo_id,))
            for p in antes["parcelas"]:
                cols = list(p)
                con.execute(f"INSERT INTO emprestimo_parcelas ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                            [p[c] for c in cols])
            con.execute("UPDATE emprestimos SET situacao = ? WHERE id = ?", (antes["situacao"], emprestimo_id))
        con.execute("UPDATE emprestimo_eventos SET desfeito = 1 WHERE id = ?", (ev["id"],))
    return ev["descricao"]


def _apagar(con, emprestimo_id: int) -> None:
    ids = [r[0] for r in con.execute("SELECT id FROM emprestimo_eventos WHERE emprestimo_id = ?", (emprestimo_id,))]
    for i in ids:
        con.execute("DELETE FROM lancamentos WHERE origem IN ('emprestimo', 'emprestimo_juros') AND origem_id = ?",
                    (i,))
    con.execute("DELETE FROM emprestimos WHERE id = ?", (emprestimo_id,))


def teve_acoes(con: sqlite3.Connection, emprestimo_id: int) -> bool:
    """Já teve recebimento, prorrogação...? (corrigir o valor ou trocar a pessoa não conta)."""
    return con.execute("SELECT 1 FROM emprestimo_eventos WHERE emprestimo_id = ? AND desfeito = 0 AND tipo NOT IN "
                       "('criado', 'pessoa', 'correcao') LIMIT 1", (emprestimo_id,)).fetchone() is not None


def excluir(con: sqlite3.Connection, emprestimo_id: int) -> None:
    """Apaga um empréstimo lançado errado (só se ainda não teve nenhuma ação depois de criado)."""
    if teve_acoes(con, emprestimo_id):
        raise ValueError("Esse empréstimo já tem recebimentos ou ações. Desfaça primeiro, uma por uma.")
    if obter(con, emprestimo_id).origem_id:
        raise ValueError("Esse empréstimo nasceu de uma renegociação. Para voltar atrás, use Desfazer no "
                         "empréstimo original.")
    with con:
        _apagar(con, emprestimo_id)


# ---------------------------------------------------------------- criar

def _codigo(con, data: str) -> str:
    ano = data[:4]
    n = con.execute("SELECT count(*) FROM emprestimos WHERE codigo LIKE ?", (f"EMP-{ano}-%",)).fetchone()[0]
    while True:
        n += 1
        cod = f"EMP-{ano}-{n:03d}"
        if not con.execute("SELECT 1 FROM emprestimos WHERE codigo = ?", (cod,)).fetchone():
            return cod


def _nome(con, pessoa_id: int) -> str:
    r = con.execute("SELECT COALESCE(NULLIF(apelido, ''), nome) FROM pessoas WHERE id = ?", (pessoa_id,)).fetchone()
    if r is None:
        raise ValueError("Escolha a pessoa.")
    return r[0]


def _categoria_juros(con) -> int | None:
    r = con.execute("SELECT id FROM categorias WHERE chave_sistema = 'juros_investimentos'").fetchone()
    return r[0] if r else None


def criar(con: sqlite3.Connection, pessoa_id: int, valor: int, data: str, vencimentos: list[str], taxa: int,
          conta_id: int | None, parcela_combinada: int | None = None, taxa_atraso: int = ATRASO_PADRAO,
          frequencia: str = "mensal", obs: str = "", forma: str = "", cheque_titular: str = "",
          cheque_banco: str = "") -> int:
    """Empresta: sai da conta (não é despesa) e os juros contam como Contratado nesse dia."""
    from lastro import lancamentos as lanc
    nome = _nome(con, pessoa_id)
    forma, cheque_titular, cheque_banco = _validar_forma(forma, cheque_titular, cheque_banco)
    linhas = calcular(valor, data, vencimentos, taxa, parcela_combinada)
    juros = sum(x.juros for x in linhas)
    with con:
        eid = con.execute(
            "INSERT INTO emprestimos (codigo, pessoa_id, valor, data, taxa, taxa_atraso, frequencia, conta_id, obs, "
            "forma, cheque_titular, cheque_banco) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (_codigo(con, data), pessoa_id, valor, data, taxa, taxa_atraso, frequencia, conta_id, obs.strip(),
             forma, cheque_titular, cheque_banco)
        ).lastrowid
        con.executemany("INSERT INTO emprestimo_parcelas (emprestimo_id, numero, vencimento, capital, juros) "
                        "VALUES (?, ?, ?, ?, ?)",
                        [(eid, k, x.vencimento, x.capital, x.juros) for k, x in enumerate(linhas, start=1)])
        cod = con.execute("SELECT codigo FROM emprestimos WHERE id = ?", (eid,)).fetchone()[0]
        ev = _evento(con, eid, "criado", data, f"Emprestou {brl(valor)} em {len(linhas)}x de {brl(linhas[0].valor)}",
                     contratado=juros, carteira=valor + juros, conta_id=conta_id)
        if conta_id:
            lanc.criar_movimento(con, "despesa", f"Empréstimo {cod} · {nome}", valor, data, conta_id,
                                 "emprestimo", ev)
    return eid


# ---------------------------------------------------------------- receber

def receber(con: sqlite3.Connection, parcela_id: int, valor: int, data: str, conta_id: int | None,
            encerrar: bool = False) -> int:
    """Recebimento de uma parcela (inteiro, parcial ou a mais).
    encerrar=True: a parcela fecha com o valor recebido, sem saldo restante (ex.: cheque que compensou dias depois).
    O que faltou é dispensado nesta ordem: atraso (nem chega a contar), juros da parcela (saem do Contratado),
    e só então capital (sai da carteira)."""
    from lastro import lancamentos as lanc
    if valor <= 0:
        raise ValueError("O valor precisa ser maior que zero.")
    if not conta_id:
        raise ValueError("Escolha em qual conta o dinheiro entrou.")
    p = obter_parcela(con, parcela_id)
    if not p.aberta:
        raise ValueError("Essa parcela já está fechada.")
    e = obter(con, p.emprestimo_id)
    antes = _foto(con, e.id)
    atr = atraso(p, e.taxa_atraso, data)
    falta_capital = p.capital - p.pago_capital
    faltou = max(0, p.juros + atr - p.pago_juros + falta_capital - valor) if encerrar else 0
    atr_dispensado = min(faltou, atr)
    juros_dispensados = min(faltou - atr_dispensado, p.juros - p.pago_juros)
    capital_dispensado = faltou - atr_dispensado - juros_dispensados
    atr -= atr_dispensado
    juros_total = p.juros + atr - juros_dispensados     # o atraso vira juros da parcela
    falta_juros = juros_total - p.pago_juros
    falta_capital -= capital_dispensado
    para_juros = min(valor, falta_juros)
    para_capital = min(valor - para_juros, falta_capital)
    extra = valor - para_juros - para_capital
    quitou = para_juros == falta_juros and para_capital == falta_capital
    tardio = data > p.vencimento
    with con:
        con.execute("UPDATE emprestimo_parcelas SET juros = ?, pago_juros = ?, pago_capital = ?, desde = ?, "
                    "situacao = ?, quitada_em = ? WHERE id = ?",
                    (juros_total + extra, p.pago_juros + para_juros + extra, p.pago_capital + para_capital,
                     data if tardio and not quitou else p.desde, "paga" if quitou else "aberta",
                     data if quitou else None, parcela_id))
        _atualizar_situacao(con, e.id)
        partes = []
        if atr:
            partes.append(f"atraso {brl(atr)}")
        if extra:
            partes.append(f"a mais {brl(extra)}")
        if faltou:
            partes.append(f"encerrada sem saldo, dispensou {brl(faltou)}")
        desc = (f"Recebeu {brl(valor)} da parcela {p.numero}/{p.total_parcelas}" +
                (f" ({', '.join(partes)})" if partes else "") + ("" if quitou else " · parcial"))
        ev = _evento(con, e.id, "recebimento", data, desc, antes, contratado=atr + extra - juros_dispensados,
                     recebido_juros=para_juros + extra, recebido_capital=para_capital, atraso=atr, extra=extra,
                     carteira=atr - juros_dispensados - capital_dispensado - (para_juros + para_capital),
                     parcela_id=parcela_id, conta_id=conta_id)
        if para_capital:
            lanc.criar_movimento(con, "receita", f"Empréstimo {e.codigo} · {e.pessoa} (devolução)", para_capital,
                                 data, conta_id, "emprestimo", ev)
        if para_juros + extra:
            lanc.criar_movimento(con, "receita", f"Juros {e.codigo} · {e.pessoa}", para_juros + extra, data,
                                 conta_id, "emprestimo_juros", ev, categoria_id=_categoria_juros(con),
                                 fora_balanco=False)
    return ev


# ---------------------------------------------------------------- antecipar, prorrogar, renegociar, perdoar

def calcular_antecipacao(con: sqlite3.Connection, emprestimo_id: int, quantas: int, taxa_desconto: int,
                         data: str | None = None) -> tuple[list[Parcela], int, int]:
    """Próximas `quantas` parcelas futuras trazidas para hoje pela tabela de cheque.
    Devolve (parcelas, valor a receber hoje, juros que você deixa de ganhar)."""
    h = data or hoje_iso()
    futuras = [p for p in parcelas(con, emprestimo_id, so_abertas=True) if p.vencimento > h]
    if quantas < 1 or quantas > len(futuras):
        raise ValueError(f"Dá para antecipar de 1 a {len(futuras)} parcela(s).")
    escolhidas = futuras[:quantas]
    por_dia = Fraction(taxa_desconto, 10000 * 30)
    hoje_vale = sum(Fraction(p.saldo) * (1 - por_dia * dias_entre(h, p.vencimento)) for p in escolhidas)
    valor = int(math.ceil(hoje_vale / 100)) * 100 if hoje_vale > 0 else 0
    return escolhidas, valor, sum(p.saldo for p in escolhidas) - valor


def antecipar(con: sqlite3.Connection, emprestimo_id: int, quantas: int, taxa_desconto: int, data: str,
              conta_id: int | None, valor_combinado: int | None = None) -> int:
    """A pessoa paga parcelas futuras agora, com desconto. O desconto reduz o Contratado (e o patrimônio)."""
    from lastro import lancamentos as lanc
    if not conta_id:
        raise ValueError("Escolha em qual conta o dinheiro entrou.")
    escolhidas, valor, _ = calcular_antecipacao(con, emprestimo_id, quantas, taxa_desconto, data)
    if valor_combinado:
        valor = valor_combinado
    saldo = sum(p.saldo for p in escolhidas)
    if valor > saldo:
        raise ValueError("Na antecipação o valor não pode passar do que falta dessas parcelas.")
    e = obter(con, emprestimo_id)
    antes = _foto(con, emprestimo_id)
    capital = sum(p.capital - p.pago_capital for p in escolhidas)
    rec_capital = min(valor, capital)
    rec_juros = valor - rec_capital
    renuncia = saldo - valor
    with con:
        for p in escolhidas:
            con.execute("UPDATE emprestimo_parcelas SET situacao = 'antecipada', quitada_em = ? WHERE id = ?",
                        (data, p.id))
        _atualizar_situacao(con, emprestimo_id)
        nums = ", ".join(str(p.numero) for p in escolhidas)
        ev = _evento(con, emprestimo_id, "antecipacao", data,
                     f"Antecipou parcela(s) {nums}: recebeu {brl(valor)} (desconto {brl(renuncia)})", antes,
                     contratado=-renuncia, recebido_juros=rec_juros, recebido_capital=rec_capital,
                     carteira=-saldo, conta_id=conta_id)
        if rec_capital:
            lanc.criar_movimento(con, "receita", f"Empréstimo {e.codigo} · {e.pessoa} (antecipação)", rec_capital,
                                 data, conta_id, "emprestimo", ev)
        if rec_juros:
            lanc.criar_movimento(con, "receita", f"Juros {e.codigo} · {e.pessoa} (antecipação)", rec_juros, data,
                                 conta_id, "emprestimo_juros", ev, categoria_id=_categoria_juros(con),
                                 fora_balanco=False)
    return ev


def juros_prorrogacao(p: Parcela, taxa: int, nova_data: str) -> int:
    """1 mês (mesmo dia do mês seguinte) = taxa redonda; outros prazos = taxa/30 × dias."""
    if nova_data <= p.vencimento:
        raise ValueError("A nova data precisa ser depois do vencimento atual.")
    um_mes = data_no_mes(somar_meses(p.vencimento[:7], 1), _d(p.vencimento).day)
    if nova_data == um_mes:
        return para_cima_real(Fraction(p.saldo * taxa, 10000))
    return para_cima_real(Fraction(p.saldo * taxa, 10000 * 30) * dias_entre(p.vencimento, nova_data))


def prorrogar(con: sqlite3.Connection, parcela_id: int, nova_data: str, modo: str, data: str | None = None,
              conta_id: int | None = None, juros: int | None = None) -> int:
    """modo: 'agora' (paga os juros hoje), 'incorporar' (juros entram na parcela) ou 'sem' (sem juros)."""
    from lastro import lancamentos as lanc
    p = obter_parcela(con, parcela_id)
    if not p.aberta:
        raise ValueError("Essa parcela já está fechada.")
    e = obter(con, p.emprestimo_id)
    h = data or hoje_iso()
    j = 0 if modo == "sem" else (juros if juros is not None else juros_prorrogacao(p, e.taxa, nova_data))
    if modo == "agora" and not conta_id:
        raise ValueError("Escolha em qual conta os juros entraram.")
    antes = _foto(con, e.id)
    with con:
        novos_juros = p.juros + (j if modo == "incorporar" else 0)
        con.execute("UPDATE emprestimo_parcelas SET vencimento = ?, juros = ?, desde = NULL WHERE id = ?",
                    (nova_data, novos_juros, parcela_id))
        texto = {"agora": f"juros de {brl(j)} pagos agora", "incorporar": f"juros de {brl(j)} somados à parcela",
                 "sem": "sem juros"}[modo]
        ev = _evento(con, e.id, "prorrogacao", h,
                     f"Prorrogou a parcela {p.numero}/{p.total_parcelas} de {br(p.vencimento)} para {br(nova_data)} "
                     f"({texto})", antes, contratado=j, recebido_juros=j if modo == "agora" else 0,
                     carteira=j if modo == "incorporar" else 0, parcela_id=parcela_id, conta_id=conta_id)
        if modo == "agora" and j:
            lanc.criar_movimento(con, "receita", f"Juros {e.codigo} · {e.pessoa} (prorrogação)", j, h, conta_id,
                                 "emprestimo_juros", ev, categoria_id=_categoria_juros(con), fora_balanco=False)
    return ev


def saldo_para_renegociar(con: sqlite3.Connection, emprestimo_id: int, data: str | None = None) -> tuple[int, int, int]:
    """(saldo das parcelas em aberto, atraso até a data, capital ainda não devolvido)."""
    e = obter(con, emprestimo_id)
    abertas = parcelas(con, emprestimo_id, so_abertas=True)
    return (sum(p.saldo for p in abertas), sum(atraso(p, e.taxa_atraso, data) for p in abertas),
            sum(p.capital - p.pago_capital for p in abertas))


def renegociar(con: sqlite3.Connection, emprestimo_id: int, data: str, vencimentos: list[str], taxa: int,
               parcela_combinada: int | None = None, frequencia: str = "mensal", obs: str = "") -> int:
    """Junta o que falta (com o atraso) num cronograma novo. Contratado nesse dia = atraso + acréscimo.
    Os juros antigos, o atraso e os novos só contam como Recebido quando forem pagos (juros antes do capital)."""
    e = obter(con, emprestimo_id)
    if e.situacao != "ativo":
        raise ValueError("Só dá para renegociar um empréstimo em aberto.")
    saldo, atr, capital = saldo_para_renegociar(con, emprestimo_id, data)
    if saldo <= 0:
        raise ValueError("Não há saldo para renegociar.")
    base = saldo + atr
    linhas = calcular(base, data, vencimentos, taxa, parcela_combinada)
    total = sum(x.valor for x in linhas)
    acrescimo = total - base
    # juros primeiro: as primeiras parcelas carregam os juros, o capital fica para o fim
    sobra = total - capital
    divisao = []
    for x in linhas:
        j = min(x.valor, sobra)
        sobra -= j
        divisao.append((x.vencimento, x.valor - j, j))
    antes = _foto(con, emprestimo_id)
    with con:
        novo = con.execute(
            "INSERT INTO emprestimos (codigo, pessoa_id, valor, data, taxa, taxa_atraso, frequencia, conta_id, "
            "origem_id, obs, forma, cheque_titular, cheque_banco) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (_codigo(con, data), e.pessoa_id, capital, data, taxa, e.taxa_atraso, frequencia, e.conta_id,
             emprestimo_id, obs.strip() or f"Renegociação de {e.codigo}", e.forma, e.cheque_titular,
             e.cheque_banco)).lastrowid
        con.executemany("INSERT INTO emprestimo_parcelas (emprestimo_id, numero, vencimento, capital, juros) "
                        "VALUES (?, ?, ?, ?, ?)", [(novo, k, v, c, j) for k, (v, c, j) in enumerate(divisao, start=1)])
        _evento(con, novo, "criado", data,
                f"Renegociação de {e.codigo}: {len(linhas)}x de {brl(linhas[0].valor)} (acréscimo {brl(acrescimo)})",
                contratado=0, carteira=total)
        con.execute("UPDATE emprestimo_parcelas SET situacao = 'renegociada' WHERE emprestimo_id = ? AND "
                    "situacao = 'aberta'", (emprestimo_id,))
        con.execute("UPDATE emprestimos SET situacao = 'renegociado' WHERE id = ?", (emprestimo_id,))
        antes["novo_emprestimo"] = novo
        novo_cod = con.execute("SELECT codigo FROM emprestimos WHERE id = ?", (novo,)).fetchone()[0]
        _evento(con, emprestimo_id, "renegociacao", data,
                f"Renegociou {brl(saldo)} + atraso {brl(atr)} + acréscimo {brl(acrescimo)} em {len(linhas)}x "
                f"(novo {novo_cod})", antes, contratado=atr + acrescimo, carteira=-saldo, atraso=atr)
    return novo


def perdoar(con: sqlite3.Connection, emprestimo_id: int, data: str, obs: str = "") -> int:
    """Perdoa o que falta: os juros não recebidos saem do Contratado e tudo sai do patrimônio."""
    abertas = parcelas(con, emprestimo_id, so_abertas=True)
    if not abertas:
        raise ValueError("Não há saldo para perdoar.")
    saldo = sum(p.saldo for p in abertas)
    juros = sum(max(0, p.juros - p.pago_juros) for p in abertas)
    antes = _foto(con, emprestimo_id)
    with con:
        con.execute("UPDATE emprestimo_parcelas SET situacao = 'perdoada', quitada_em = ? WHERE emprestimo_id = ? "
                    "AND situacao = 'aberta'", (data, emprestimo_id))
        con.execute("UPDATE emprestimos SET situacao = 'perdoado' WHERE id = ?", (emprestimo_id,))
        ev = _evento(con, emprestimo_id, "perdao", data,
                     f"Perdoou {brl(saldo)} ({brl(juros)} de juros e {brl(saldo - juros)} de capital)"
                     + (f" · {obs.strip()}" if obs.strip() else ""), antes, contratado=-juros, carteira=-saldo)
    return ev


def editar(con: sqlite3.Connection, emprestimo_id: int, taxa_atraso: int, obs: str, conta_id: int | None,
           forma: str | None = None, cheque_titular: str = "", cheque_banco: str = "") -> None:
    """forma=None mantém a forma atual (cheque, promissória...)."""
    if forma is None:
        e = obter(con, emprestimo_id)
        forma, cheque_titular, cheque_banco = e.forma, e.cheque_titular, e.cheque_banco
    forma, cheque_titular, cheque_banco = _validar_forma(forma, cheque_titular, cheque_banco)
    with con:
        con.execute("UPDATE emprestimos SET taxa_atraso = ?, obs = ?, conta_id = ?, forma = ?, cheque_titular = ?, "
                    "cheque_banco = ? WHERE id = ?",
                    (taxa_atraso, obs.strip(), conta_id, forma, cheque_titular, cheque_banco, emprestimo_id))


def parcela_pela_regra(con: sqlite3.Connection, emprestimo_id: int, valor: int) -> int | None:
    """Quanto fica cada parcela pela taxa se o valor emprestado for `valor`. None quando as parcelas atuais não
    seguem a regra (parcela combinada, importada) ou já houve recebimento, prorrogação etc.: aí não se recalcula."""
    e = obter(con, emprestimo_id)
    ps = parcelas(con, emprestimo_id)
    if e.origem_id or teve_acoes(con, emprestimo_id) or any(not p.aberta for p in ps):
        return None
    vencs = [p.vencimento for p in ps]
    try:
        if [x.valor for x in calcular(e.valor, e.data, vencs, e.taxa)] != [p.valor for p in ps]:
            return None
        return calcular(valor, e.data, vencs, e.taxa)[0].valor
    except ValueError:
        return None


def _gravar_valor(con, emprestimo_id: int, valor: int) -> None:
    """Muda o valor emprestado e a saída que ele gerou na conta."""
    con.execute("UPDATE emprestimos SET valor = ? WHERE id = ?", (valor, emprestimo_id))
    con.execute("UPDATE lancamentos SET valor = ?, alterado_em = datetime('now', 'localtime') "
                "WHERE origem = 'emprestimo' AND origem_id = "
                "(SELECT id FROM emprestimo_eventos WHERE emprestimo_id = ? AND tipo = 'criado')",
                (valor, emprestimo_id))


def _repartir_capital(abertas: list[Parcela], novos: dict[int, int], capital: int) -> dict[int, int]:
    """Divide o capital entre as parcelas em aberto, mexendo o mínimo e respeitando o que já foi pago."""
    antigo = sum(p.capital for p in abertas)
    pisos = {p.id: p.pago_capital for p in abertas}
    tetos = {p.id: novos[p.id] - p.pago_juros for p in abertas}
    partes = {p.id: min(max(p.capital * capital // antigo if antigo else 0, pisos[p.id]), tetos[p.id])
              for p in abertas}
    for p in reversed(abertas):
        falta = capital - sum(partes.values())
        partes[p.id] = min(max(partes[p.id] + falta, pisos[p.id]), tetos[p.id])
    return partes


def corrigir_valor(con: sqlite3.Connection, emprestimo_id: int, valores: dict[int, int],
                   valor: int | None = None) -> int:
    """Corrige valores digitados errado: `valores` = {parcela em aberto: valor certo}, `valor` = valor emprestado.
    Vale desde o dia do empréstimo: a diferença entra no Contratado e na carteira daquela data. As datas, os
    recebimentos e as parcelas já fechadas não mudam. Dá para desfazer."""
    e = obter(con, emprestimo_id)
    abertas = parcelas(con, emprestimo_id, so_abertas=True)
    if e.situacao != "ativo" or not abertas:
        raise ValueError("Esse empréstimo não tem parcela em aberto para corrigir.")
    if set(valores) - {p.id for p in abertas}:
        raise ValueError("Essa parcela já está fechada. Para corrigir, desfaça o recebimento primeiro.")
    valor = e.valor if valor is None else valor
    if valor <= 0:
        raise ValueError("O valor emprestado precisa ser maior que zero.")
    if valor != e.valor and e.origem_id:
        raise ValueError("Esse empréstimo nasceu de uma renegociação: só dá para corrigir o valor das parcelas.")
    novos = {p.id: valores.get(p.id, p.valor) for p in abertas}
    mudou = [p for p in abertas if novos[p.id] != p.valor]
    if not mudou and valor == e.valor:
        raise ValueError("Nenhum valor mudou.")
    for p in mudou:
        if novos[p.id] <= p.pago or novos[p.id] <= 0:
            raise ValueError(f"A parcela {p.numero} precisa ser maior que {brl(p.pago)}, que já foi recebido."
                             if p.pago else "O valor da parcela precisa ser maior que zero.")
    capital = sum(p.capital for p in abertas) + valor - e.valor
    if capital < sum(p.pago_capital for p in abertas):
        raise ValueError("O valor emprestado ficou menor do que a pessoa já devolveu.")
    if capital > sum(novos[p.id] - p.pago_juros for p in abertas):
        raise ValueError("Com esses valores você receberia menos do que emprestou. Se foi um desconto, use Perdoar.")
    partes = _repartir_capital(abertas, novos, capital)
    dif_total = sum(novos[p.id] - p.valor for p in abertas)
    antes = _foto(con, emprestimo_id)
    textos = []
    if valor != e.valor:
        antes["valor"] = e.valor
        textos.append(f"emprestado de {brl(e.valor)} para {brl(valor)}")
    if len(mudou) == 1:
        p = mudou[0]
        textos.append(f"parcela {p.numero}/{p.total_parcelas} de {brl(p.valor)} para {brl(novos[p.id])}")
    elif mudou and len({p.valor for p in mudou}) == 1 and len({novos[p.id] for p in mudou}) == 1:
        textos.append(f"{len(mudou)} parcelas de {brl(mudou[0].valor)} para {brl(novos[mudou[0].id])}")
    elif mudou:
        textos.append(f"{len(mudou)} parcelas, total de {brl(sum(p.valor for p in mudou))} para "
                      f"{brl(sum(novos[p.id] for p in mudou))}")
    with con:
        con.executemany("UPDATE emprestimo_parcelas SET capital = ?, juros = ? WHERE id = ?",
                        [(partes[p.id], novos[p.id] - partes[p.id], p.id) for p in abertas])
        if valor != e.valor:
            _gravar_valor(con, emprestimo_id, valor)
        return _evento(con, emprestimo_id, "correcao", e.data, "Corrigiu: " + "; ".join(textos), antes,
                       contratado=dif_total - (valor - e.valor), carteira=dif_total)


def _com_renegociacoes(con: sqlite3.Connection, ids: list[int]) -> list[int]:
    """Os empréstimos pedidos + os que nasceram deles ou deram origem a eles numa renegociação."""
    todos = set(ids)
    while True:
        marcas = ", ".join("?" * len(todos))
        ligados = {r[0] for r in con.execute(
            f"SELECT id FROM emprestimos WHERE origem_id IN ({marcas}) UNION "
            f"SELECT origem_id FROM emprestimos WHERE origem_id IS NOT NULL AND id IN ({marcas})",
            [*todos, *todos])}
        if ligados <= todos:
            return sorted(todos)
        todos |= ligados


def trocar_pessoa(con: sqlite3.Connection, ids: list[int], pessoa_id: int, titular: str = "") -> int:
    """Liga os empréstimos à pessoa que está devendo (ex.: cheque da firma entregue pelo dono).
    titular = nome no cheque, usado só nos empréstimos que ainda não têm a forma informada.
    Valores, datas e saldos não mudam. Devolve quantos empréstimos mudaram de pessoa."""
    if not ids:
        raise ValueError("Marque pelo menos um empréstimo.")
    novo, titular = _nome(con, pessoa_id), titular.strip()
    n = 0
    with con:
        for e in [obter(con, i) for i in _com_renegociacoes(con, ids)]:
            if e.pessoa_id == pessoa_id:
                continue
            con.execute("UPDATE emprestimos SET pessoa_id = ? WHERE id = ?", (pessoa_id, e.id))
            if titular and not e.forma:
                con.execute("UPDATE emprestimos SET forma = 'cheque', cheque_titular = ? WHERE id = ?",
                            (titular, e.id))
            # os lançamentos na conta levam o nome da pessoa na descrição
            con.execute("UPDATE lancamentos SET descricao = replace(descricao, ?, ?) "
                        "WHERE origem IN ('emprestimo', 'emprestimo_juros') AND origem_id IN "
                        "(SELECT id FROM emprestimo_eventos WHERE emprestimo_id = ?)",
                        (f"{e.codigo} · {e.pessoa}", f"{e.codigo} · {novo}", e.id))
            _evento(con, e.id, "pessoa", hoje_iso(), f"Passou de {e.pessoa} para {novo}")
            n += 1
    if not n:
        raise ValueError(f"Já está no nome de {novo}.")
    return n


# ---------------------------------------------------------------- números para telas, painel e patrimônio

def _soma_eventos(con, campo: str, mes_ini: str, mes_fim: str) -> int:
    return con.execute(f"SELECT COALESCE(sum({campo}), 0) FROM emprestimo_eventos WHERE desfeito = 0 AND "
                       "substr(data, 1, 7) BETWEEN ? AND ?", (mes_ini, mes_fim)).fetchone()[0]


def juros_contratados(con: sqlite3.Connection, mes: str, ate: str | None = None) -> int:
    return _soma_eventos(con, "contratado", mes, ate or mes)


def juros_recebidos(con: sqlite3.Connection, mes: str, ate: str | None = None) -> int:
    return _soma_eventos(con, "recebido_juros", mes, ate or mes)


def recebido_no_mes(con: sqlite3.Connection, mes: str) -> int:
    return _soma_eventos(con, "recebido_juros", mes, mes) + _soma_eventos(con, "recebido_capital", mes, mes)


def juros_recebido_planejado(con: sqlite3.Connection, mes: str) -> int:
    """Juros planejados: os que já entraram no mês + os das parcelas do mês que ainda faltam receber."""
    return juros_recebidos(con, mes) + sum(max(0, p.juros - p.pago_juros)
                                           for p in parcelas(con, mes=mes, so_abertas=True))


def falta_no_mes(con: sqlite3.Connection, mes: str) -> int:
    """Saldo das parcelas em aberto que vencem no mês."""
    return sum(p.saldo for p in parcelas(con, mes=mes, so_abertas=True))


def previsto_no_mes(con: sqlite3.Connection, mes: str) -> int:
    """O que já entrou no mês + o que ainda falta das parcelas do mês (assim previsto = recebido + falta)."""
    return recebido_no_mes(con, mes) + falta_no_mes(con, mes)


def carteira(con: sqlite3.Connection) -> int:
    """Tudo o que falta receber hoje (capital + juros contratados), sem o atraso."""
    return sum(p.saldo for p in parcelas(con, so_abertas=True))


def carteira_no_fim_do_mes(con: sqlite3.Connection, mes: str) -> int:
    return con.execute("SELECT COALESCE(sum(carteira), 0) FROM emprestimo_eventos WHERE desfeito = 0 AND "
                       "substr(data, 1, 7) <= ?", (mes,)).fetchone()[0]


def emprestimos_do_mes(con: sqlite3.Connection, mes: str) -> list[Emprestimo]:
    """Empréstimos feitos no mês. Ficam de fora as renegociações (não saiu dinheiro novo) e os acordos antigos
    importados sem juros, que entraram com a data da importação e não com a data em que o dinheiro saiu."""
    antigos = {r[0] for r in con.execute("SELECT emprestimo_id FROM emprestimo_eventos WHERE tipo = 'criado' AND "
                                         "descricao LIKE 'Importado:%' AND contratado = 0")}
    return [e for e in listar(con) if e.data[:7] == mes and not e.origem_id and e.id not in antigos]


def emprestado_no_mes(con: sqlite3.Connection, mes: str) -> int:
    return sum(e.valor for e in emprestimos_do_mes(con, mes))


@dataclass
class ItemMes:
    """Uma linha da lista que abre ao clicar numa caixinha do mês."""
    emprestimo_id: int
    pessoa: str
    codigo: str
    data: str
    descricao: str
    valor: int
    juros: int = 0


@dataclass
class ResumoMes:
    emprestados: list[ItemMes]
    recebidos: list[ItemMes]
    prorrogados: list[ItemMes]      # valor = o que faltava da parcela; juros = os da prorrogação
    descontos: list[ItemMes]        # perdões, descontos de antecipação e parcelas encerradas sem saldo


def resumo_mes(con: sqlite3.Connection, mes: str) -> ResumoMes:
    """O que aconteceu no mês, pela data de cada ação."""
    emps = {e.id: e for e in listar(con)}
    juros_novos = {r[0]: r[1] for r in con.execute(
        "SELECT emprestimo_id, sum(contratado) FROM emprestimo_eventos WHERE tipo IN ('criado', 'correcao') "
        "AND desfeito = 0 GROUP BY emprestimo_id")}
    r = ResumoMes([ItemMes(e.id, e.pessoa, e.codigo, e.data, f"juros contratados {brl(juros_novos.get(e.id, 0))}",
                           e.valor, juros_novos.get(e.id, 0)) for e in emprestimos_do_mes(con, mes)], [], [], [])
    for ev in con.execute("SELECT * FROM emprestimo_eventos WHERE desfeito = 0 AND substr(data, 1, 7) = ? "
                          "AND tipo IN ('recebimento', 'antecipacao', 'perdao', 'prorrogacao') ORDER BY data, id", (mes,)):
        e = emps[ev["emprestimo_id"]]

        def item(valor: int, juros: int = 0) -> ItemMes:
            return ItemMes(e.id, e.pessoa, e.codigo, ev["data"], ev["descricao"], valor, juros)
        entrou = ev["recebido_juros"] + ev["recebido_capital"]
        if ev["tipo"] == "prorrogacao":
            antes = next(p for p in json.loads(ev["antes"])["parcelas"] if p["id"] == ev["parcela_id"])
            r.prorrogados.append(item(antes["capital"] + antes["juros"] - antes["pago_capital"] - antes["pago_juros"],
                                      ev["contratado"]))
            continue
        if entrou:
            r.recebidos.append(item(entrou, ev["recebido_juros"]))
        # o que saiu da carteira sem virar dinheiro
        desconto = ev["atraso"] - ev["carteira"] - (entrou - ev["extra"])
        if desconto > 0:
            r.descontos.append(item(desconto))
    return r


def em_atraso(con: sqlite3.Connection, hoje: str | None = None) -> list[Parcela]:
    h = hoje or hoje_iso()
    return [p for p in parcelas(con, so_abertas=True) if p.vencimento < h]


def por_pessoa(con: sqlite3.Connection) -> list[tuple[int, str, int, int]]:
    """(pessoa_id, nome, quanto falta receber, nº de empréstimos ativos), do maior para o menor."""
    tot: dict[int, list] = {}
    for e in listar(con, so_ativos=True):
        s = saldo_emprestimo(con, e.id)
        x = tot.setdefault(e.pessoa_id, [e.pessoa, 0, 0])
        x[1] += s
        x[2] += 1
    return sorted(((k, v[0], v[1], v[2]) for k, v in tot.items()), key=lambda r: -r[2])


@dataclass
class Pontualidade:
    pagas: int
    em_dia: int
    atraso_medio: float
    em_atraso_agora: int

    @property
    def texto(self) -> str:
        if not self.pagas and not self.em_atraso_agora:
            return "Primeiro empréstimo: sem histórico ainda."
        partes = [f"{self.em_dia} de {self.pagas} parcela(s) pagas em dia"] if self.pagas else []
        if self.pagas > self.em_dia:
            partes.append(f"atraso médio de {self.atraso_medio:.0f} dia(s)")
        if self.em_atraso_agora:
            partes.append(f"{self.em_atraso_agora} atrasada(s) agora")
        return " · ".join(partes) + "."


def pontualidade(con: sqlite3.Connection, pessoa_id: int, hoje: str | None = None) -> Pontualidade:
    pagas = em_dia = 0
    atrasos = []
    agora = 0
    h = hoje or hoje_iso()
    for e in listar(con, pessoa_id):
        for p in parcelas(con, e.id):
            if p.situacao in ("paga", "antecipada") and p.quitada_em:
                pagas += 1
                d = dias_entre(p.vencimento, p.quitada_em)
                if d <= 0:
                    em_dia += 1
                else:
                    atrasos.append(d)
            elif p.aberta and p.vencimento < h:
                agora += 1
    return Pontualidade(pagas, em_dia, sum(atrasos) / len(atrasos) if atrasos else 0.0, agora)


def deve_total(con: sqlite3.Connection, pessoa_id: int) -> int:
    return sum(saldo_emprestimo(con, e.id) for e in listar(con, pessoa_id, so_ativos=True))


def concentracao(con: sqlite3.Connection) -> list[tuple[str, int, float]]:
    """Quanto da carteira está com cada pessoa (nome, valor, %)."""
    lista = por_pessoa(con)
    total = sum(x[2] for x in lista) or 1
    return [(nome, v, v / total) for _, nome, v, _ in lista]


def serie_12m(con: sqlite3.Connection, ate: str | None = None) -> list[dict]:
    """Últimos 12 meses: previsto x recebido, juros contratado x recebido, carteira no fim do mês."""
    fim = ate or mes_atual()
    saida = []
    for k in range(11, -1, -1):
        m = somar_meses(fim, -k)
        saida.append({"mes": m, "previsto": previsto_no_mes(con, m), "recebido": recebido_no_mes(con, m),
                      "contratado": juros_contratados(con, m), "juros_recebidos": juros_recebidos(con, m),
                      "carteira": carteira_no_fim_do_mes(con, m)})
    return saida


# ---------------------------------------------------------------- textos para WhatsApp

def texto_acordo(con: sqlite3.Connection, emprestimo_id: int, marcar_novo: bool = True,
                 hoje: str | None = None) -> str:
    """Mensagem amigável: todas as parcelas em aberto da pessoa, por data; as deste empréstimo marcadas "Novo".
    Parcela vencida aparece com o valor de hoje (já com o atraso)."""
    e = obter(con, emprestimo_id)
    h = hoje or hoje_iso()
    taxas = {x.id: x.taxa_atraso for x in listar(con, e.pessoa_id)}
    abertas = [p for x in taxas for p in parcelas(con, x, so_abertas=True) if p.saldo > 0]
    abertas.sort(key=lambda p: (p.vencimento, p.emprestimo_id != emprestimo_id, p.numero))
    linhas = ["Então ficamos assim:"]
    for p in abertas:
        valor = p.saldo + atraso(p, taxas[p.emprestimo_id], h)
        extra = " (em atraso)" if p.dias_atraso(h) > 0 else ""
        if marcar_novo and p.emprestimo_id == emprestimo_id:
            extra += " Novo"
        linhas.append(f"{br(p.vencimento)} - {brl(valor)}{extra}")
    return "\n".join(linhas)


def situacao_parcela(p: Parcela, hoje: str | None = None) -> str:
    h = hoje or hoje_iso()
    if p.situacao == "paga":
        return "Paga"
    if p.situacao == "antecipada":
        return "Antecipada"
    if p.situacao == "perdoada":
        return "Perdoada"
    if p.situacao == "renegociada":
        return "Renegociada"
    if p.vencimento < h:
        return "Atrasada"
    if p.vencimento == h:
        return "Vence hoje"
    return "Parcial" if p.pago else "A receber"
