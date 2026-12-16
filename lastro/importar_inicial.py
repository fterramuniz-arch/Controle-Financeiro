"""Importação inicial (uma vez só) a partir de um arquivo deixado na pasta de dados do Lastro.

O arquivo `importar_emprestimos.json` não vai para o GitHub: o Claude coloca direto no computador.
Ao abrir, o app importa, guarda um recibo na configuração e renomeia o arquivo para `.importado`
(assim não importa duas vezes).

Formato:
{"versao": 1, "emprestimos": [
   {"pessoa": "Nome", "data": "2026-06-15" ou null (acordo sem data),
    "frequencia": "mensal", "obs": "",
    "parcelas": [{"vencimento": "2026-12-07", "capital": 126792, "juros": 52208}, ...]}]}
Valores em centavos. Nenhuma conta é mexida: o dinheiro saiu no passado.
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
                "INSERT INTO emprestimos (codigo, pessoa_id, valor, data, taxa, taxa_atraso, frequencia, conta_id, obs) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?)",
                (em._codigo(con, data), pessoa, max(capital, 1), data, e.get("taxa", 500),
                 e.get("taxa_atraso", em.ATRASO_PADRAO), e.get("frequencia", "mensal"),
                 (e.get("obs") or "Importado da planilha (só as parcelas em aberto)").strip())).lastrowid
            con.executemany(
                "INSERT INTO emprestimo_parcelas (emprestimo_id, numero, vencimento, capital, juros) VALUES (?, ?, ?, ?, ?)",
                [(eid, k, p["vencimento"], p["capital"], p["juros"]) for k, p in enumerate(parcelas, start=1)])
            em._evento(con, eid, "criado", data,
                       f"Importado: {len(parcelas)} parcela(s) em aberto, {brl(capital + juros)} a receber",
                       contratado=juros, carteira=capital + juros)
            n += 1
    return n


def verificar(con: sqlite3.Connection, pasta: Path | None = None) -> str | None:
    """Procura o arquivo e importa. Devolve a frase para mostrar na tela (ou None)."""
    arq = (pasta or pasta_dados()) / ARQUIVO
    if not arq.exists():
        return None
    try:
        bruto = arq.read_bytes()
        assinatura = hashlib.sha256(bruto).hexdigest()[:16]
        feitos = set(filter(None, ler_config(con, "importacoes", "").split(",")))
        if assinatura in feitos:
            arq.rename(arq.with_suffix(".importado"))
            return None
        n = importar_emprestimos(con, json.loads(bruto.decode("utf-8")))
        gravar_config(con, "importacoes", ",".join(sorted(feitos | {assinatura})))
        destino = arq.with_suffix(".importado")
        if destino.exists():
            destino.unlink()
        arq.rename(destino)
        return f"{n} empréstimo(s) importado(s). Confira em Investimentos."
    except Exception:
        logging.exception("importação inicial")
        return "Não consegui importar os empréstimos. Mande um print para o Claude."
