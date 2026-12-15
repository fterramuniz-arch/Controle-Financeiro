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
    # 2: lançamentos, repetições, transferências, conferências, orçamento
    """
    CREATE TABLE regras (
        id INTEGER PRIMARY KEY,
        tipo TEXT NOT NULL CHECK (tipo IN ('despesa', 'receita')),
        descricao TEXT NOT NULL,
        valor INTEGER NOT NULL,
        dia INTEGER NOT NULL CHECK (dia BETWEEN 1 AND 31),
        categoria_id INTEGER REFERENCES categorias(id),
        conta_id INTEGER REFERENCES contas(id),
        mes_inicio TEXT NOT NULL,
        mes_fim TEXT,
        estimar INTEGER NOT NULL DEFAULT 0,
        obs TEXT NOT NULL DEFAULT ''
    );

    CREATE TABLE lancamentos (
        id INTEGER PRIMARY KEY,
        tipo TEXT NOT NULL CHECK (tipo IN ('despesa', 'receita')),
        descricao TEXT NOT NULL,
        valor INTEGER NOT NULL CHECK (valor >= 0),
        data TEXT NOT NULL,
        efetivado INTEGER NOT NULL DEFAULT 0,
        conta_id INTEGER REFERENCES contas(id),
        categoria_id INTEGER REFERENCES categorias(id),
        obs TEXT NOT NULL DEFAULT '',
        fora_balanco INTEGER NOT NULL DEFAULT 0,
        regra_id INTEGER REFERENCES regras(id),
        regra_mes TEXT,
        ignorado INTEGER NOT NULL DEFAULT 0,
        grupo TEXT,
        parcela INTEGER,
        parcelas INTEGER,
        criado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
        alterado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
    );
    CREATE INDEX idx_lanc_data ON lancamentos(data);
    CREATE INDEX idx_lanc_conta ON lancamentos(conta_id);
    CREATE INDEX idx_lanc_regra ON lancamentos(regra_id, regra_mes);
    CREATE INDEX idx_lanc_grupo ON lancamentos(grupo);

    CREATE TABLE transferencias (
        id INTEGER PRIMARY KEY,
        de_conta_id INTEGER NOT NULL REFERENCES contas(id),
        para_conta_id INTEGER NOT NULL REFERENCES contas(id),
        valor INTEGER NOT NULL CHECK (valor > 0),
        data TEXT NOT NULL,
        obs TEXT NOT NULL DEFAULT '',
        criado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
    );

    CREATE TABLE conferencias (
        id INTEGER PRIMARY KEY,
        conta_id INTEGER NOT NULL REFERENCES contas(id),
        data TEXT NOT NULL,
        saldo_banco INTEGER NOT NULL,
        diferenca INTEGER NOT NULL,
        lancamento_id INTEGER REFERENCES lancamentos(id) ON DELETE SET NULL,
        criado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
    );

    CREATE TABLE historico (
        id INTEGER PRIMARY KEY,
        lancamento_id INTEGER,
        quando TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
        acao TEXT NOT NULL,
        detalhe TEXT NOT NULL DEFAULT ''
    );

    CREATE TABLE regras_categoria (
        id INTEGER PRIMARY KEY,
        palavra TEXT NOT NULL UNIQUE COLLATE NOCASE,
        categoria_id INTEGER NOT NULL REFERENCES categorias(id)
    );

    CREATE TABLE orcamento_limites (
        id INTEGER PRIMARY KEY,
        categoria_id INTEGER NOT NULL REFERENCES categorias(id),
        mes_inicio TEXT NOT NULL,
        valor INTEGER NOT NULL,
        so_este_mes INTEGER NOT NULL DEFAULT 0,
        UNIQUE (categoria_id, mes_inicio, so_este_mes)
    );

    CREATE TABLE orcamento_acumula (
        categoria_id INTEGER PRIMARY KEY REFERENCES categorias(id),
        acumula INTEGER NOT NULL DEFAULT 0
    );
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
