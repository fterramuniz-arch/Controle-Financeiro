"""Banco de dados SQLite do Lastro.

Cada mudança na estrutura vira uma "migração" numerada. Ao abrir, o app
aplica só as que ainda faltam, sem apagar nada do que já foi lançado.
"""

import sqlite3
from pathlib import Path

from lastro.config import caminho_banco

MIGRACOES: list[str] = [
    # 1: configurações, contas e categorias
    """
    CREATE TABLE configuracoes (
        chave TEXT PRIMARY KEY,
        valor TEXT NOT NULL
    );

    CREATE TABLE contas (
        id INTEGER PRIMARY KEY,
        nome TEXT NOT NULL,
        tipo TEXT NOT NULL CHECK (tipo IN ('corrente', 'poupanca', 'digital', 'dinheiro')),
        banco TEXT NOT NULL DEFAULT '',
        cor TEXT NOT NULL DEFAULT '#2563eb',
        saldo_inicial INTEGER NOT NULL DEFAULT 0,
        data_saldo_inicial TEXT NOT NULL,
        no_disponivel INTEGER NOT NULL DEFAULT 1,
        ativa INTEGER NOT NULL DEFAULT 1,
        criada_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
    );

    CREATE TABLE categorias (
        id INTEGER PRIMARY KEY,
        nome TEXT NOT NULL,
        tipo TEXT NOT NULL CHECK (tipo IN ('despesa', 'receita', 'ajuste')),
        icone TEXT NOT NULL DEFAULT 'LABEL_ROUNDED',
        cor TEXT NOT NULL DEFAULT '#64748b',
        pai_id INTEGER REFERENCES categorias(id),
        chave_sistema TEXT UNIQUE,
        arquivada INTEGER NOT NULL DEFAULT 0,
        ordem INTEGER NOT NULL DEFAULT 0
    );
    CREATE INDEX idx_categorias_pai ON categorias(pai_id);
    """,
]


def conectar(caminho: Path | str | None = None) -> sqlite3.Connection:
    con = sqlite3.connect(str(caminho or caminho_banco()))
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    migrar(con)
    return con


def migrar(con: sqlite3.Connection) -> None:
    versao = con.execute("PRAGMA user_version").fetchone()[0]
    for numero, sql in enumerate(MIGRACOES[versao:], start=versao + 1):
        with con:
            con.executescript(sql)
            con.execute(f"PRAGMA user_version = {numero}")
    if versao == 0:
        from lastro.dados.categorias_iniciais import criar_categorias_iniciais
        criar_categorias_iniciais(con)


def ler_config(con: sqlite3.Connection, chave: str, padrao: str = "") -> str:
    linha = con.execute("SELECT valor FROM configuracoes WHERE chave = ?", (chave,)).fetchone()
    return linha["valor"] if linha else padrao


def gravar_config(con: sqlite3.Connection, chave: str, valor: str) -> None:
    with con:
        con.execute(
            "INSERT INTO configuracoes (chave, valor) VALUES (?, ?) "
            "ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor",
            (chave, valor),
        )
