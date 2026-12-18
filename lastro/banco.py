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
    # 3 - Passo 6: cartões, pessoas, compras, faturas e importação
    """
    ALTER TABLE lancamentos ADD COLUMN origem TEXT;
    ALTER TABLE lancamentos ADD COLUMN origem_id INTEGER;
    CREATE INDEX idx_lanc_origem ON lancamentos(origem, origem_id);

    CREATE TABLE pessoas (
        id INTEGER PRIMARY KEY,
        nome TEXT NOT NULL UNIQUE COLLATE NOCASE,
        apelido TEXT NOT NULL DEFAULT '',
        telefone TEXT NOT NULL DEFAULT '',
        saldo_inicial INTEGER NOT NULL DEFAULT 0,
        data_saldo_inicial TEXT,
        obs TEXT NOT NULL DEFAULT '',
        ativa INTEGER NOT NULL DEFAULT 1,
        criado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
    );

    CREATE TABLE cartoes (
        id INTEGER PRIMARY KEY,
        nome TEXT NOT NULL,
        final TEXT NOT NULL DEFAULT '',
        fechamento INTEGER NOT NULL CHECK (fechamento BETWEEN 1 AND 31),
        vencimento INTEGER NOT NULL CHECK (vencimento BETWEEN 1 AND 31),
        limite INTEGER NOT NULL DEFAULT 0,
        ajuste_limite INTEGER NOT NULL DEFAULT 0,
        cor TEXT NOT NULL DEFAULT '#2563eb',
        padrao INTEGER NOT NULL DEFAULT 0,
        ativo INTEGER NOT NULL DEFAULT 1,
        criado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
    );

    CREATE TABLE importacoes (
        id INTEGER PRIMARY KEY,
        cartao_id INTEGER NOT NULL REFERENCES cartoes(id),
        mes TEXT NOT NULL,
        arquivos TEXT NOT NULL DEFAULT '',
        total_banco INTEGER,
        desfeita INTEGER NOT NULL DEFAULT 0,
        quando TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
    );

    CREATE TABLE importacao_arquivos (
        hash TEXT PRIMARY KEY,
        importacao_id INTEGER NOT NULL REFERENCES importacoes(id) ON DELETE CASCADE,
        nome TEXT NOT NULL
    );

    CREATE TABLE compras (
        id INTEGER PRIMARY KEY,
        cartao_id INTEGER NOT NULL REFERENCES cartoes(id),
        tipo TEXT NOT NULL DEFAULT 'compra',
        descricao TEXT NOT NULL,
        descricao_banco TEXT NOT NULL DEFAULT '',
        data TEXT NOT NULL,
        valor INTEGER NOT NULL CHECK (valor > 0),
        parcelas INTEGER NOT NULL DEFAULT 1,
        parcela_inicial INTEGER NOT NULL DEFAULT 1,
        mes_primeira TEXT NOT NULL,
        mes_fim TEXT,
        categoria_id INTEGER REFERENCES categorias(id),
        origem_id INTEGER REFERENCES compras(id) ON DELETE CASCADE,
        cancelada_mes TEXT,
        importacao_id INTEGER REFERENCES importacoes(id) ON DELETE SET NULL,
        obs TEXT NOT NULL DEFAULT '',
        criado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
        alterado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
    );
    CREATE INDEX idx_compras_cartao ON compras(cartao_id);

    CREATE TABLE compra_donos (
        id INTEGER PRIMARY KEY,
        compra_id INTEGER NOT NULL REFERENCES compras(id) ON DELETE CASCADE,
        pessoa_id INTEGER REFERENCES pessoas(id),
        valor INTEGER NOT NULL
    );
    CREATE INDEX idx_donos_compra ON compra_donos(compra_id);

    CREATE TABLE compra_reajustes (
        id INTEGER PRIMARY KEY,
        compra_id INTEGER NOT NULL REFERENCES compras(id) ON DELETE CASCADE,
        mes_inicio TEXT NOT NULL,
        valor INTEGER NOT NULL,
        UNIQUE (compra_id, mes_inicio)
    );

    CREATE TABLE antecipacoes (
        id INTEGER PRIMARY KEY,
        compra_id INTEGER NOT NULL REFERENCES compras(id) ON DELETE CASCADE,
        a_partir INTEGER NOT NULL,
        mes TEXT NOT NULL,
        desconto INTEGER NOT NULL DEFAULT 0,
        passar_pessoa INTEGER NOT NULL DEFAULT 0,
        criado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
    );

    CREATE TABLE fatura_pagamentos (
        id INTEGER PRIMARY KEY,
        cartao_id INTEGER NOT NULL REFERENCES cartoes(id),
        mes TEXT NOT NULL,
        data TEXT NOT NULL,
        valor INTEGER NOT NULL CHECK (valor > 0),
        pessoa_id INTEGER REFERENCES pessoas(id),
        conta_id INTEGER REFERENCES contas(id),
        obs TEXT NOT NULL DEFAULT '',
        criado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
    );

    CREATE TABLE pessoa_movimentos (
        id INTEGER PRIMARY KEY,
        pessoa_id INTEGER NOT NULL REFERENCES pessoas(id),
        tipo TEXT NOT NULL,
        data TEXT NOT NULL,
        valor INTEGER NOT NULL CHECK (valor > 0),
        conta_id INTEGER REFERENCES contas(id),
        obs TEXT NOT NULL DEFAULT '',
        criado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
    );

    CREATE TABLE regras_dono (
        id INTEGER PRIMARY KEY,
        palavra TEXT NOT NULL UNIQUE COLLATE NOCASE,
        pessoa_id INTEGER REFERENCES pessoas(id)
    );

    CREATE TABLE regras_descricao (
        id INTEGER PRIMARY KEY,
        original TEXT NOT NULL UNIQUE COLLATE NOCASE,
        limpa TEXT NOT NULL
    );
    """,
    # 4: investimentos (empréstimos com juros que o Felipe faz)
    """
    ALTER TABLE pessoas ADD COLUMN cpf TEXT NOT NULL DEFAULT '';
    ALTER TABLE pessoas ADD COLUMN documento TEXT NOT NULL DEFAULT '';
    ALTER TABLE pessoas ADD COLUMN endereco TEXT NOT NULL DEFAULT '';

    CREATE TABLE emprestimos (
        id INTEGER PRIMARY KEY,
        codigo TEXT NOT NULL UNIQUE,
        pessoa_id INTEGER NOT NULL REFERENCES pessoas(id),
        valor INTEGER NOT NULL CHECK (valor > 0),
        data TEXT NOT NULL,
        taxa INTEGER NOT NULL,
        taxa_atraso INTEGER NOT NULL DEFAULT 500,
        frequencia TEXT NOT NULL DEFAULT 'mensal',
        conta_id INTEGER REFERENCES contas(id),
        situacao TEXT NOT NULL DEFAULT 'ativo',
        origem_id INTEGER REFERENCES emprestimos(id),
        obs TEXT NOT NULL DEFAULT '',
        criado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
    );
    CREATE INDEX idx_emprestimos_pessoa ON emprestimos(pessoa_id);

    CREATE TABLE emprestimo_parcelas (
        id INTEGER PRIMARY KEY,
        emprestimo_id INTEGER NOT NULL REFERENCES emprestimos(id) ON DELETE CASCADE,
        numero INTEGER NOT NULL,
        vencimento TEXT NOT NULL,
        capital INTEGER NOT NULL,
        juros INTEGER NOT NULL,
        pago_capital INTEGER NOT NULL DEFAULT 0,
        pago_juros INTEGER NOT NULL DEFAULT 0,
        desde TEXT,
        situacao TEXT NOT NULL DEFAULT 'aberta',
        quitada_em TEXT
    );
    CREATE INDEX idx_emp_parcelas ON emprestimo_parcelas(emprestimo_id);
    CREATE INDEX idx_emp_parcelas_venc ON emprestimo_parcelas(vencimento);

    CREATE TABLE emprestimo_eventos (
        id INTEGER PRIMARY KEY,
        emprestimo_id INTEGER NOT NULL REFERENCES emprestimos(id) ON DELETE CASCADE,
        tipo TEXT NOT NULL,
        data TEXT NOT NULL,
        descricao TEXT NOT NULL DEFAULT '',
        contratado INTEGER NOT NULL DEFAULT 0,
        recebido_juros INTEGER NOT NULL DEFAULT 0,
        recebido_capital INTEGER NOT NULL DEFAULT 0,
        atraso INTEGER NOT NULL DEFAULT 0,
        extra INTEGER NOT NULL DEFAULT 0,
        carteira INTEGER NOT NULL DEFAULT 0,
        parcela_id INTEGER,
        conta_id INTEGER REFERENCES contas(id),
        antes TEXT NOT NULL DEFAULT '',
        desfeito INTEGER NOT NULL DEFAULT 0,
        criado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
    );
    CREATE INDEX idx_emp_eventos ON emprestimo_eventos(emprestimo_id);
    CREATE INDEX idx_emp_eventos_data ON emprestimo_eventos(data);
    """,
    # 5: dívidas e patrimônio
    """
    CREATE TABLE dividas (
        id INTEGER PRIMARY KEY,
        nome TEXT NOT NULL,
        credor TEXT NOT NULL DEFAULT '',
        tipo TEXT NOT NULL,
        sistema TEXT NOT NULL DEFAULT 'price',
        valor_original INTEGER NOT NULL DEFAULT 0,
        data_inicio TEXT,
        saldo_inicial INTEGER NOT NULL,
        data_saldo TEXT NOT NULL,
        taxa INTEGER NOT NULL DEFAULT 0,
        parcelas_totais INTEGER NOT NULL DEFAULT 0,
        parcelas_pagas INTEGER NOT NULL DEFAULT 0,
        valor_parcela INTEGER NOT NULL DEFAULT 0,
        dia INTEGER NOT NULL DEFAULT 10,
        encargos INTEGER NOT NULL DEFAULT 0,
        entra_balanco INTEGER NOT NULL DEFAULT 1,
        conta_id INTEGER REFERENCES contas(id),
        carta INTEGER NOT NULL DEFAULT 0,
        ja_pago INTEGER NOT NULL DEFAULT 0,
        contemplado INTEGER NOT NULL DEFAULT 0,
        ativa INTEGER NOT NULL DEFAULT 1,
        obs TEXT NOT NULL DEFAULT '',
        criado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
    );

    CREATE TABLE divida_movimentos (
        id INTEGER PRIMARY KEY,
        divida_id INTEGER NOT NULL REFERENCES dividas(id) ON DELETE CASCADE,
        tipo TEXT NOT NULL,
        data TEXT NOT NULL,
        valor INTEGER NOT NULL DEFAULT 0,
        juros INTEGER NOT NULL DEFAULT 0,
        amortizacao INTEGER NOT NULL DEFAULT 0,
        encargos INTEGER NOT NULL DEFAULT 0,
        saldo INTEGER NOT NULL,
        conta_id INTEGER REFERENCES contas(id),
        obs TEXT NOT NULL DEFAULT '',
        criado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
    );
    CREATE INDEX idx_divida_mov ON divida_movimentos(divida_id, data);

    CREATE TABLE bens (
        id INTEGER PRIMARY KEY,
        nome TEXT NOT NULL,
        tipo TEXT NOT NULL,
        valor INTEGER NOT NULL,
        data_avaliacao TEXT NOT NULL,
        depreciacao INTEGER NOT NULL DEFAULT 0,
        divida_id INTEGER REFERENCES dividas(id) ON DELETE SET NULL,
        ativo INTEGER NOT NULL DEFAULT 1,
        obs TEXT NOT NULL DEFAULT ''
    );

    CREATE TABLE patrimonio_fotos (
        mes TEXT NOT NULL,
        momento TEXT NOT NULL,
        data TEXT NOT NULL,
        ativos INTEGER NOT NULL,
        passivos INTEGER NOT NULL,
        detalhe TEXT NOT NULL DEFAULT '',
        PRIMARY KEY (mes, momento)
    );
    """,
    # 6: transferência recorrente (regra todo mês, ocorrências virtuais até efetivar)
    """
    CREATE TABLE transferencia_regras (
        id INTEGER PRIMARY KEY,
        de_conta_id INTEGER NOT NULL REFERENCES contas(id),
        para_conta_id INTEGER NOT NULL REFERENCES contas(id),
        valor INTEGER NOT NULL CHECK (valor > 0),
        dia INTEGER NOT NULL,
        mes_inicio TEXT NOT NULL,
        mes_fim TEXT,
        obs TEXT NOT NULL DEFAULT '',
        criado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
    );
    ALTER TABLE transferencias ADD COLUMN regra_id INTEGER REFERENCES transferencia_regras(id) ON DELETE SET NULL;
    ALTER TABLE transferencias ADD COLUMN regra_mes TEXT;
    """,
    # 7: forma do empréstimo (cheque, nota promissória, outro) e de quem é o cheque
    """
    ALTER TABLE emprestimos ADD COLUMN forma TEXT NOT NULL DEFAULT '';
    ALTER TABLE emprestimos ADD COLUMN cheque_titular TEXT NOT NULL DEFAULT '';
    ALTER TABLE emprestimos ADD COLUMN cheque_banco TEXT NOT NULL DEFAULT '';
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
