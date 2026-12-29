"""Importação inicial (uma vez só) a partir de arquivos deixados na pasta de dados do Lastro.

Os arquivos `importar_*.json` não vão para o GitHub: o Claude coloca direto no computador.
Ao abrir, o app importa, guarda um recibo na configuração e renomeia o arquivo para `.importado`
(assim não importa duas vezes).

Formato:
{"versao": 1, "emprestimos": [
   {"pessoa": "Nome", "data": "2026-06-15" ou null (acordo sem data),
    "frequencia": "mensal", "obs": "",
    "parcelas": [{"vencimento": "2026-12-07", "capital": 126792, "juros": 52208}, ...]}]}
Valores em centavos. Nenhuma conta é mexida: o dinheiro saiu no passado.

Faturas de cartão (compras já em andamento), no mesmo arquivo:
{"cartoes": [{"nome": "Mercado Pago", "fechamento": 11, "vencimento": 16, "limite": 4680000,
              "disponivel": 1298568, "mes_fatura": "2027-01",
              "compras": [{"descricao": "LATAM AIR", "parcela": 3, "parcelas": 4, "valor_parcela": 58221,
                           "donos": [{"pessoa": null, "valor_parcela": 38814}, {"pessoa": "Jack", "valor_parcela": 19407}],
                           "antecipadas": false, "fixo": false}]}]}
"pessoa": null = a parte do Felipe. "antecipadas": true = todas as parcelas que faltam vieram nesta fatura.

Receitas fixas (viram regra "todo mês"):
{"receitas": [{"descricao": "Salário", "valor": 513429, "dia": 30, "mes_inicio": "2026-12", "categoria": "Salário"}],
 "despesas": [mesmo formato]}

Dívidas (campos da classe Divida; "bem" opcional vira patrimônio ligado à dívida):
{"dividas": [{"nome": "Financiamento da casa", "tipo": "financiamento", "saldo_inicial": 100000, "data_saldo": "2026-12-16",
              "sistema": "sac", "taxa": 7890, "parcelas_totais": 420, "parcelas_pagas": 28, "dia": 5,
              "bem": {"nome": "Casa", "tipo": "imovel", "valor": 5910000, "data_avaliacao": "2026-12-16"}}]}

Saldos de contas que já existem (muda o saldo sem criar movimentação):
{"saldos": [{"conta": "Banco X", "saldo": 123456}]}
"""
from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
from pathlib import Path

from lastro import emprestimos as em
from lastro import pessoas as ps
from lastro.banco import gravar_config, ler_config
from lastro.config import pasta_dados
from lastro.datas import hoje_iso
from lastro.dinheiro import brl

ARQUIVO = "importar_emprestimos.json"
PADRAO = "importar_*.json"
CHAVES = {"versao", "reenvio", "emprestimos", "cartoes", "receitas", "despesas", "dividas", "contas",
          "saldos"}


OBS_SEM_DATA = "Importada da fatura (data da compra não informada)"


def importar_emprestimos(con: sqlite3.Connection, dados: dict) -> int:
    """Cria pessoas, empréstimos e parcelas em aberto. Devolve quantos empréstimos entraram."""
    n = 0
    with con:
        for e in dados["emprestimos"]:
            parcelas = sorted(e["parcelas"], key=lambda p: p["vencimento"])
            if not parcelas:
                continue
            capital = sum(p["capital"] for p in parcelas)
            juros = sum(p["juros"] for p in parcelas)
            data = e.get("data") or min(hoje_iso(), parcelas[0]["vencimento"])
            pessoa = ps.criar_rapido(con, e["pessoa"].strip())
            eid = con.execute(
                "INSERT INTO emprestimos (codigo, pessoa_id, valor, data, taxa, taxa_atraso, frequencia, conta_id, obs, "
                "forma, cheque_titular, cheque_banco) VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?)",
                (em._codigo(con, data), pessoa, max(capital, 1), data, e.get("taxa", 500),
                 e.get("taxa_atraso", em.ATRASO_PADRAO), e.get("frequencia", "mensal"),
                 (e.get("obs") or "Importado da planilha (só as parcelas em aberto)").strip(),
                 *em._validar_forma(e.get("forma", ""), e.get("cheque_titular", ""),
                                    e.get("cheque_banco", "")))).lastrowid
            con.executemany(
                "INSERT INTO emprestimo_parcelas (emprestimo_id, numero, vencimento, capital, juros) VALUES (?, ?, ?, ?, ?)",
                [(eid, k, p["vencimento"], p["capital"], p["juros"]) for k, p in enumerate(parcelas, start=1)])
            em._evento(con, eid, "criado", data,
                       f"Importado: {len(parcelas)} parcela(s) em aberto, {brl(capital + juros)} a receber",
                       contratado=juros, carteira=capital + juros)
            n += 1
    return n


def importar_cartoes(con: sqlite3.Connection, dados: dict) -> int:
    """Cria (ou reaproveita) o cartão e lança as compras em andamento. Devolve quantas compras entraram."""
    from lastro import cartoes as ct
    from lastro.datas import somar_meses
    n = 0
    for c in dados.get("cartoes", []):
        existente = con.execute("SELECT id FROM cartoes WHERE nome = ? COLLATE NOCASE", (c["nome"].strip(),)).fetchone()
        if existente:
            cid = existente[0]
            cartao = ct.obter_cartao(con, cid)
            cartao.fechamento, cartao.vencimento = c["fechamento"], c["vencimento"]
            cartao.limite = c.get("limite", cartao.limite)
            ct.salvar_cartao(con, cartao)
        else:
            cid = ct.salvar_cartao(con, ct.Cartao(None, c["nome"].strip(), c["fechamento"], c["vencimento"],
                                                  c.get("limite", 0), cor=c.get("cor", "#2563eb")))
        if c.get("zerar"):  # refaz o cartão a partir da fatura do banco
            with con:
                ids = [r[0] for r in con.execute("SELECT id FROM compras WHERE cartao_id = ?", (cid,))]
                for tabela in ("compra_donos", "compra_reajustes", "antecipacoes"):
                    con.executemany(f"DELETE FROM {tabela} WHERE compra_id = ?", [(i,) for i in ids])
                con.execute("DELETE FROM compras WHERE cartao_id = ?", (cid,))
        mes = c["mes_fatura"]
        for x in c["compras"]:
            donos = []
            for d in x.get("donos") or [{"pessoa": None, "valor_parcela": x["valor_parcela"]}]:
                pid = ps.criar_rapido(con, d["pessoa"]) if d.get("pessoa") else None
                donos.append((pid, d["valor_parcela"] * (x["parcelas"] or 1)))
            obs = OBS_SEM_DATA
            if x.get("fixo"):
                compra = ct.Compra(None, cid, x["descricao"], f"{mes}-01", x["valor_parcela"], 0, mes_primeira=mes,
                                   obs=obs, donos=donos)
                ct.salvar_compra(con, compra)
            else:
                total = x["valor_parcela"] * x["parcelas"]
                primeira = somar_meses(mes, -(x["parcela"] - 1))
                compra = ct.Compra(None, cid, x["descricao"], f"{primeira}-01", total, x["parcelas"],
                                   tipo=x.get("tipo", "compra"), parcela_inicial=x["parcela"],
                                   mes_primeira=primeira, obs=obs, donos=donos)
                compra_id = ct.salvar_compra(con, compra)
                if x.get("antecipadas") and x["parcela"] < x["parcelas"]:
                    with con:
                        con.execute("INSERT INTO antecipacoes (compra_id, a_partir, mes, desconto, passar_pessoa) "
                                    "VALUES (?, ?, ?, 0, 0)", (compra_id, x["parcela"] + 1, mes))
            n += 1
        for x in c.get("cancelar", []):
            # compra cancelada inteira no banco: as parcelas a partir de "a_partir" deixam de existir
            r = con.execute("SELECT id FROM compras WHERE cartao_id = ? AND descricao = ? AND valor = ? "
                            "AND mes_primeira = ? AND cancelada_mes IS NULL",
                            (cid, x["descricao"], x["valor"], x["mes_primeira"])).fetchall()
            if len(r) != 1:
                raise ValueError(f"Não achei uma única compra para cancelar: {x['descricao']}")
            with con:
                con.execute("UPDATE compras SET cancelada_mes = ? WHERE id = ?", (x["a_partir"], r[0][0]))
            n += 1
        for pg in c.get("pagamentos", []):
            r = con.execute("SELECT id FROM contas WHERE nome = ? COLLATE NOCASE", (pg["conta"],)).fetchone()
            if r is None:
                raise ValueError(f"Conta não encontrada: {pg['conta']}")
            ct.pagar(con, cid, pg["mes"], [ct.LinhaPagamento(pg["valor"], conta_id=r[0])], pg["data"],
                     "Importado da fatura do banco")
        if c.get("disponivel") is not None:
            ct.corrigir_limite(con, cid, c["disponivel"])
    return n


def importar_receitas(con: sqlite3.Connection, dados: dict) -> int:
    """Cria as receitas fixas como regras "todo mês" (provisionadas). Devolve quantas entraram."""
    from lastro import lancamentos as lanc
    from lastro.datas import data_no_mes
    n = 0
    fixos = [("receita", r) for r in dados.get("receitas", [])] + [("despesa", r) for r in dados.get("despesas", [])]
    for tipo, r in fixos:
        cat = con.execute("SELECT id FROM categorias WHERE nome = ? COLLATE NOCASE AND tipo = ?",
                          (r.get("categoria") or "", tipo)).fetchone()
        lanc.criar_repeticao(con, lanc.Item(None, tipo, r["descricao"], r["valor"],
                                            data_no_mes(r["mes_inicio"], r["dia"]),
                                            categoria_id=cat[0] if cat else None))
        n += 1
    return n


def importar_contas(con: sqlite3.Connection, dados: dict) -> int:
    """Cria contas bancárias (pula se já existe uma com o mesmo nome)."""
    from lastro import contas as cs
    n = 0
    for c in dados.get("contas", []):
        existe = con.execute("SELECT id FROM contas WHERE nome = ? COLLATE NOCASE", (c["nome"],)).fetchone()
        if existe:
            if c.get("saldo_hoje") is not None:  # acerta pelo banco (ajuste fora do balanço)
                cs.conferir(con, existe[0], c["saldo_hoje"], c.get("data") or hoje_iso())
                n += 1
            continue
        cs.salvar(con, cs.Conta(None, c["nome"], c.get("tipo", "corrente"), c.get("banco", c["nome"]),
                                c.get("cor", "#2563eb"), c["saldo_inicial"], c["data_saldo_inicial"]))
        n += 1
    return n


def importar_saldos(con: sqlite3.Connection, dados: dict) -> int:
    """Edita o saldo das contas sem criar movimentação. Se faltar alguma conta, não mexe em nenhuma."""
    from lastro import contas as cs
    ids = []
    for x in dados.get("saldos", []):
        r = con.execute("SELECT id FROM contas WHERE nome = ? COLLATE NOCASE", (x["conta"],)).fetchone()
        if r is None:
            raise ValueError(f"Conta não encontrada: {x['conta']}")
        ids.append((r[0], x["saldo"]))
    for conta_id, valor in ids:
        cs.editar_saldo(con, conta_id, valor)
    return len(ids)


def importar_dividas(con: sqlite3.Connection, dados: dict) -> int:
    """Cria dívidas (financiamento, consórcio...) e o bem ligado, se vier. Devolve quantas entraram."""
    from lastro import dividas as dv
    from lastro import patrimonio as pt
    n = 0
    for x in dados.get("dividas", []):
        campos = {k: v for k, v in x.items() if k not in ("bem", "conta", "saldo_banco")}
        if x.get("conta"):
            r = con.execute("SELECT id FROM contas WHERE nome = ? COLLATE NOCASE", (x["conta"],)).fetchone()
            campos["conta_id"] = r[0] if r else None
        d = dv.Divida(None, **campos)
        did = dv.salvar(con, d)
        if x.get("saldo_banco") is not None:  # o saldo que o banco mostra vale mais que o calculado
            dv.corrigir_saldo(con, did, x["saldo_banco"], d.data_saldo)
        b = x.get("bem")
        if b:
            pt.salvar_bem(con, pt.Bem(None, b["nome"], b["tipo"], b["valor"], b["data_avaliacao"],
                                      b.get("depreciacao", 0), did, obs=b.get("obs", "")))
        n += 1
    return n


def verificar(con: sqlite3.Connection, pasta: Path | None = None) -> str | None:
    """Procura o arquivo e importa. Devolve a frase para mostrar na tela (ou None)."""
    frases = []
    for arq in sorted((pasta or pasta_dados()).glob(PADRAO)):
        try:
            bruto = arq.read_bytes()
            assinatura = hashlib.sha256(bruto).hexdigest()[:16]
            feitos = set(filter(None, ler_config(con, "importacoes", "").split(",")))
            if assinatura not in feitos:
                dados = json.loads(bruto.decode("utf-8"))
                novas = set(dados) - CHAVES
                if novas:  # arquivo feito para uma versão mais nova: não marca como importado
                    frases.append(f"O arquivo {arq.name} precisa de uma versão mais nova do Lastro. "
                                  "Faça o Pull no GitHub Desktop e abra de novo")
                    continue
                n_emp = importar_emprestimos(con, dados) if dados.get("emprestimos") else 0
                n_cta = importar_contas(con, dados) if dados.get("contas") else 0
                n_cmp = importar_cartoes(con, dados) if dados.get("cartoes") else 0
                n_div = importar_dividas(con, dados) if dados.get("dividas") else 0
                n_rec = importar_receitas(con, dados) if dados.get("receitas") or dados.get("despesas") else 0
                n_sal = importar_saldos(con, dados) if dados.get("saldos") else 0  # por último: é o saldo final
                gravar_config(con, "importacoes", ",".join(sorted(feitos | {assinatura})))
                if n_emp:
                    frases.append(f"{n_emp} empréstimo(s) importado(s)")
                if n_cta:
                    frases.append(f"{n_cta} conta(s) criada(s) ou acertada(s)")
                if n_sal:
                    frases.append(f"{n_sal} saldo(s) de conta alterado(s)")
                if n_div:
                    frases.append(f"{n_div} dívida(s) importada(s)")
                if n_rec:
                    frases.append(f"{n_rec} lançamento(s) fixo(s) importado(s)")
                if n_cmp:
                    frases.append(f"{n_cmp} compra(s) de cartão importada(s) ou ajustada(s)")
            destino = arq.with_suffix(".importado")
            if destino.exists():
                destino.unlink()
            arq.rename(destino)
        except Exception:
            logging.exception("importação inicial: %s", arq.name)
            return f"Não consegui importar {arq.name}. Mande um print para o Claude."
    return (" e ".join(frases) + ". Confira no app.") if frases else None
