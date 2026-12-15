"""Regras do módulo Categorias."""

import sqlite3
from dataclasses import dataclass, field

TIPOS = {"despesa": "Despesa", "receita": "Receita"}


@dataclass
class Categoria:
    id: int | None
    nome: str
    tipo: str
    icone: str = "LABEL_ROUNDED"
    cor: str = "#64748b"
    pai_id: int | None = None
    chave_sistema: str | None = None
    arquivada: bool = False
    filhas: list["Categoria"] = field(default_factory=list)

    @property
    def do_sistema(self) -> bool:
        return self.chave_sistema is not None


def _de_linha(r: sqlite3.Row) -> Categoria:
    return Categoria(r["id"], r["nome"], r["tipo"], r["icone"], r["cor"], r["pai_id"],
                     r["chave_sistema"], bool(r["arquivada"]))


def obter(con: sqlite3.Connection, cat_id: int) -> Categoria:
    r = con.execute("SELECT * FROM categorias WHERE id = ?", (cat_id,)).fetchone()
    if r is None:
        raise KeyError(cat_id)
    return _de_linha(r)


def arvore(con: sqlite3.Connection, tipo: str | None = None, arquivadas: bool = False) -> list[Categoria]:
    """Categorias principais com as subcategorias dentro."""
    sql = "SELECT * FROM categorias WHERE arquivada = ?"
    args: list = [int(arquivadas)]
    if tipo:
        sql += " AND tipo = ?"
        args.append(tipo)
    linhas = [_de_linha(r) for r in con.execute(sql + " ORDER BY ordem, nome", args)]
    por_id = {c.id: c for c in linhas}
    raizes = []
    for c in linhas:
        if c.pai_id and c.pai_id in por_id:
            por_id[c.pai_id].filhas.append(c)
        else:
            raizes.append(c)
    return raizes


def _nome_existe(con, nome: str, tipo: str, pai_id: int | None, ignorar_id: int | None) -> bool:
    r = con.execute(
        "SELECT id FROM categorias WHERE lower(nome) = lower(?) AND tipo = ? AND "
        "coalesce(pai_id, 0) = coalesce(?, 0) AND arquivada = 0 AND id != coalesce(?, 0)",
        (nome.strip(), tipo, pai_id, ignorar_id),
    ).fetchone()
    return r is not None


def salvar(con: sqlite3.Connection, c: Categoria) -> int:
    nome = c.nome.strip()
    if not nome:
        raise ValueError("Dê um nome para a categoria.")
    if c.pai_id:
        pai = obter(con, c.pai_id)
        if pai.pai_id:
            raise ValueError("Subcategoria só pode ficar dentro de uma categoria principal (máximo 2 níveis).")
        if c.id is not None and con.execute("SELECT 1 FROM categorias WHERE pai_id = ?", (c.id,)).fetchone():
            raise ValueError("Essa categoria tem subcategorias, então não pode virar subcategoria.")
        c.tipo = pai.tipo
    if c.tipo not in ("despesa", "receita", "ajuste"):
        raise ValueError("Escolha se é despesa ou receita.")
    if _nome_existe(con, nome, c.tipo, c.pai_id, c.id):
        raise ValueError(f"Já existe a categoria \"{nome}\" nesse lugar.")
    with con:
        if c.id is None:
            ordem = con.execute("SELECT coalesce(max(ordem), 0) + 1 FROM categorias").fetchone()[0]
            cur = con.execute(
                "INSERT INTO categorias (nome, tipo, icone, cor, pai_id, ordem) VALUES (?, ?, ?, ?, ?, ?)",
                (nome, c.tipo, c.icone, c.cor, c.pai_id, ordem))
            return cur.lastrowid
        atual = obter(con, c.id)
        if atual.do_sistema and (c.tipo != atual.tipo or c.pai_id):
            raise ValueError("Categorias do sistema só podem mudar nome, ícone e cor.")
        con.execute("UPDATE categorias SET nome=?, tipo=?, icone=?, cor=?, pai_id=? WHERE id=?",
                    (nome, c.tipo, c.icone, c.cor, c.pai_id, c.id))
        # subcategorias acompanham o tipo da principal
        con.execute("UPDATE categorias SET tipo = ? WHERE pai_id = ?", (c.tipo, c.id))
        return c.id


def arquivar(con: sqlite3.Connection, cat_id: int) -> None:
    """Arquiva a categoria e as subcategorias. Nada é apagado: o histórico continua."""
    c = obter(con, cat_id)
    if c.do_sistema:
        raise ValueError("Essa categoria é usada pelo próprio app e não pode ser arquivada.")
    with con:
        con.execute("UPDATE categorias SET arquivada = 1 WHERE id = ? OR pai_id = ?", (cat_id, cat_id))


def desarquivar(con: sqlite3.Connection, cat_id: int) -> None:
    c = obter(con, cat_id)
    with con:
        con.execute("UPDATE categorias SET arquivada = 0 WHERE id = ?", (cat_id,))
        if c.pai_id:
            con.execute("UPDATE categorias SET arquivada = 0 WHERE id = ?", (c.pai_id,))
        else:
            con.execute("UPDATE categorias SET arquivada = 0 WHERE pai_id = ?", (cat_id,))
